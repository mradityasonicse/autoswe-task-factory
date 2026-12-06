from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..models import FailureCategory
from ..patcher import PatchSafetyError, validate_patch_paths
from .runner import EvaluationRunner


@dataclass
class StepTrialResult:
    step_name: str
    min_reward: float
    correctness: float
    regression_safety: float
    test_alignment: float
    reward: float
    passed_gate: bool
    failure_category: str
    duration_sec: float


@dataclass
class MultiStepTrialOutcome:
    task_version_id: str
    agent_name: str
    agent_version: str
    strategy: str  # "mean"
    trial_reward: float
    early_stopped: bool
    stopped_at_step: Optional[str]
    steps: List[StepTrialResult] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_version_id": self.task_version_id,
            "agent_name": self.agent_name,
            "agent_version": self.agent_version,
            "strategy": self.strategy,
            "trial_reward": self.trial_reward,
            "early_stopped": self.early_stopped,
            "stopped_at_step": self.stopped_at_step,
            "steps": [
                {
                    "step_name": s.step_name,
                    "min_reward": s.min_reward,
                    "correctness": s.correctness,
                    "regression_safety": s.regression_safety,
                    "test_alignment": s.test_alignment,
                    "reward": s.reward,
                    "passed_gate": s.passed_gate,
                    "failure_category": s.failure_category,
                    "duration_sec": s.duration_sec,
                }
                for s in self.steps
            ],
        }


class MultiStepTrialRunner:
    """Executes Harbor-style 3-step trials with min_reward early-stop gating and mean reward rollup."""

    DEFAULT_STEPS = (
        ("step-1", 0.5),
        ("step-2", 0.5),
        ("step-3", 0.0),
    )

    def __init__(self, prefer_docker: bool = False, timeout_sec: int = 30):
        self.runner = EvaluationRunner(prefer_docker=prefer_docker, timeout_sec=timeout_sec)

    def run_trial(
        self,
        task_version_id: str,
        snapshot_dir: str | Path,
        test_file_path: str,
        test_code: str,
        candidate_patch_diff: str,
        agent_name: str = "candidate-agent",
        agent_version: str = "1.0",
        step_patches: Optional[Dict[str, str]] = None,
    ) -> MultiStepTrialOutcome:
        steps_out: List[StepTrialResult] = []
        early_stopped = False
        stopped_at: Optional[str] = None

        for step_name, min_reward in self.DEFAULT_STEPS:
            patch_for_step = (step_patches or {}).get(step_name, candidate_patch_diff)

            if step_name == "step-1":
                # Step 1 ("Locate & prepare"): validates patch safety or repo grounding
                if patch_for_step.strip():
                    try:
                        validate_patch_paths(patch_for_step, Path(snapshot_dir))
                        correctness, reg_safety, align = 0.90, 1.00, 0.90
                        cat = FailureCategory.NONE.value
                    except PatchSafetyError:
                        correctness, reg_safety, align = 0.0, 0.0, 0.0
                        cat = FailureCategory.PATCH_APPLY_ERROR.value
                else:
                    # Empty patch fails min_reward gate unless step-1 patch provided
                    correctness, reg_safety, align = 0.25, 1.00, 0.00
                    cat = FailureCategory.PATCHED_ASSERTION_FAILURE.value
                reward = round((correctness + reg_safety + align) / 3.0, 4)
                dur = 0.01
            else:
                # Steps 2 & 3 run real isolated sandbox execution (baseline regression + feature tests)
                outcome = self.runner.evaluate_submission(
                    snapshot_dir=snapshot_dir,
                    test_file_path=test_file_path,
                    test_code=test_code,
                    candidate_patch_diff=patch_for_step,
                    scoring_policy="harbor_v1",
                )
                if outcome.passed:
                    correctness = 1.0 if step_name == "step-2" else 0.95
                    reg_safety = 1.0
                    align = 1.0 if step_name == "step-2" else 0.90
                elif outcome.failure_category == FailureCategory.PATCH_APPLY_ERROR:
                    correctness, reg_safety, align = 0.0, 0.5, 0.0
                else:
                    correctness = 0.0
                    reg_safety = 0.5 if outcome.failure_category == FailureCategory.PATCHED_ASSERTION_FAILURE else 0.0
                    align = 0.25
                reward = round((correctness + reg_safety + align) / 3.0, 4)
                cat = outcome.failure_category.value
                dur = outcome.duration_sec

            passed_gate = reward >= min_reward
            steps_out.append(
                StepTrialResult(
                    step_name=step_name,
                    min_reward=min_reward,
                    correctness=correctness,
                    regression_safety=reg_safety,
                    test_alignment=align,
                    reward=reward,
                    passed_gate=passed_gate,
                    failure_category=cat,
                    duration_sec=dur,
                )
            )
            if not passed_gate:
                early_stopped = True
                stopped_at = step_name
                break

        trial_reward = round(sum(s.reward for s in steps_out) / max(len(steps_out), 1), 4)
        return MultiStepTrialOutcome(
            task_version_id=task_version_id,
            agent_name=agent_name,
            agent_version=agent_version,
            strategy="mean",
            trial_reward=trial_reward,
            early_stopped=early_stopped,
            stopped_at_step=stopped_at,
            steps=steps_out,
        )


def aggregate_leaderboard(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregates per-agent and per-task evaluation standings from run records."""
    by_agent: Dict[str, Dict[str, Any]] = {}
    by_task: Dict[str, Dict[str, Any]] = {}

    for rec in records:
        agent = str(rec.get("agent_name") or "unknown")
        tv_id = str(rec.get("task_version_id") or "unknown")
        score = float(rec.get("score") or 0.0)
        passed = bool(rec.get("passed", score >= 0.5))
        early_stop = bool(rec.get("early_stopped", False))

        ag = by_agent.setdefault(
            agent,
            {"agent_name": agent, "runs": 0, "scores": [], "passed_count": 0, "early_stops": 0},
        )
        ag["runs"] += 1
        ag["scores"].append(score)
        if passed:
            ag["passed_count"] += 1
        if early_stop:
            ag["early_stops"] += 1

        tk = by_task.setdefault(
            tv_id,
            {"task_version_id": tv_id, "runs": 0, "scores": [], "best_agent": agent, "best_score": -1.0},
        )
        tk["runs"] += 1
        tk["scores"].append(score)
        if score > tk["best_score"]:
            tk["best_score"] = score
            tk["best_agent"] = agent

    agent_rows = []
    for ag in by_agent.values():
        scores = ag["scores"]
        agent_rows.append(
            {
                "agent_name": ag["agent_name"],
                "runs": ag["runs"],
                "mean_reward": round(sum(scores) / len(scores), 4),
                "best_reward": round(max(scores), 4),
                "pass_rate": round(ag["passed_count"] / ag["runs"], 4),
                "early_stops": ag["early_stops"],
            }
        )
    agent_rows.sort(key=lambda x: (-x["mean_reward"], -x["best_reward"], x["agent_name"]))

    task_rows = []
    for tk in by_task.values():
        scores = tk["scores"]
        task_rows.append(
            {
                "task_version_id": tk["task_version_id"],
                "runs": tk["runs"],
                "mean_reward": round(sum(scores) / len(scores), 4),
                "best_reward": round(max(scores), 4),
                "best_agent": tk["best_agent"],
            }
        )

    return {"agents": agent_rows, "tasks": task_rows}
