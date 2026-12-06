import contextvars
import json
import logging
import re
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

_request_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("request_id", default=None)
_job_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("job_id", default=None)

_SECRET_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"sk-[A-Za-z0-9\-_]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s\"']+"), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"(https?://)([^:/@\s]+):([^/@\s]+)@"), r"\1[REDACTED]:[REDACTED]@"),
]


def redact_secrets(text: str) -> str:
    """Redacts API keys, bearer tokens, and URL credentials from logs/output."""
    if not text:
        return ""
    out = text
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def bound_text(text: str, max_chars: int = 32768) -> str:
    """Bounds output text size so logs cannot exhaust storage or memory."""
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    head = max_chars // 2
    tail = max_chars - head
    omitted = len(text) - max_chars
    return f"{text[:head]}\n... [TRUNCATED {omitted} chars] ...\n{text[-tail:]}"


@contextmanager
def request_context(request_id: Optional[str] = None, job_id: Optional[str] = None) -> Iterator[None]:
    t1 = _request_id_var.set(request_id) if request_id is not None else None
    t2 = _job_id_var.set(job_id) if job_id is not None else None
    try:
        yield
    finally:
        if t1 is not None:
            _request_id_var.reset(t1)
        if t2 is not None:
            _job_id_var.reset(t2)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        req_id = _request_id_var.get()
        job_id = _job_id_var.get()
        if req_id:
            payload["request_id"] = req_id
        if job_id:
            payload["job_id"] = job_id
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            for k, v in extra.items():
                payload[k] = redact_secrets(str(v)) if isinstance(v, str) else v
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", json_format: bool = True) -> None:
    root = logging.getLogger("autoswe")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter() if json_format else logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name if name.startswith("autoswe") else f"autoswe.{name}")


class MetricsRegistry:
    """Thread-safe in-process operational metrics registry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: Dict[str, int] = {}
        self._timings_sum: Dict[str, float] = {}
        self._timings_count: Dict[str, int] = {}

    def inc(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + value

    def observe(self, name: str, duration_sec: float) -> None:
        with self._lock:
            self._timings_sum[name] = self._timings_sum.get(name, 0.0) + float(duration_sec)
            self._timings_count[name] = self._timings_count.get(name, 0) + 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            timings = {}
            for k, total in self._timings_sum.items():
                cnt = self._timings_count.get(k, 1)
                timings[k] = {
                    "count": cnt,
                    "total_sec": round(total, 4),
                    "avg_sec": round(total / max(cnt, 1), 4),
                }
            return {
                "counters": dict(self._counters),
                "timings": timings,
            }

    def to_prometheus(self) -> str:
        snap = self.snapshot()
        lines = []
        for k, v in sorted(snap["counters"].items()):
            metric = re.sub(r"[^a-zA-Z0-9_]", "_", k)
            lines.append(f"# TYPE {metric} counter")
            lines.append(f"{metric} {v}")
        for k, t in sorted(snap["timings"].items()):
            metric = re.sub(r"[^a-zA-Z0-9_]", "_", k)
            lines.append(f"# TYPE {metric}_seconds summary")
            lines.append(f"{metric}_seconds_sum {t['total_sec']}")
            lines.append(f"{metric}_seconds_count {t['count']}")
        return "\n".join(lines) + ("\n" if lines else "")


metrics = MetricsRegistry()
