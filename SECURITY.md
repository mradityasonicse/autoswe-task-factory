# 🛡️ AutoSWE: Security & Sandbox Isolation Policy

## 1. Security Tenets
AutoSWE operates under strict zero-trust sandbox execution principles when inspecting and running tests on arbitrary target codebases:
1. **Subprocess Isolation**: All test executions run with bounded timeouts (`timeout=30s`) and `stdin=subprocess.DEVNULL` to prevent interactive shell hijacking.
2. **Static AST Analysis**: Code parsing is performed statically via Python's native `ast` module at compile-time without executing unverified code.
3. **No Plain-Text Secrets**: API keys (e.g. `GEMINI_API_KEY`) are fetched strictly from runtime environment variables.
4. **Git Workspace Containment**: All git operations are strictly scoped to the repository directory (`git checkout HEAD -- .`), preventing out-of-boundary file system mutations.
5. **Non-Root Container**: Docker deployments enforce a non-root user (`appuser:appuser`, UID 1000).
