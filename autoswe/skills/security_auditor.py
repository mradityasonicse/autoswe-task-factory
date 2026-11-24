import ast
import re
from typing import List, Dict, Any
from pydantic import BaseModel

class SecurityFinding(BaseModel):
    rule_id: str
    severity: str  # HIGH, MEDIUM, LOW
    message: str
    line_number: int

class SecurityAuditReport(BaseModel):
    is_safe: bool
    risk_score: int  # 0 to 100 (0 is safest)
    findings: List[SecurityFinding]

class SecurityAuditor:
    """Software Engineering Skill: OWASP & Static Code Security Auditor."""

    DANGEROUS_CALLS = {"eval", "exec", "os.system", "subprocess.call", "__import__"}

    def audit_code(self, code_str: str) -> SecurityAuditReport:
        findings: List[SecurityFinding] = []
        try:
            tree = ast.parse(code_str)
        except Exception as e:
            return SecurityAuditReport(is_safe=False, risk_score=100, findings=[
                SecurityFinding(rule_id="SEC-PARSE", severity="HIGH", message=f"Syntax parse error: {e}", line_number=1)
            ])

        for node in ast.walk(tree):
            # Check dangerous builtins
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                    func_name = f"{node.func.value.id}.{node.func.attr}"

                if func_name in self.DANGEROUS_CALLS:
                    findings.append(SecurityFinding(
                        rule_id="SEC-DANGEROUS-EXEC",
                        severity="HIGH",
                        message=f"Potentially unsafe dynamic execution function used: '{func_name}'",
                        line_number=node.lineno
                    ))

            # Check hardcoded secrets
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        name_lower = target.id.lower()
                        if any(k in name_lower for k in ("secret", "token", "password", "api_key", "private_key")):
                            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                                if len(node.value.value) > 6:
                                    findings.append(SecurityFinding(
                                        rule_id="SEC-HARDCODED-SECRET",
                                        severity="MEDIUM",
                                        message=f"Hardcoded sensitive credential assignment detected in '{target.id}'",
                                        line_number=target.lineno
                                    ))

        is_safe = len([f for f in findings if f.severity == "HIGH"]) == 0
        risk_score = min(100, len(findings) * 25)

        return SecurityAuditReport(
            is_safe=is_safe,
            risk_score=risk_score,
            findings=findings
        )
