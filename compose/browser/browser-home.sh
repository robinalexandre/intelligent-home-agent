#!/bin/sh
# The browser-home service's start (compose/browser-home.yml, docs/browser.md): Tailscale
# in kernel mode, joined to your tailnet with its own node, whose traffic leaves through a
# Linux exit node on your home connection (BROWSER_HOME_EXIT_NODE). The proxy beside it
# (browser-home-proxy, in its network, on the internal browser_home network only) is where
# the filtering proxy hands the sites of BROWSER_HOME_SITES.
# Without the exit node, or without an auth key before its first login, it stays off and
# idle: the rest of the stack runs as before, and those sites fail instead of going out
# from this machine's address.
set -eu

idle() {
  echo "browser-home: $1; the home connection stays off (docs/browser.md)."
  trap 'exit 0' TERM INT
  while :; do
    sleep 3600 &
    wait $! || true
  done
}

# The exit node chosen in the app (browser-home-control) outlasts the variable, which is
# only where it started from.
CHOSEN="${TS_STATE_DIR:-/var/lib/tailscale}/exit-node"
if [ -s "$CHOSEN" ]; then
  BROWSER_HOME_EXIT_NODE=$(head -n 1 "$CHOSEN")
fi
if [ -z "${BROWSER_HOME_EXIT_NODE:-}" ]; then
  idle "BROWSER_HOME_EXIT_NODE is not set"
fi
# Tailscale resolves an exit node's name only once it has the tailnet's map, never at
# `tailscale up`: a name there makes the node exit at every start and restart in a loop.
case "$BROWSER_HOME_EXIT_NODE" in
  [0-9]*.*.*.* | *:*) ;;
  *) idle "BROWSER_HOME_EXIT_NODE ($BROWSER_HOME_EXIT_NODE) must be the exit node's Tailscale address (100.x.y.z), not its name" ;;
esac
if [ -z "${TS_AUTHKEY:-}" ] && [ ! -s "${TS_STATE_DIR:-/var/lib/tailscale}/tailscaled.state" ]; then
  idle "BROWSER_HOME_TS_AUTHKEY is not set and this node never logged in"
fi
# --reset: `tailscale up` refuses to start when the node's saved settings hold one it isn't
# given again, and restarts in a loop. LAN access keeps the home network's proxy reachable.
export TS_EXTRA_ARGS="--reset --exit-node=${BROWSER_HOME_EXIT_NODE} --exit-node-allow-lan-access"
exec /usr/local/bin/containerboot
