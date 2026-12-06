import os
import re
import ast
import json
import uuid
import time
from pathlib import Path
from typing import Dict, Any, Tuple, Optional, List
from .models import TaskArchetype, TaskRequirement, TaskSolution, CodeSymbol, ValidationMatrixReport
from .patcher import CodePatcher
from .verifier import MatrixVerifier
from .ast_mutator import UniversalASTMutator
from .llm_provider import get_llm_provider


def _extract_json_block(raw_text: str) -> Optional[Dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        return None


class GeminiTaskSynthesizer:
    """Live LLM-Powered SWE-bench Task Synthesizer with Autonomous Self-Healing.
    Supports Google Gemini, OpenAI, and Anthropic providers with deterministic AST fallback.
    Guarantees Clint's 3-Step Proof (Pre-PASS, Post-PASS, Revert-FAIL) via an autonomous feedback loop.
    """

    def __init__(
        self,
        repo_dir: str,
        api_key: Optional[str] = None,
        model: str = "gemini-2.0-flash",
        provider: str = "gemini",
    ):
        self.repo_dir = Path(repo_dir).resolve()
        self.provider = (provider or "gemini").lower().strip()
        if self.provider == "openai":
            self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        elif self.provider == "anthropic":
            self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        else:
            self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        self.model = model
        self.patcher = CodePatcher(repo_dir)
        self.verifier = MatrixVerifier(repo_dir)
        self.fallback_mutator = UniversalASTMutator(repo_dir)

    def is_api_available(self) -> bool:
        return bool(self.api_key and len(self.api_key.strip()) > 5)

    def _call_gemini_json(self, prompt: str, system_prompt: str) -> Optional[Dict[str, Any]]:
        """Invokes the configured LLM provider (Gemini, OpenAI, or Anthropic) with JSON output parsing."""
        if not self.is_api_available():
            return None

        if self.provider in {"openai", "anthropic"}:
            llm = get_llm_provider(self.provider, api_key=self.api_key, model=self.model)
            resp = llm.generate(prompt=prompt, system_prompt=system_prompt)
            return _extract_json_block(resp.content)

        # Try google.genai first, then fallback to google.generativeai or REST
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=self.api_key)
            full_prompt = f"{system_prompt}\n\nUser Request:\n{prompt}"
            response = client.models.generate_content(
                model=self.model,
                contents=full_prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                )
            )
            raw_text = response.text
            if raw_text:
                return json.loads(raw_text)
        except Exception as e_genai:
            try:
                import google.generativeai as gai
                gai.configure(api_key=self.api_key)
                g_model = gai.GenerativeModel(
                    model_name=self.model,
                    generation_config={"response_mime_type": "application/json"}
                )
                full_prompt = f"{system_prompt}\n\nUser Request:\n{prompt}"
                resp = g_model.generate_content(full_prompt)
                if resp.text:
                    return json.loads(resp.text)
            except Exception as e_gai:
                # Direct REST fallback
                import urllib.request
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
                headers = {"Content-Type": "application/json"}
                payload = {
                    "contents": [{
                        "parts": [{"text": f"{system_prompt}\n\nUser Request:\n{prompt}"}]
                    }],
                    "generationConfig": {
                        "responseMimeType": "application/json"
                    }
                }
                req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(text)
        return None

    def synthesize_task(
        self,
        symbol: CodeSymbol,
        archetype: TaskArchetype = TaskArchetype.FEATURE_ADDITION,
        max_retries: int = 2
    ) -> Tuple[TaskRequirement, TaskSolution, ValidationMatrixReport, Dict[str, Any]]:
        """Synthesizes a realistic SWE task using Gemini live, verified via Clint's 3-step proof.
        Returns: (TaskRequirement, TaskSolution, ValidationMatrixReport, telemetry)
        """
        task_id = f"task_{uuid.uuid4().hex[:8]}"
        telemetry = {
            "engine": "Gemini-LLM",
            "model": self.model,
            "attempts": 1,
            "self_healed": False,
            "fallback_used": False
        }

        if not self.is_api_available():
            telemetry["engine"] = "UniversalAST-Mutator (Offline Fallback)"
            telemetry["fallback_used"] = True
            req, sol = self.fallback_mutator.mutate_symbol(symbol, archetype)
            report = self.verifier.verify_task(req, sol)
            return req, sol, report, telemetry

        target_path = self.repo_dir / symbol.file_path
        if not target_path.exists():
            telemetry["fallback_used"] = True
            req, sol = self.fallback_mutator.mutate_symbol(symbol, archetype)
            report = self.verifier.verify_task(req, sol)
            return req, sol, report, telemetry

        with open(target_path, "r", encoding="utf-8") as f:
            orig_content = f.read()

        # Clean module import derivation
        clean_file = symbol.file_path.replace("\\", "/").strip("/")
        if clean_file.endswith(".py"):
            mod_path = clean_file[:-3].replace("/", ".")
        else:
            mod_path = clean_file.replace("/", ".")

        system_prompt = f"""You are an elite Software Benchmark Engineer constructing rigorous SWE-bench style benchmark tasks.
You are given a target Python file and a specific code symbol (class or function).
Your task is to generate a realistic, challenging, verified software engineering task for an autonomous coding agent.

CRITICAL MATHEMATICAL CRITERIA (Clint's 3-Step Proof):
1. Pre-Check: Existing tests pass before your patch.
2. Post-Check: After applying your patch diff, the new verification test file MUST PASS with exit code 0.
3. Revert-Check: When your patch diff is reverted, the new verification test MUST FAIL with a non-zero exit code (Proof that the test is non-trivial and truly validates the code).

STRICT OUTPUT FORMAT:
Return ONLY valid JSON matching this schema:
{{
  "title": "Concise task title",
  "instruction_markdown": "Full problem description, problem statement, and requirements",
  "acceptance_criteria": ["Criteria 1", "Criteria 2", "Criteria 3"],
  "modified_full_content": "The COMPLETE modified content of the target file incorporating the solution",
  "test_code": "Complete pytest test file content that imports from {mod_path} and tests the new feature or bug fix"
}}

IMPORTANT GUIDELINES:
- `modified_full_content`: Must be valid, runnable Python code with all imports and exact class/method structure intact.
- `test_code`: Must start with `import pytest` and `from {mod_path} import ...`. Must contain assertions that FAIL on the original file and PASS on the modified file.
- The task archetype requested is: {archetype.value}.
"""

        user_prompt = f"""Target File: `{symbol.file_path}`
Target Symbol: `{symbol.name}` ({symbol.symbol_type})
Lines: {symbol.line_start}-{symbol.line_end}

Original Code Snippet:
```python
{symbol.code_snippet}
```

Full Original File Content:
```python
{orig_content}
```

Generate the SWE task now according to the 3-step proof criteria.
"""

        current_prompt = user_prompt
        last_error = ""

        for attempt in range(1, max_retries + 2):
            telemetry["attempts"] = attempt
            try:
                resp_json = self._call_gemini_json(current_prompt, system_prompt)
                if not resp_json:
                    raise RuntimeError("Gemini returned empty or invalid response.")

                title = resp_json.get("title", f"Enhance {symbol.name} in {symbol.file_path}")
                instruction = resp_json.get("instruction_markdown", "")
                criteria = resp_json.get("acceptance_criteria", ["Verification tests pass"])
                modified_content = resp_json.get("modified_full_content", "")
                test_code = resp_json.get("test_code", "")

                if not modified_content or not test_code:
                    raise ValueError("Incomplete JSON output: missing modified_full_content or test_code")

                # Generate unified diff
                patch_diff = self.patcher.generate_diff(symbol.file_path, orig_content, modified_content)
                test_file_path = f"tests/test_{task_id}.py"

                req = TaskRequirement(
                    task_id=task_id,
                    title=title,
                    archetype=archetype,
                    target_file=symbol.file_path,
                    target_symbol=symbol.name,
                    instruction_md=instruction,
                    acceptance_criteria=criteria
                )
                sol = TaskSolution(
                    task_id=task_id,
                    patch_diff=patch_diff,
                    modified_content=modified_content,
                    test_file_path=test_file_path,
                    test_code=test_code
                )

                # Validate with Clint's 3-Step Proof
                report = self.verifier.verify_task(req, sol)

                if report.is_valid:
                    if attempt > 1:
                        telemetry["self_healed"] = True
                    return req, sol, report, telemetry

                # If proof failed, construct self-healing feedback prompt
                failures = []
                if not report.post_check.passed:
                    failures.append(f"Post-Check FAILED (Patch applied, but test failed):\n{report.post_check.stderr or report.post_check.stdout}")
                if report.revert_check.passed:
                    failures.append(f"Revert-Check FAILED (Patch reverted, but test PASSED! Test is trivial and does not assert the bug/feature):\n{report.revert_check.stdout}")

                last_error = "\n---\n".join(failures)
                current_prompt = f"""Previous attempt failed Clint's 3-Step Mathematical Proof verification!
Error details:
{last_error}

Target File: `{symbol.file_path}`
Target Symbol: `{symbol.name}`

Please fix both `modified_full_content` and `test_code` so that:
1. `test_code` strictly FAILS on the original code without the patch.
2. `test_code` strictly PASSES once `modified_full_content` is applied.
Return the updated valid JSON schema.
"""
            except Exception as e:
                last_error = str(e)

        # If all retries exhausted, fallback cleanly to AST mutator
        telemetry["fallback_used"] = True
        telemetry["fallback_reason"] = f"Gemini self-healing exhausted: {last_error[:120]}"
        req, sol = self.fallback_mutator.mutate_symbol(symbol, archetype)
        report = self.verifier.verify_task(req, sol)
        return req, sol, report, telemetry
