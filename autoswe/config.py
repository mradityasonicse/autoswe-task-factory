import os
from pathlib import Path
from typing import Dict, Optional
from pydantic import BaseModel, Field


class AutoSWEConfig(BaseModel):
    """Production Configuration for AutoSWE Control Plane & Task Factory."""

    # Environment & Paths
    env: str = Field(default_factory=lambda: os.environ.get("AUTOSWE_ENV", "local"))
    base_dir: Path = Field(default_factory=lambda: Path(__file__).parent.parent.resolve())
    data_dir: Path = Field(default_factory=lambda: Path(os.environ.get("AUTOSWE_DATA_DIR", Path(__file__).parent.parent.resolve() / "data")))
    output_dir: Path = Field(default_factory=lambda: Path(os.environ.get("AUTOSWE_OUTPUT_DIR", Path(__file__).parent.parent.resolve() / "output_tasks")))
    workspaces_dir: Path = Field(default_factory=lambda: Path(os.environ.get("AUTOSWE_WORKSPACES_DIR", Path(__file__).parent.parent.resolve() / "workspace_repos")))
    default_repo: Path = Field(default_factory=lambda: Path(os.environ.get("AUTOSWE_DEFAULT_REPO", Path(__file__).parent.parent.resolve() / "target_repos" / "mini_ecommerce")))

    # Persistence & Artifacts
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "AUTOSWE_DATABASE_URL",
            f"sqlite:///{(Path(__file__).parent.parent.resolve() / 'data' / 'autoswe.db').as_posix()}",
        )
    )

    # Execution & Sandboxing
    timeout_seconds: int = int(os.environ.get("AUTOSWE_TIMEOUT_SECONDS", "120"))
    max_self_heal_attempts: int = 3
    sandbox_mode: str = "subprocess_isolated"  # "subprocess_isolated" or "docker"
    prefer_docker: bool = Field(default_factory=lambda: os.environ.get("AUTOSWE_PREFER_DOCKER", "false").lower() == "true")
    clean_git_on_exit: bool = True
    max_concurrent_jobs: int = int(os.environ.get("AUTOSWE_MAX_WORKERS", "4"))
    retention_days: int = 30

    # Security & Auth
    auth_required: bool = Field(default_factory=lambda: os.environ.get("AUTOSWE_AUTH_REQUIRED", "false").lower() == "true")
    default_org_id: str = "org_default"
    api_tokens: Dict[str, Dict[str, str]] = Field(
        default_factory=lambda: {
            os.environ.get("AUTOSWE_ADMIN_TOKEN", "autoswe-admin-dev"): {
                "user_id": "usr_admin",
                "org_id": "org_default",
                "role": "admin",
            },
            os.environ.get("AUTOSWE_REVIEWER_TOKEN", "autoswe-reviewer-dev"): {
                "user_id": "usr_reviewer",
                "org_id": "org_default",
                "role": "reviewer",
            },
            os.environ.get("AUTOSWE_MEMBER_TOKEN", "autoswe-member-dev"): {
                "user_id": "usr_member",
                "org_id": "org_default",
                "role": "member",
            },
            os.environ.get("AUTOSWE_EVAL_TOKEN", "autoswe-eval-dev"): {
                "user_id": "usr_eval_worker",
                "org_id": "org_default",
                "role": "eval_worker",
            },
        }
    )

    # LLM Provider Configuration
    provider: str = Field(default="deterministic")
    gemini_api_key: Optional[str] = Field(default_factory=lambda: os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    openai_api_key: Optional[str] = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY"))
    anthropic_api_key: Optional[str] = Field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY"))
    model_name: str = "gemini-2.5-flash"
    temperature: float = 0.2

    # Telemetry
    log_level: str = os.environ.get("AUTOSWE_LOG_LEVEL", "INFO")
    export_json_telemetry: bool = True


config = AutoSWEConfig()
