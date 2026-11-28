#!/bin/sh
# Run before the filtering proxy starts (the browser-proxy-sites service, compose/browser.yml):
# writes the sites the shared window reaches through the VPN (BROWSER_VPN_SITES) and
# through the exit node at home (BROWSER_HOME_SITES), comma-separated, as the lists
# Squid's dstdomain reads, one per line, each with its subdomains (a leading dot). Empty:
# an empty list, and nothing goes that way from the shared window.
#
# A list that isn't empty also carries the bot check vendors' own domains
# (BROWSER_BOT_CHECK_SITES): a vendor such as DataDome serves its check and collects the
# browser's signals from them, compares the address they see with the site's, and blocks
# a visitor seen from two (the server's and the VPN's or the home's). Squid sends a domain
# that is in both lists through the home connection.
set -eu

BOT_CHECK_SITES="${BROWSER_BOT_CHECK_SITES-captcha-delivery.com,datadome.co}"

write_list() {
  sites="$1"
  if [ -n "$(printf '%s' "$sites" | tr -d ', ')" ]; then
    sites="$sites,$BOT_CHECK_SITES"
  fi
  printf '%s\n' "$sites" | tr ', ' '\n\n' | sed -e '/^$/d' -e 's/^\.*/./' > "$2.tmp"
  mv "$2.tmp" "$2"
  chmod 644 "$2"
}

write_list "${BROWSER_VPN_SITES:-}" "${SITES_FILE:-/sites/vpn-sites.txt}"
write_list "${BROWSER_HOME_SITES:-}" "${HOME_SITES_FILE:-/sites/home-sites.txt}"
