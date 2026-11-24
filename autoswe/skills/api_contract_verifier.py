"""REST & API Contract Verification Skill."""
from typing import Dict, Any, List
from pydantic import BaseModel

class EndpointContract(BaseModel):
    path: str
    method: str
    expected_status: int
    has_error_responses: bool
    has_request_validation: bool

class APIContractReport(BaseModel):
    total_endpoints: int
    compliant_endpoints: int
    breaking_change_risks: List[str]

class APIContractVerifier:
    """Software Engineering Skill: API Design & Contract Standards Guard."""

    @classmethod
    def audit_api_endpoints(cls, endpoints: List[Dict[str, Any]]) -> APIContractReport:
        breaking = []
        compliant = 0

        for ep in endpoints:
            status = ep.get("status", 200)
            method = ep.get("method", "GET").upper()
            has_validation = ep.get("has_validation", True)
            
            if method == "POST" and status != 201 and status != 200:
                breaking.append(f"Endpoint {ep.get('path')} returns status {status} instead of standard 201 Created or 200 OK.")
            
            if not has_validation and method in ("POST", "PUT", "PATCH"):
                breaking.append(f"Endpoint {ep.get('path')} lacks input schema validation (risk of malformed payload rejection).")
            else:
                compliant += 1

        return APIContractReport(
            total_endpoints=len(endpoints),
            compliant_endpoints=compliant,
            breaking_change_risks=breaking
        )
