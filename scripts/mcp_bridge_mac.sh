#!/bin/sh
# Keeps an MCP server running on this Mac for the agent (scripts/mcp_bridge.py): a token,
# and a LaunchAgent that serves the server on the Mac's Tailscale address while you are
# logged in. Run it on the Mac, from the repository:
#
#   sh scripts/mcp_bridge_mac.sh NAME [--port PORT] [--env KEY=VALUE]... -- COMMAND...
#   sh scripts/mcp_bridge_mac.sh NAME remove
#
# e.g. Leclerc Drive (docs/groceries.md):
#   sh scripts/mcp_bridge_mac.sh grocery --env LECLERC_CHROME_PORT=9333 \
#     --env LECLERC_MAX_RETRIES=0 -- npx -y mcp-leclerc-drive@0.3.0
#
# Run it again to update; the token is kept. It prints the address and where the token is.
set -eu

[ "$(uname -s)" = Darwin ] || { echo "Run this on the Mac (elsewhere: run scripts/mcp_bridge.py)."; exit 1; }
[ $# -ge 2 ] || { sed -n '2,14p' "$0"; exit 1; }
NAME=$1
shift
case "$NAME" in *[!a-z0-9-]*|"") echo "NAME is lowercase letters, digits and dashes."; exit 1;; esac

LABEL="org.intelligent-home-agent.mcp-$NAME"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
TOKEN_FILE="$HOME/.config/intelligent-home-agent/$NAME-token"
LOG="$HOME/Library/Logs/mcp-$NAME.log"
REPO=$(cd "$(dirname "$0")/.." && pwd)

if [ "$1" = remove ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Removed. The token stays in $TOKEN_FILE."
  exit 0
fi

xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

PORT=8931
ENV_XML=""
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT=$2; shift 2;;
    --env)
      key=${2%%=*}; value=${2#*=}
      ENV_XML="$ENV_XML    <key>$(xml "$key")</key><string>$(xml "$value")</string>
"
      shift 2;;
    --) shift; break;;
    *) echo "Unknown: $1 (the server's command goes after --)"; exit 1;;
  esac
done
[ $# -gt 0 ] || { echo "The server's command goes after --."; exit 1; }
COMMAND_XML=""
for part in "$@"; do
  COMMAND_XML="$COMMAND_XML    <string>$(xml "$part")</string>
"
done

tailscale_cli=$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/Tailscale)
address=$("$tailscale_cli" ip -4 2>/dev/null | head -n 1)
[ -n "$address" ] || { echo "Tailscale is not connected on this Mac."; exit 1; }
python=$(command -v python3) || { echo "python3 is missing."; exit 1; }
tool=$(command -v "$1") || { echo "$1 is missing (for npx: brew install node)."; exit 1; }
tool_dir=$(dirname "$tool")

if [ ! -s "$TOKEN_FILE" ]; then
  mkdir -p "$(dirname "$TOKEN_FILE")"
  (umask 077 && openssl rand -hex 32 > "$TOKEN_FILE")
  echo "New token in $TOKEN_FILE."
fi
chmod 600 "$TOKEN_FILE"

mkdir -p "$(dirname "$PLIST")" "$(dirname "$LOG")"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$python</string>
    <string>$(xml "$REPO")/scripts/mcp_bridge.py</string>
    <string>--host</string><string>$address</string>
    <string>--port</string><string>$PORT</string>
    <string>--name</string><string>$NAME</string>
    <string>--</string>
$COMMAND_XML  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$(xml "$tool_dir"):/usr/bin:/bin:/usr/sbin:/sbin</string>
$ENV_XML  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$(xml "$LOG")</string>
  <key>StandardErrorPath</key><string>$(xml "$LOG")</string>
</dict>
</plist>
PLIST

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Running on http://$address:$PORT/mcp (log: $LOG)."
echo "On the server, in .env: that address, and the token from $TOKEN_FILE"
echo "(for a grocery drive: GROCERY_MCP_URL and GROCERY_MCP_TOKEN, docs/groceries.md)."
