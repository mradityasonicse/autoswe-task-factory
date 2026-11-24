import os
from pathlib import Path
from typing import Optional, List
from pydantic import BaseModel, Field

class AutoSWEConfig(BaseModel):
    """Production Configuration for AutoSWE Task Factory."""
    
    # Environment & Paths
    base_dir: Path = Field(default_factory=lambda: Path(__file__).parent.parent.resolve())
    output_dir: Path = Field(default_factory=lambda: Path(__file__).parent.parent.resolve() / "output_tasks")
    default_repo: Path = Field(default_factory=lambda: Path(__file__).parent.parent.resolve() / "target_repos" / "mini_ecommerce")
    
    # Execution & Sandboxing
    timeout_seconds: int = 30
    max_self_heal_attempts: int = 3
    sandbox_mode: str = "subprocess_isolated"  # "subprocess_isolated" or "docker"
    clean_git_on_exit: bool = True
    
    # LLM Provider Configuration
    provider: str = Field(default="deterministic")  # "gemini", "openai", "anthropic", "deterministic"
    gemini_api_key: Optional[str] = Field(default_factory=lambda: os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    openai_api_key: Optional[str] = Field(default_factory=lambda: os.environ.get("OPENAI_API_KEY"))
    anthropic_api_key: Optional[str] = Field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY"))
    model_name: str = "gemini-2.5-flash"
    temperature: float = 0.2
    
    # Telemetry
    log_level: str = "INFO"
    export_json_telemetry: bool = True

# Global singleton configuration
config = AutoSWEConfig()
