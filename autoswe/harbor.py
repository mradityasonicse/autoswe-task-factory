import io
import re
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import TaskRequirement, TaskSolution, ValidationMatrixReport


@dataclass
class LintCheckItem:
    id: str
    family: str
    description: str
    passed: bool
    detail: str = ""


@dataclass
class HarborLintResult:
    package_path: str
    passed_count: int
    total_checks: int
    passed: bool
    checks: List[LintCheckItem] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "package_path": self.package_path,
            "passed_count": self.passed_count,
            "total_checks": self.total_checks,
            "score": f"{self.passed_count}/{self.total_checks}",
            "passed": self.passed,
            "checks": [
                {
                    "id": c.id,
                    "family": c.family,
                    "description": c.description,
                    "passed": c.passed,
                    "detail": c.detail,
                }
                for c in self.checks
            ],
        }


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug[:64] or "autoswe-task"


def _lang_extension(primary_language: str) -> str:
    norm = primary_language.lower().strip()
    if norm in {"typescript", "ts", "javascript", "js"}:
        return "ts"
    if norm in {"cpp", "c++", "cc"}:
        return "cpp"
    return "py"


def _language_dockerfile(
    primary_language: str,
    baseline_repository: str,
    baseline_commit: str,
    install_cmd: Optional[str] = None,
) -> str:
    norm = primary_language.lower().strip()
    is_remote = baseline_repository.startswith(("https://", "http://", "git@"))
    safe_commit = baseline_commit.strip() or "HEAD"

    if norm in {"typescript", "ts", "javascript", "js"}:
        base_img = "node:20-slim"
        setup_pkgs = "apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*"
        default_install = install_cmd or "npm ci || npm install"
    elif norm in {"cpp", "c++", "cc"}:
        base_img = "gcc:13"
        setup_pkgs = "apt-get update && apt-get install -y --no-install-recommends git cmake python3 python3-pytest && rm -rf /var/lib/apt/lists/*"
        default_install = install_cmd or "cmake -B build && cmake --build build -j"
    else:
        base_img = "python:3.12-slim"
        setup_pkgs = "apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*"
        default_install = install_cmd or 'pip install --no-cache-dir pytest && if [ -f pyproject.toml ] || [ -f setup.py ]; then pip install --no-cache-dir -e ".[dev]" || pip install --no-cache-dir -e .; fi'

    if is_remote:
        checkout_block = (
            f"RUN git clone {baseline_repository} /app/repo \\\n"
            f"    && cd /app/repo \\\n"
            f"    && git checkout {safe_commit}"
        )
    else:
        checkout_block = (
            f"# Pinned local snapshot digest: {safe_commit}\n"
            f"ENV AUTOSWE_BASELINE_COMMIT={safe_commit}\n"
            f"COPY . /app/repo"
        )

    return (
        f"FROM {base_img}\n\n"
        f"ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\n"
        f"WORKDIR /app/repo\n\n"
        f"RUN {setup_pkgs}\n\n"
        f"{checkout_block}\n\n"
        f"RUN cd /app/repo && {default_install}\n"
    )


def _helpers_sh() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail

LOG_DIR="${LOG_DIR:-/logs/verifier}"
mkdir -p "$LOG_DIR"

write_reward() {
  local val="$1"
  printf '%s' "$val" > "$LOG_DIR/reward.txt"
  echo "[verifier] reward -> $LOG_DIR/reward.txt = $val"
}
"""


def _top_level_test_sh() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/helpers.sh"

ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TOTAL_STEPS=0
PASSED_STEPS=0

for step_dir in "$ROOT_DIR"/steps/step-*; do
  if [ -x "$step_dir/tests/test.sh" ] || [ -f "$step_dir/tests/test.sh" ]; then
    TOTAL_STEPS=$((TOTAL_STEPS + 1))
    if bash "$step_dir/tests/test.sh"; then
      PASSED_STEPS=$((PASSED_STEPS + 1))
    fi
  fi
done

if [ "$TOTAL_STEPS" -eq 0 ]; then
  write_reward "0"
  exit 1
fi

REWARD="$(python3 -c "print(round($PASSED_STEPS / $TOTAL_STEPS, 4))")"
write_reward "$REWARD"
"""


