import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .harbor import HarborLinter, HarborLintResult
from .llm_provider import DeterministicProvider, get_llm_provider
from .models import TaskRequirement, TaskSolution, ValidationMatrixReport


@dataclass
class QualityJudgeReport:
    requirements_clarity: float
    test_discrimination: float
    regression_protection: float
    overall_score: float
    verdict: str
    mode: str  # "llm" | "heuristic"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "requirements_clarity": self.requirements_clarity,
            "test_discrimination": self.test_discrimination,
            "regression_protection": self.regression_protection,
            "overall_score": self.overall_score,
            "verdict": self.verdict,
            "mode": self.mode,
        }


@dataclass
class ThreeGateReport:
    lint_result: HarborLintResult
    oracle_pre_reward: float
    oracle_post_reward: float
    oracle_verified: bool
    judge_report: QualityJudgeReport
    all_gates_passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gate_1_lint": self.lint_result.to_dict(),
            "gate_2_oracle": {
                "pre_solution_reward": self.oracle_pre_reward,
                "post_solution_reward": self.oracle_post_reward,
                "verified": self.oracle_verified,
            },
            "gate_3_judge": self.judge_report.to_dict(),
            "all_gates_passed": self.all_gates_passed,
        }


class QualityJudge:
    """Gate 3 Quality Judge: scores clarity, test discrimination, and regression protection."""

    def __init__(self, provider: str = "deterministic", api_key: Optional[str] = None, model: Optional[str] = None):
        self.provider_name = provider
        self.llm = get_llm_provider(provider, api_key=api_key, model=model)

    def evaluate(
        self,
        req: TaskRequirement,
        sol: TaskSolution,
        val_report: Optional[ValidationMatrixReport],
        regression_command: str = "python -m pytest -q",
        baseline_test_count: int = 1,
    ) -> QualityJudgeReport:
        # Compute deterministic grounded baseline metrics first
        clarity = 0.55
        if req.target_file in req.instruction_md or req.target_symbol in req.instruction_md:
            clarity += 0.20
        if len(req.acceptance_criteria) >= 2:
            clarity += 0.10
        if len(req.instruction_md.strip()) >= 120:
            clarity += 0.05
        clarity = round(min(clarity, 0.98), 2)

        discrimination = 0.35
        if val_report and val_report.post_check.passed and val_report.revert_check.passed:
            discrimination = 0.90
        elif val_report and val_report.post_check.passed:
            discrimination = 0.65
        if "assert" in sol.test_code or "raises" in sol.test_code:
            discrimination = round(min(discrimination + 0.05, 0.98), 2)

        regression = 0.45
        if val_report and val_report.pre_check.passed:
            regression += 0.20
        if baseline_test_count >= 2 or ("tests/" in regression_command and "-q" in regression_command):
            regression += 0.20
        if val_report and val_report.is_valid:
            regression += 0.05
        regression = round(min(regression, 0.95), 2)

        # Optional live LLM judge refinement when an active non-deterministic provider is configured
        if not isinstance(self.llm, DeterministicProvider):
            try:
                prompt = (
                    "Score this benchmark task strictly on 3 floats (0.0 to 1.0) and a 1-sentence verdict.\n"
                    "Return JSON: {\"requirements_clarity\": float, \"test_discrimination\": float, "
                    "\"regression_protection\": float, \"verdict\": str}\n\n"
                    f"Target: {req.target_file}::{req.target_symbol}\n"
                    f"Instruction:\n{req.instruction_md[:1200]}\n"
                    f"Regression cmd: {regression_command}\n"
                    f"Oracle valid: {bool(val_report and val_report.is_valid)}"
                )
                resp = self.llm.generate(prompt)
                raw = resp.content.strip().strip("`")
                if raw.startswith("json"):
                    raw = raw[4:].strip()
                parsed = json.loads(raw)
                c = max(0.0, min(1.0, float(parsed.get("requirements_clarity", clarity))))
                d = max(0.0, min(1.0, float(parsed.get("test_discrimination", discrimination))))
                r = max(0.0, min(1.0, float(parsed.get("regression_protection", regression))))
                v = str(parsed.get("verdict") or "Verified by LLM quality judge.").strip()
                overall = round((c + d + r) / 3.0, 3)
                return QualityJudgeReport(c, d, r, overall, v, mode="llm")
            except Exception:
                pass

        overall = round((clarity + discrimination + regression) / 3.0, 3)
        verdict = (
            f"Clarity {clarity:.2f}, test discrimination {discrimination:.2f}, "
            f"regression protection {regression:.2f} (cmd: {regression_command})."
        )
        return QualityJudgeReport(clarity, discrimination, regression, overall, verdict, mode="heuristic")


class ThreeGateEvaluator:
    """Runs Gate 1 (20-point Harbor Lint), Gate 2 (Oracle Evidence), and Gate 3 (Quality Judge)."""

    def __init__(self, provider: str = "deterministic", api_key: Optional[str] = None, model: Optional[str] = None):
        self.linter = HarborLinter()
        self.judge = QualityJudge(provider=provider, api_key=api_key, model=model)

    def evaluate_package(
        self,
        package_dir: str | Path,
        req: TaskRequirement,
        sol: TaskSolution,
        val_report: Optional[ValidationMatrixReport],
        regression_command: str = "python -m pytest -q",
        baseline_test_count: int = 1,
    ) -> ThreeGateReport:
        lint_res = self.linter.lint(package_dir)
        # Gate 2: Real oracle evidence from MatrixVerifier
        # Pre-solution reward is 0.0 when Revert-Check confirms tests FAIL without patch (passed=True means FAIL observed).
        pre_reward = 0.0 if (val_report and val_report.revert_check.passed) else 0.5
        post_reward = 1.0 if (val_report and val_report.post_check.passed and val_report.pre_check.passed) else 0.0
        oracle_ok = bool(val_report and val_report.is_valid and pre_reward == 0.0 and post_reward == 1.0)

        judge_res = self.judge.evaluate(
            req=req,
            sol=sol,
            val_report=val_report,
            regression_command=regression_command,
            baseline_test_count=baseline_test_count,
        )
        return ThreeGateReport(
            lint_result=lint_res,
            oracle_pre_reward=pre_reward,
            oracle_post_reward=post_reward,
            oracle_verified=oracle_ok,
            judge_report=judge_res,
            all_gates_passed=bool(lint_res.passed and oracle_ok and judge_res.overall_score >= 0.6),
        )
