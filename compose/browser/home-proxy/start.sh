#!/bin/sh
# The HTTP proxy the filtering proxy hands BROWSER_HOME_SITES to (compose/browser-home.yml,
# docs/browser.md). It runs in browser-home's network, where Tailscale runs in kernel mode
# with the exit node, so a page's connections are opened by Linux's own TCP stack and leave
# through the exit node as plain packets: one path from the server to the site.
#
# It listens on the internal browser_home network only (never on tailscale0: nobody on
# your tailnet can use it), and its connections leave from the node's Tailscale address and
# from nothing else: without Tailscale (not started, idle, stopped) there is no such
# address, the proxy doesn't start or can't connect, and those sites fail instead of going
# out from the server's.
set -eu

LISTEN="${PROXY_LISTEN:-10.89.44.40}"
PORT="${PROXY_PORT:-1055}"
ALLOW="${PROXY_ALLOW:-10.89.44.0/24}"
CONF="${PROXY_CONF:-/etc/tinyproxy/home.conf}"

tailscale_ip() {
  ip -4 -o addr show dev tailscale0 2>/dev/null | awk '{ split($4, a, "/"); print a[1]; exit }'
}

echo "browser-home-proxy: waiting for Tailscale (tailscale0) in browser-home's network."
until address=$(tailscale_ip) && [ -n "$address" ]; do
  sleep 5
done

printf '%s\n' \
  "Port $PORT" \
  "Listen $LISTEN" \
  "Bind $address" \
  "Allow $ALLOW" \
  "Timeout 600" \
  "MaxClients 100" \
  "DisableViaHeader Yes" \
  "ConnectPort 443" \
  "ConnectPort 80" \
  "LogLevel Warning" > "$CONF"
echo "browser-home-proxy: listening on $LISTEN:$PORT, leaving from $address."
tinyproxy -d -c "$CONF" &
proxy=$!
trap 'kill "$proxy" 2>/dev/null; exit 0' TERM INT
# When browser-home restarts, its network is a new one and this container is left in the
# old: once the address is gone, it exits, and Docker starts it again in the new network.
while kill -0 "$proxy" 2>/dev/null; do
  sleep "${PROXY_WATCH_SECONDS:-15}" &
  wait $! || true
  if [ "$(tailscale_ip)" != "$address" ]; then
    echo "browser-home-proxy: Tailscale's address changed or went away; starting again."
    kill "$proxy" 2>/dev/null || true
    exit 1
  fi
done
exit 1
