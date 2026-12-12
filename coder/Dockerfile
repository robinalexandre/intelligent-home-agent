# The coder: Claude Code through the Agent SDK (which bundles the Claude Code binary) for the
# jobs, or Codex (JOBS_ENGINE=codex, fetched pinned at its first use into the volume), the
# Claude Code CLI for Remote Control, git and gh, Doppler for the dev secrets (DOPPLER_TOKEN),
# Python and Node for the repositories' own test suites. Add what your repositories need to build and test here.
# Built from the repository root (compose/coder.yml): docker build -f coder/Dockerfile .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && mkdir -p -m 755 /etc/apt/keyrings \
    && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
        -o /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list \
    && curl -fsSL https://packages.doppler.com/public/cli/gpg.DE2A7741A397C129.key \
        | gpg --dearmor -o /etc/apt/keyrings/doppler.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/doppler.gpg] https://packages.doppler.com/public/cli/deb/debian any-version main" \
        > /etc/apt/sources.list.d/doppler-cli.list \
    && apt-get update && apt-get install -y --no-install-recommends nodejs gh doppler \
    && npm install -g @anthropic-ai/claude-code@2.1.325 \
    && rm -rf /var/lib/apt/lists/* /root/.npm

# A wheel, so the Claude Code binary comes with the SDK. Pinned: the jobs' Remote Control
# goes through its internal control channel (coder/app.py, open_remote_control). httpx
# downloads Codex, with JOBS_ENGINE=codex, at its first use (coder/codex.py).
RUN pip install --only-binary=claude-agent-sdk "claude-agent-sdk==0.2.185" \
        "fastapi>=0.115" "uvicorn[standard]>=0.30" "httpx>=0.27" \
    && useradd --create-home --uid 10002 coder && mkdir /work && chown coder /work

# Codex's pin and its checked install, the agent's own (one place to bump it).
COPY src/lineup_agent/engine_cli.py /app/lineup_agent/engine_cli.py
RUN touch /app/lineup_agent/__init__.py
COPY coder /app/coder
COPY agents /app/agents
COPY clients/session_upload/session_upload.py /app/clients/session_upload/session_upload.py
COPY clients/session_upload/session_remote.py /app/clients/session_upload/session_remote.py
WORKDIR /app
RUN chmod +x /app/coder/entrypoint.sh
USER coder
# Transcripts on the volume, so a session resumes after a restart.
ENV HOME=/home/coder CODER_WORK=/work CLAUDE_CONFIG_DIR=/work/.claude CODEX_HOME=/work/.codex
EXPOSE 8100
VOLUME ["/work"]

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health')"

ENTRYPOINT ["/app/coder/entrypoint.sh"]
