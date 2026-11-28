#!/bin/sh
# Run by the linuxserver image at start, after its own setup copied the Selkies page into
# the web root (compose/browser.yml): adds the phone helper (compose/browser/viewer/
# agent-mobile.js) to that page. The dashboard's source folder gets it too, as the web root
# is copied again from it.
set -eu

SHARE="${SELKIES_SHARE:-/usr/share/selkies}"
SCRIPT="${VIEWER_SCRIPT:-/opt/agent/agent-mobile.js}"
TAG='<script src="agent-mobile.js"></script>'

for dir in "$SHARE/web" "$SHARE/selkies-dashboard"; do
  [ -f "$dir/index.html" ] || continue
  cp "$SCRIPT" "$dir/agent-mobile.js"
  chmod 644 "$dir/agent-mobile.js"
  if ! grep -q 'src="agent-mobile.js"' "$dir/index.html"; then
    # First in <head>: it must run before the page's own scripts read the address.
    sed -i "s#<head>#<head>$TAG#" "$dir/index.html"
  fi
done
