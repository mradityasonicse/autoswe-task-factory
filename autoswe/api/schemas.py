from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ProjectSourceInput(BaseModel):
    type: str = Field(default="local", description="local | git | zip")
    locator: str = Field(..., description="Local directory path, Git HTTPS URL, or zip path")
    revision: Optional[str] = None


class CreateProjectRequest(BaseModel):
    name: str
    source: ProjectSourceInput
    retention_days: int = Field(default=30, ge=1, le=3650)


class ResolveRevisionRequest(BaseModel):
    revision: Optional[str] = None


class DetectEnvironmentRequest(BaseModel):
    revision_id: Optional[str] = None
    confirm: bool = True
    test_command: Optional[List[str]] = None


class GenerateTasksRequest(BaseModel):
    revision_id: Optional[str] = None
    environment_profile_id: Optional[str] = None
    archetype: Optional[str] = None
    count: int = Field(default=2, ge=1, le=4)
    target_symbols: List[str] = Field(default_factory=list)
    generation_mode: str = Field(default="deterministic", description="deterministic | bug_injection | llm")
    provider: str = Field(default="deterministic", description="deterministic | gemini | openai | anthropic")
    model: str = Field(default="gemini-2.5-flash")


class CreateTaskVersionEditRequest(BaseModel):
    instruction_md: Optional[str] = None
    test_code: Optional[str] = None
    patch_diff: Optional[str] = None


class ReviewTaskRequest(BaseModel):
    decision: str = Field(..., description="approve | reject")
    reason: str = Field(..., min_length=3)


class ExportTaskRequest(BaseModel):
    include_solution: bool = True


class AgentMetadataInput(BaseModel):
    type: str = "external"
    name: str
    version: str = "1.0"


class CreateEvaluationRequest(BaseModel):
    task_version_id: str
    agent: AgentMetadataInput
    candidate_patch_diff: str
    scoring_policy: str = "tests_v1"


class CreateTrialRequest(BaseModel):
    task_version_id: str
    agent: AgentMetadataInput = Field(default_factory=lambda: AgentMetadataInput(name="candidate-agent", version="1.0"))
    candidate_patch_diff: str = ""
    step_patches: Dict[str, str] = Field(default_factory=dict)
