"""Docker, Containerization & CI/CD Pipeline Synthesizer Skill."""
from typing import Dict, Any

class DockerCISynthesizer:
    """Software Engineering Skill: Containerization & GitHub Actions CI/CD Specialist."""

    @classmethod
    def generate_dockerfile(cls, python_version: str = "3.11-slim") -> str:
        return f"""# Multi-Stage Optimized Production Dockerfile
FROM python:{python_version} as builder
WORKDIR /app
COPY pyproject.toml requirements.txt* ./
RUN pip install --no-cache-dir -r requirements.txt || true

FROM python:{python_version} as runner
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY . .
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "autoswe", "run"]
"""

    @classmethod
    def generate_github_ci_yaml(cls) -> str:
        return """name: AutoSWE CI Verification
on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: Install dependencies
        run: pip install pytest pydantic rich requests
      - name: Run Test Suite
        run: pytest tests/
"""
