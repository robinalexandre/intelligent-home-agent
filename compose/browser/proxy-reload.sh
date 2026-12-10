#!/bin/sh
# Run by browser-proxy-reload (compose/browser.yml), which shares Squid's process namespace:
# when the site lists the agent writes (the exits set in the app, browser_exits.py) change,
# Squid is sent a HUP, its reconfigure, so the new lists apply without a restart. A change
# in the home peer or in the addresses still waits for a restart of browser-proxy.
set -eu

DIR="${SITES_DIR:-/sites}"
EVERY="${RELOAD_EVERY:-5}"

state() {
  cat "$DIR/vpn-sites.txt" "$DIR/home-sites.txt" 2>/dev/null | cksum
}

last=$(state)
while :; do
  sleep "$EVERY"
  now=$(state)
  if [ "$now" != "$last" ]; then
    # The master is the lowest process number of the "squid" ones.
    master=$(pidof squid | tr ' ' '\n' | sort -n | head -n 1)
    if [ -n "$master" ] && kill -HUP "$master"; then
      echo "browser-proxy-reload: site lists changed, Squid told to read them again."
      last=$now
    else
      echo "browser-proxy-reload: Squid not found, will try again." >&2
    fi
  fi
done
