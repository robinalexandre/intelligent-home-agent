#!/bin/sh
# Run before the filtering proxy starts (the browser-proxy-sites service, compose/browser.yml;
# docs/browser.md): writes what Squid reads about the sites that refuse a server.
# - vpn-sites.txt: BROWSER_VPN_SITES, reached through the VPN from the shared window;
# - home-sites.txt: BROWSER_HOME_SITES, reached through your home connection;
#   both comma-separated in the settings, one per line here, each with its subdomains (a
#   leading dot). Empty: an empty list, and nothing goes that way.
# - home-peer.conf: the home connection's proxy (BROWSER_HOME_PROXY, http://host:port) as
#   Squid's parent for the home sites, or nothing when it is unset.
#
# A non-empty list also carries the bot check's own domains (BOT_CHECK_SITES): DataDome
# serves its check and collects the browser's signals from them, compares the address they
# see with the site's, and blocks a visitor seen from two. Squid sends a domain in both
# lists through the home connection.
set -eu

BOT_CHECK_SITES="${BOT_CHECK_SITES-captcha-delivery.com,datadome.co}"
OUT="${SITES_DIR:-/sites}"
LISTS="${LISTS_DIR:-/lists}"

write_list() {
  sites="$1"
  if [ -n "$(printf '%s' "$sites" | tr -d ', ')" ]; then
    sites="$sites,$BOT_CHECK_SITES"
  fi
  printf '%s\n' "$sites" | tr ', ' '\n\n' | sed -e '/^$/d' -e 's/^\.*/./' > "$2.tmp"
  mv "$2.tmp" "$2"
  chmod 644 "$2"
}

write_peer() {
  proxy="${BROWSER_HOME_PROXY:-}"
  : > "$1.tmp"
  if [ -n "$proxy" ]; then
    address=${proxy#*://}
    address=${address%%/*}
    host=${address%:*}
    port=${address##*:}
    case "$port" in
      '' | *[!0-9]*)
        echo "browser-proxy-sites: BROWSER_HOME_PROXY ($proxy) must be http://host:port" >&2
        exit 1
        ;;
    esac
    printf '%s\n' \
      "cache_peer $host parent $port 0 no-query no-digest name=home connect-timeout=15" \
      "cache_peer_access home deny abroad" \
      "cache_peer_access home allow home_sites" \
      "cache_peer_access home deny all" > "$1.tmp"
  fi
  mv "$1.tmp" "$1"
  chmod 644 "$1"
}

# The addresses Squid takes Chrome's and the agent's requests from (one per line, read by
# its "acl browser src" and "acl agent src"): this stack's own, unless the networks use
# another range (PROXY_BROWSER_SRC, PROXY_AGENT_SRC; several addresses comma-separated).
write_addresses() {
  printf '%s\n' "$1" | tr ', ' '\n\n' | sed -e '/^$/d' > "$2.tmp"
  mv "$2.tmp" "$2"
  chmod 644 "$2"
}

write_addresses "${PROXY_BROWSER_SRC:-10.89.42.10/32}" "$OUT/browser-src.txt"
write_addresses "${PROXY_AGENT_SRC:-10.89.42.20/32}" "$OUT/agent-src.txt"
write_peer "$OUT/home-peer.conf"

# The site lists live in a folder of their own, which the agent writes from the exits set in
# the app (browser_exits.py) and Squid only reads: the home peer and the addresses above
# stay where the agent can't reach them. Its user owns the folder. The agent leaves a
# "managed" file there when the user first saves a change: from then on the settings rule,
# and the variables above are only the first values the lists were seeded with.
chown "${AGENT_UID:-10001}" "$LISTS" 2>/dev/null || true
chmod 755 "$LISTS"
if [ ! -e "$LISTS/managed" ]; then
  write_list "${BROWSER_VPN_SITES:-}" "$LISTS/vpn-sites.txt"
  write_list "${BROWSER_HOME_SITES:-}" "$LISTS/home-sites.txt"
fi
# Squid refuses to start without this one: the sites whose exit this server doesn't have.
[ -e "$LISTS/blocked-sites.txt" ] || : > "$LISTS/blocked-sites.txt"
chown "${AGENT_UID:-10001}" "$LISTS"/*.txt 2>/dev/null || true
