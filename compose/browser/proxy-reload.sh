#!/bin/sh
# Run by browser-proxy-reload (compose/browser.yml), which shares Squid's process namespace:
# when the site lists the agent writes (the exits set in the app, browser_exits.py) change,
# Squid is sent a HUP, its reconfigure, so the new lists apply without a restart. A change
# in the home peer or in the addresses still waits for a restart of browser-proxy.
set -eu

DIR="${LISTS_DIR:-/lists}"
EVERY="${RELOAD_EVERY:-5}"

# One checksum per file, with its name: a domain moved from one list to another changes two
# of them, where the checksum of the lists run together would not change at all.
state() {
  cksum "$DIR/vpn-sites.txt" "$DIR/home-sites.txt" "$DIR/blocked-sites.txt" 2>/dev/null || true
}

# Empty at first, so that one HUP follows the start: the lists may have changed while this
# watcher was down.
last=""
while :; do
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
  sleep "$EVERY"
done