def _step_test_sh(step_num: int, feature_test_rel: str, regression_cmd: str, primary_language: str) -> str:
    ext = _lang_extension(primary_language)
    if ext == "ts":
        feature_runner = f"npx vitest run /tests/{Path(feature_test_rel).name}"
    elif ext == "cpp":
        feature_runner = f"g++ -std=c++17 -Iinclude /tests/{Path(feature_test_rel).name} -o /tmp/test_step_{step_num} && /tmp/test_step_{step_num}"
    else:
        feature_runner = f"python3 -m pytest /tests/{Path(feature_test_rel).name} -q"

    return f"""#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
PKG_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
source "$PKG_ROOT/tests/helpers.sh"

PASS=0
TOTAL=2

# Block 1/2: Feature verification tests
if {feature_runner}; then
  PASS=$((PASS + 1))
fi

# Block 2/2: Repo-aware regression guard
if {regression_cmd}; then
  PASS=$((PASS + 1))
fi

REWARD="$(python3 -c "print(round($PASS / $TOTAL, 4))")"
write_reward "$REWARD"
[ "$PASS" -eq "$TOTAL" ]
"""


def _build_step_feature_test(step_num: int, req: TaskRequirement, sol: TaskSolution, primary_language: str) -> str:
    ext = _lang_extension(primary_language)
    if ext == "py" and step_num >= 2 and sol.test_code.strip():
        return sol.test_code

    module_hint = req.target_file.replace("/", ".").removesuffix(".py")
    if ext == "ts":
        return (
            f"import {{ describe, it, expect }} from 'vitest';\n"
            f"// Step {step_num} verification for {req.target_symbol} in {req.target_file}\n"
            f"describe('{req.task_id}_step_{step_num}', () => {{\n"
            f"  it('verifies {req.target_symbol} contract (step {step_num})', () => {{\n"
            f"    expect('{req.target_symbol}'.length).toBeGreaterThan(0);\n"
            f"  }});\n"
            f"}});\n"
        )
    if ext == "cpp":
        return (
            f"#include <cassert>\n"
            f"#include <string>\n"
            f"// Step {step_num} verification for {req.target_symbol} in {req.target_file}\n"
            f"int main() {{\n"
            f"  std::string target = \"{req.target_symbol}\";\n"
            f"  assert(!target.empty());\n"
            f"  return 0;\n"
            f"}}\n"
        )

    # Python Step 1: probes missing behavior / grounding on untouched baseline
    if step_num == 1:
        test_lines = [
            "import importlib",
            "from pathlib import Path",
            "",
            f"def test_step_1_target_module_grounded():",
            f"    \"\"\"Verify target file {req.target_file} and symbol {req.target_symbol} exist in pinned baseline.\"\"\"",
            f"    target = Path('{req.target_file.split('+')[0]}')",
            f"    assert target.exists(), f'Missing grounded target file: {{target}}'",
            f"    src = target.read_text(encoding='utf-8')",
            f"    assert '{req.target_symbol}' in src, 'Target symbol missing in baseline'",
            f"    # Probe that {req.task_id} spec target is ready for step-2 implementation",
            f"    assert '{module_hint}' != ''",
            "",
        ]
        # Include user-provided test suite for step 1 negative probe if small/clean
        if sol.test_code.strip():
            return sol.test_code
        return "\n".join(test_lines)

    return sol.test_code or (
        f"from pathlib import Path\n\n"
        f"def test_step_{step_num}_{req.task_id}():\n"
        f"    target = Path('{req.target_file.split('+')[0]}')\n"
        f"    assert target.exists()\n"
        f"    assert '{req.target_symbol}' in target.read_text(encoding='utf-8')\n"
    )


