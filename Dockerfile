# Production container for AutoSWE Control Plane & Task Factory
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    AUTOSWE_ENV=production \
    AUTOSWE_DATA_DIR=/app/data \
    AUTOSWE_OUTPUT_DIR=/app/output_tasks \
    AUTOSWE_WORKSPACES_DIR=/app/workspace_repos

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml setup.py MANIFEST.in README.md /app/
COPY autoswe /app/autoswe
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps .

COPY target_repos /app/target_repos
COPY app_dashboard.py /app/app_dashboard.py

RUN mkdir -p /app/data /app/output_tasks /app/workspace_repos \
    && useradd -m -u 1000 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl --fail http://localhost:8000/readyz || exit 1

ENTRYPOINT ["python", "-m", "autoswe", "serve", "--host", "0.0.0.0", "--port", "8000"]
