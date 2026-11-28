#!/bin/sh
# Whether the remote browser answers the agent (docs/browser.md): Chrome's control port,
# reached as the agent reaches it, from its own container through the browser-cdp relay.
# Waits for Chrome to come up after a start, then fails with what the stack says about it:
# the services' state, the browser's health log (the browser processes found) and the last
# log lines of the browser, its relay and its proxy. scripts/update.sh runs it when the
# stack has the browser.
#   scripts/browser-check.sh                       waits up to 3 minutes
#   BROWSER_CHECK_SECONDS=30 scripts/browser-check.sh
# UPDATE_COMPOSE names another compose command ("podman compose", "docker-compose").
set -eu
cd "$(dirname "$0")/.."
compose=${UPDATE_COMPOSE:-docker compose}
deadline=$(( $(date +%s) + ${BROWSER_CHECK_SECONDS:-180} ))
# Chrome only answers its control port with an IP or localhost as the host, as the agent
# resolves it (tools/browser.py).
probe='
import json, os, socket, sys, urllib.request
host = os.environ.get("BROWSER_CDP_HOST") or ""
port = int(os.environ.get("BROWSER_CDP_PORT") or "9223")
if not host:
    print("browser: BROWSER_CDP_HOST is empty, the agent has no remote browser")
    sys.exit(0)
ip = socket.getaddrinfo(host, port)[0][4][0]
with urllib.request.urlopen(f"http://{ip}:{port}/json/version", timeout=5) as response:
    print("browser: Chrome answers the agent through its relay,", json.load(response).get("Browser"))
'
# Where the sites of BROWSER_HOME_SITES go out, asked through browser-home's proxy as the
# filtering proxy hands them there.
home_probe='
import json, os, urllib.request
proxy = os.environ.get("BROWSER_HOME_PROXY") or ""
opener = urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy}))
try:
    with opener.open("https://ipinfo.io/json", timeout=15) as response:
        seen = json.load(response)
    print("home: the home sites go out from", seen.get("city"), seen.get("region"), seen.get("org"))
except Exception as exc:
    print("home: nothing goes out through the home connection:", type(exc).__name__, exc)
'
# What the update's output keeps, whether Chrome answers or not, never failing the check:
# the browser's restarts by the image's watchdog, its last health checks, the exit node the
# home connection uses and where its pages come out.
report() {
  if command -v docker >/dev/null 2>&1; then
    id=$($compose ps -q browser 2>/dev/null || true)
    if [ -n "$id" ]; then
      docker inspect --format 'browser: container started {{.State.StartedAt}}, {{.RestartCount}} restarts' "$id" || true
      docker inspect --format '{{range .State.Health.Log}}browser: health at {{.Start}}: exit {{.ExitCode}} {{.Output}}{{"\n"}}{{end}}' "$id" | grep -v '^$' || true
    fi
  fi
  $compose logs --no-log-prefix --since 48h browser 2>/dev/null \
    | grep -E 'SVC Watchdog|browser-profile|browser-start' | tail -n 30 | sed 's/^/browser: /' || true
  if $compose config --services 2>/dev/null | grep -qx browser-home; then
    $compose exec -T browser-home tailscale --socket=/tmp/tailscaled.sock exit-node list 2>&1 \
      | sed 's/^/home: /' || true
    printf '%s' "$home_probe" | $compose exec -T agent python - 2>&1 || true
  fi
}

while :; do
  if out=$($compose exec -T agent python -c "$probe" 2>&1); then
    echo "$out"
    report
    exit 0
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    break
  fi
  sleep 5
done
echo "browser: Chrome's control port does not answer the agent: $out" >&2
$compose ps browser browser-cdp browser-proxy >&2 || true
if command -v docker >/dev/null 2>&1; then
  id=$($compose ps -q browser 2>/dev/null || true)
  [ -z "$id" ] || docker inspect --format '{{range .State.Health.Log}}{{.Output}}{{end}}' "$id" >&2 || true
fi
$compose logs --tail=30 browser browser-cdp browser-proxy >&2 || true
report >&2
exit 1
