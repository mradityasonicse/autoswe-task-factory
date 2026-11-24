"""Requirements & BDD Specification Engineering Skill."""
from typing import List, Dict, Any
from pydantic import BaseModel

class UserStory(BaseModel):
    role: str
    action: str
    benefit: str
    acceptance_scenarios: List[str]  # Given-When-Then format

class SpecArchitect:
    """Software Engineering Skill: Requirements & BDD Specification Architect."""

    @classmethod
    def generate_bdd_spec(cls, feature_title: str, requirements: List[str]) -> UserStory:
        role = "System User / API Client"
        action = f"interact with the {feature_title}"
        benefit = "ensure verifiable and resilient software behavior"
        
        scenarios = []
        for i, req in enumerate(requirements, 1):
            scenarios.append(f"Scenario {i}: Given a valid system state, When '{req}' is invoked, Then the system satisfies the specification.")
        
        return UserStory(
            role=role,
            action=action,
            benefit=benefit,
            acceptance_scenarios=scenarios
        )
