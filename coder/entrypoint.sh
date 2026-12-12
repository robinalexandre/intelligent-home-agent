#!/bin/sh
# git pushes and clones authenticate through gh, which reads GH_TOKEN; commits carry the
# user's identity. Then, in the background: Claude Code's Remote Control (once turned on),
# the sessions sent to the hub (coder/hub_report.py, once paired), with
# CODER_SYNC_REPOS=true the repositories kept in sync for it, and the disk kept clean
# (coder/cleanup.py); in front, the jobs service.
set -eu
# The coder's own processes ignore the user site (~/.local): a package that a session put
# there with `pip install --user` would otherwise shadow the image's own and could stop the
# coder from starting. Sessions keep their own.
if [ -n "${GH_TOKEN:-}" ]; then
  gh auth setup-git >/dev/null 2>&1 || echo "gh auth setup-git failed" >&2
fi
git config --global user.name "${GIT_AUTHOR_NAME:-coder}"
git config --global user.email "${GIT_AUTHOR_EMAIL:-coder@invalid}"
git config --global init.defaultBranch main
python -s -m coder.setup || echo "coder setup failed" >&2
if [ -n "${GH_TOKEN:-}" ] && [ "${CODER_SYNC_REPOS:-false}" = "true" ]; then
  python -s -m coder.sync_repos --loop &
fi
python -s -m coder.cleanup --loop &
python -s -m coder.hub_report --loop &
# What the Lineup app sends to the coder's sessions: asks nothing until it is paired and
# turned on in the container (docs/sessions.md, "From the app").
python -I /app/clients/session_upload/session_remote.py run &
python -s -m coder.remote_control &
exec python -s -m uvicorn coder.app:app --host 0.0.0.0 --port 8100
