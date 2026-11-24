import re
from typing import Dict, Any, Optional

class CriticSelfHealer:
    """Software Engineering Skill: Autonomous Test Failure Analyzer & Self-Healing Loop."""

    @classmethod
    def diagnose_failure(cls, stderr: str, stdout: str) -> Dict[str, Any]:
        """Diagnoses the root cause of a failing test run from PyTest output."""
        output = stderr + "\n" + stdout

        diagnosis = {
            "error_type": "UNKNOWN_ERROR",
            "root_cause_line": "",
            "suggested_fix": "Review implementation and test assertions."
        }

        if "SyntaxError" in output:
            diagnosis["error_type"] = "SYNTAX_ERROR"
            diagnosis["suggested_fix"] = "Fix indentation or unclosed brackets in modified patch."
        elif "AttributeError" in output:
            diagnosis["error_type"] = "ATTRIBUTE_ERROR"
            m = re.search(r"AttributeError:\s+(.*)", output)
            if m:
                diagnosis["suggested_fix"] = f"Missing attribute or method: {m.group(1)}. Ensure method signature is injected correctly."
        elif "AssertionError" in output:
            diagnosis["error_type"] = "ASSERTION_ERROR"
            diagnosis["suggested_fix"] = "Expected return value mismatch. Adjust calculation formula or test assertion threshold."
        elif "TypeError" in output:
            diagnosis["error_type"] = "TYPE_ERROR"
            diagnosis["suggested_fix"] = "Mismatch in parameter types or count. Check function arguments."
        elif "NameError" in output:
            diagnosis["error_type"] = "NAME_ERROR"
            diagnosis["suggested_fix"] = "Unresolved variable or missing import (e.g. import re, Optional, Dict)."

        return diagnosis
