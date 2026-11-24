from dataclasses import dataclass
from typing import List, Dict, Any, Callable, Optional

@dataclass
class Record:
    record_id: str
    timestamp: float
    value: float
    category: str = "sensor"
    is_valid: bool = True

class DataPipeline:
    def __init__(self, name: str = "telemetry_stream"):
        self.name = name
        self.transformers: List[Callable[[Record], Record]] = []
        self._processed_count: int = 0

    def add_transformer(self, func: Callable[[Record], Record]) -> None:
        self.transformers.append(func)

    def process_record(self, record: Record) -> Optional[Record]:
        if not record.is_valid:
            return None
        current = record
        for t in self.transformers:
            current = t(current)
            if not current.is_valid:
                return None
        self._processed_count += 1
        return current

    def batch_process(self, records: List[Record]) -> List[Record]:
        results = []
        for r in records:
            p = self.process_record(r)
            if p is not None:
                results.append(p)
        return results

    def compute_summary(self, records: List[Record]) -> Dict[str, float]:
        valid = [r for r in records if r.is_valid]
        if not valid:
            return {"count": 0.0, "mean": 0.0, "max": 0.0}
        total = sum(r.value for r in valid)
        return {
            "count": float(len(valid)),
            "mean": round(total / len(valid), 2),
            "max": max(r.value for r in valid)
        }