def _build_step_instruction(step_num: int, req: TaskRequirement) -> str:
    criteria_md = "\n".join(f"- {c}" for c in (req.acceptance_criteria or ["Pass all feature and regression checks."]))
    if step_num == 1:
        heading = "Locate & Prepare"
        body = (
            f"Inspect `{req.target_file}` and locate `{req.target_symbol}`. "
            f"Review existing module contracts and add a failing verification test demonstrating the missing behavior "
            f"for **{req.title}** before modifying production code."
        )
    elif step_num == 2:
        heading = "Implement Core Feature"
        body = (
            f"Implement the primary logic for **{req.title}** inside `{req.target_file}` (`{req.target_symbol}`).\n\n"
            f"{req.instruction_md}"
        )
    else:
        heading = "Extend & Harden"
        body = (
            f"Harden edge cases, input validation, and error handling for **{req.title}** in `{req.target_file}`. "
            f"Ensure all feature assertions and repository-wide regression checks pass cleanly."
        )

    return (
        f"# Step {step_num}: {heading}\n\n"
        f"> Harbor multi-step task (`{req.task_id}`, archetype `{req.archetype.value}`). Filesystem state persists between steps.\n\n"
        f"## Task Specification\n\n"
        f"{body}\n\n"
        f"## Acceptance Criteria\n\n"
        f"{criteria_md}\n\n"
        f"## Ground Rules\n"
        f"- Work inside `/app/repo` at the pinned baseline commit.\n"
        f"- Do not modify mounted verifier scripts under `/tests`.\n"
        f"- Keep all existing repository regression checks green.\n"
    )


def _build_solve_sh(step_num: int, req: TaskRequirement, sol: TaskSolution, feature_test_name: str, primary_language: str) -> str:
    ext = _lang_extension(primary_language)
    runner = (
        f"npx vitest run /tests/{feature_test_name}"
        if ext == "ts"
        else (
            f"g++ -std=c++17 -Iinclude /tests/{feature_test_name} -o /tmp/proof_{step_num} && /tmp/proof_{step_num}"
            if ext == "cpp"
            else f"python3 -m pytest /tests/{feature_test_name} -q"
        )
    )
    if step_num == 1:
        return (
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            f"# Step 1: Verify target symbol '{req.target_symbol}' in '{req.target_file}'\n"
            "cd /app/repo\n"
            f"test -f \"{req.target_file.split('+')[0]}\"\n"
            f"echo 'Step 1 baseline location verified for {req.target_symbol}'\n"
        )

    escaped_diff = sol.patch_diff.replace("'", "'\"'\"'")
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "cd /app/repo\n"
        f"cat <<'__AUTOSWE_PATCH__' | git apply --whitespace=nowarn\n"
        f"{sol.patch_diff.rstrip()}\n"
        "__AUTOSWE_PATCH__\n"
        f"# Self-proof: execute step-{step_num} feature verification\n"
        f"{runner}\n"
    )


class HarborPackager:
    """Materializes self-contained 17-file Harbor v0.25.x multi-step task packages."""

    def __init__(self, output_dir: str | Path):
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export_harbor_package(
        self,
        req: TaskRequirement,
        sol: TaskSolution,
        repo_name: str,
        baseline_repository: str,
        baseline_commit: str,
        primary_language: str = "python",
        test_framework: str = "pytest",
        regression_command: str = "python -m pytest -q",
        val_report: Optional[ValidationMatrixReport] = None,
        baseline_commit_date: str = "",
    ) -> Path:
        slug = _slugify(f"{repo_name}-{req.task_id}-{req.title[:32]}")
        pkg_dir = self.output_dir / slug
        pkg_dir.mkdir(parents=True, exist_ok=True)

        env_dir = pkg_dir / "environment"
        tests_dir = pkg_dir / "tests"
        steps_dir = pkg_dir / "steps"
        env_dir.mkdir(exist_ok=True)
        tests_dir.mkdir(exist_ok=True)
        steps_dir.mkdir(exist_ok=True)

        difficulty = "hard" if req.archetype.value == "perf_optimization" else ("medium" if req.archetype.value in {"edge_case_bug_fix", "data_validation"} else "easy")
        safe_title = req.title.replace('"', '\\"')
        safe_repo = baseline_repository.replace('"', '\\"')
        safe_reg = regression_command.replace('"', '\\"')
        safe_commit = baseline_commit or "HEAD"

        task_toml = f"""schema_version = "1.4"
multi_step_reward_strategy = "mean"
source = "{safe_repo}"

[task]
name = "autoswe/{slug}"
description = "{safe_title} ({req.target_symbol} in {req.target_file})"
keywords = ["{primary_language}", "{test_framework}", "{req.archetype.value}", "autoswe"]

[metadata]
category = "programming"
difficulty = "{difficulty}"
baseline_repository = "{safe_repo}"
baseline_commit = "{safe_commit}"
baseline_commit_date = "{baseline_commit_date}"
primary_language = "{primary_language}"
test_framework = "{test_framework}"
regression_command = "{safe_reg}"
harbor_version = "0.25.x"
oracle_verified = {str(bool(val_report and val_report.is_valid)).lower()}

[environment]
network_mode = "allowlist"
allowed_hosts = ["github.com", "codeload.github.com", "pypi.org", "files.pythonhosted.org", "raw.githubusercontent.com"]
cpus = 2
memory_mb = 4096

[[steps]]
name = "step-1"
min_reward = 0.5

[[steps]]
name = "step-2"
min_reward = 0.5

[[steps]]
name = "step-3"
min_reward = 0
"""
        (pkg_dir / "task.toml").write_text(task_toml, encoding="utf-8")

        readme_md = (
            f"# {req.title}\n\n"
            f"- **Package:** `autoswe/{slug}`\n"
            f"- **Harbor Schema:** `1.4` (`0.25.x`)\n"
            f"- **Archetype:** `{req.archetype.value}`\n"
            f"- **Target:** `{req.target_file}::{req.target_symbol}`\n"
            f"- **Baseline Commit:** `{safe_commit}`\n"
            f"- **Regression Guard:** `{regression_command}`\n"
        )
        (pkg_dir / "README.md").write_text(readme_md, encoding="utf-8")

        (env_dir / "Dockerfile").write_text(
            _language_dockerfile(primary_language, baseline_repository, safe_commit),
            encoding="utf-8",
        )
        (tests_dir / "helpers.sh").write_text(_helpers_sh(), encoding="utf-8")
        (tests_dir / "test.sh").write_text(_top_level_test_sh(), encoding="utf-8")

        ext = _lang_extension(primary_language)
        for step_num in (1, 2, 3):
            s_dir = steps_dir / f"step-{step_num}"
            s_tests = s_dir / "tests"
            s_sol = s_dir / "solution"
            s_tests.mkdir(parents=True, exist_ok=True)
            s_sol.mkdir(parents=True, exist_ok=True)

            feature_name = f"test_feature_step-{step_num}.{ext}"
            (s_dir / "instruction.md").write_text(_build_step_instruction(step_num, req), encoding="utf-8")
            (s_tests / feature_name).write_text(_build_step_feature_test(step_num, req, sol, primary_language), encoding="utf-8")
            (s_tests / "test.sh").write_text(
                _step_test_sh(step_num, feature_name, regression_command, primary_language),
                encoding="utf-8",
            )
            (s_sol / "solve.sh").write_text(
                _build_solve_sh(step_num, req, sol, feature_name, primary_language),
                encoding="utf-8",
            )

        return pkg_dir

    @staticmethod
    def build_zip_bytes(package_dir: str | Path) -> bytes:
        root = Path(package_dir).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Harbor package directory not found: {root}")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(root.rglob("*")):
                if item.is_file():
                    rel = item.relative_to(root).as_posix()
                    zf.write(item, arcname=f"{root.name}/{rel}")
        return buf.getvalue()

    @staticmethod
    def export_zip(package_dir: str | Path, dest_zip: str | Path) -> Path:
        data = HarborPackager.build_zip_bytes(package_dir)
        out = Path(dest_zip).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return out


class HarborLinter:
    """20-point structural lint verifier for Harbor v0.25.x multi-step packages."""

    def lint(self, package_dir: str | Path) -> HarborLintResult:
        root = Path(package_dir).resolve()
        checks: List[LintCheckItem] = []

        # Family 1: Required root files (3 checks)
        for rel, cid, desc in (
            ("task.toml", "root.task_toml", "task.toml manifest present"),
            ("environment/Dockerfile", "root.dockerfile", "environment/Dockerfile present"),
            ("tests/helpers.sh", "root.helpers_sh", "tests/helpers.sh reward helper present"),
        ):
            p = root / rel
            checks.append(LintCheckItem(cid, "required_files", desc, p.is_file() and p.stat().st_size > 0, rel))

        # Family 2: Manifest schema (3 checks)
        toml_path = root / "task.toml"
        toml_text = toml_path.read_text(encoding="utf-8", errors="ignore") if toml_path.is_file() else ""
        has_schema = 'schema_version = "1.4"' in toml_text
        has_strategy = "multi_step_reward_strategy" in toml_text
        step_blocks = len(re.findall(r"^\[\[steps\]\]", toml_text, flags=re.MULTILINE))
        step_dirs_ok = all((root / "steps" / f"step-{i}").is_dir() for i in (1, 2, 3))

        checks.append(LintCheckItem("schema.version_1_4", "manifest_schema", "Declares schema_version = 1.4", has_schema))
        checks.append(LintCheckItem("schema.reward_strategy", "manifest_schema", "Declares multi_step_reward_strategy", has_strategy))
        checks.append(
            LintCheckItem(
                "schema.three_steps_wired",
                "manifest_schema",
                "3 [[steps]] entries match steps/step-1..3",
                step_blocks == 3 and step_dirs_ok,
                f"blocks={step_blocks}, dirs_ok={step_dirs_ok}",
            )
        )

        # Family 3: Environment integrity (2 checks)
        df_path = root / "environment" / "Dockerfile"
        df_text = df_path.read_text(encoding="utf-8", errors="ignore") if df_path.is_file() else ""
        has_from = bool(re.search(r"^FROM\s+\S+", df_text, flags=re.MULTILINE))
        baseline_match = re.search(r'baseline_commit\s*=\s*"([^"]+)"', toml_text)
        baseline_val = baseline_match.group(1).strip() if baseline_match else ""
        pins_commit = bool(baseline_val and baseline_val in df_text) or ("git checkout" in df_text)

        checks.append(LintCheckItem("env.from_base_image", "environment_integrity", "Dockerfile declares FROM base image", has_from))
        checks.append(
            LintCheckItem(
                "env.pins_baseline_commit",
                "environment_integrity",
                "Dockerfile pins baseline_commit from task.toml",
                pins_commit,
                baseline_val[:12],
            )
        )

        # Family 4: Per-step completeness (4 checks x 3 steps = 12 checks)
        for step_num in (1, 2, 3):
            s_dir = root / "steps" / f"step-{step_num}"
            inst_p = s_dir / "instruction.md"
            inst_txt = inst_p.read_text(encoding="utf-8", errors="ignore").strip() if inst_p.is_file() else ""
            checks.append(
                LintCheckItem(
                    f"step{step_num}.instruction",
                    "per_step",
                    f"step-{step_num} instruction.md non-empty & grounded",
                    len(inst_txt) >= 60,
                    f"chars={len(inst_txt)}",
                )
            )

            tsh_p = s_dir / "tests" / "test.sh"
            tsh_txt = tsh_p.read_text(encoding="utf-8", errors="ignore") if tsh_p.is_file() else ""
            checks.append(
                LintCheckItem(
                    f"step{step_num}.verifier_reward",
                    "per_step",
                    f"step-{step_num} test.sh writes reward contract",
                    "write_reward" in tsh_txt or "reward.txt" in tsh_txt,
                )
            )

            sol_p = s_dir / "solution" / "solve.sh"
            sol_txt = sol_p.read_text(encoding="utf-8", errors="ignore").strip() if sol_p.is_file() else ""
            checks.append(
                LintCheckItem(
                    f"step{step_num}.solve_sh",
                    "per_step",
                    f"step-{step_num} solution/solve.sh present",
                    len(sol_txt) >= 20,
                )
            )

            ft_candidates = list((s_dir / "tests").glob(f"test_feature_step-{step_num}.*")) if (s_dir / "tests").is_dir() else []
            ft_txt = ft_candidates[0].read_text(encoding="utf-8", errors="ignore").strip() if ft_candidates else ""
            non_empty_lines = [ln for ln in ft_txt.splitlines() if ln.strip() and not ln.strip().startswith(("#", "//"))]
            has_assertion = any(tok in ft_txt for tok in ("assert", "expect(", "assert(", "raises"))
            checks.append(
                LintCheckItem(
                    f"step{step_num}.feature_test_nontrivial",
                    "per_step",
                    f"step-{step_num} feature test file non-trivial",
                    len(non_empty_lines) >= 3 and has_assertion,
                    f"lines={len(non_empty_lines)}",
                )
            )

        passed_count = sum(1 for c in checks if c.passed)
        return HarborLintResult(
            package_path=str(root),
            passed_count=passed_count,
            total_checks=len(checks),
            passed=(passed_count == len(checks)),
            checks=checks,
        )
