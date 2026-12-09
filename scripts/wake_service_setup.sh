#!/bin/sh
# Sets up the wake service on a computer the agent wakes at home (docs/wake.md): a token, a
# copy of scripts/wake_service.py in ~/.config/intelligent-home-agent, and a listener on the
# wake port, on one address only, that runs it for each connection while you are logged in
# (a LaunchAgent on macOS, a systemd user socket on Linux). Run it on that computer, from the
# repository:
#   sh scripts/wake_service_setup.sh [--address <ip>] [--then '<command>']   set up or update
#   sh scripts/wake_service_setup.sh remove                                  stop and remove it
# --address: where it listens; by default the computer's address on the home network (the
# one its default route leaves from). Give its tailnet address to reach it over Tailscale.
# --then: a command run on each wake (the sync of your notes). WAKE_PORT picks another port
# than 8932. Windows: not covered (docs/wake.md).
set -eu

NAME=intelligent-home-agent-wake
CONFIG="$HOME/.config/intelligent-home-agent"
TOKEN_FILE="$CONFIG/wake-token"
THEN_FILE="$CONFIG/wake-then"
SERVICE="$CONFIG/wake-service.py"
OLD_SERVICE="$CONFIG/wake-service.sh"
PORT="${WAKE_PORT:-8932}"
REPO=$(cd "$(dirname "$0")/.." && pwd)
SYSTEM=$(uname -s)

case "$SYSTEM" in
  Darwin)
    PLIST="$HOME/Library/LaunchAgents/$NAME.plist"
    LOG="$HOME/Library/Logs/$NAME.log"
    ;;
  Linux)
    UNITS="$HOME/.config/systemd/user"
    LOG="$CONFIG/wake.log"
    ;;
  *)
    echo "macOS or Linux only; on Windows see docs/wake.md."
    exit 1
    ;;
esac

if [ "${1:-}" = remove ]; then
  if [ "$SYSTEM" = Darwin ]; then
    launchctl bootout "gui/$(id -u)/$NAME" 2>/dev/null || true
    rm -f "$PLIST"
  else
    systemctl --user disable --now "$NAME.socket" 2>/dev/null || true
    rm -f "$UNITS/$NAME.socket" "$UNITS/$NAME@.service"
    systemctl --user daemon-reload
  fi
  rm -f "$SERVICE" "$OLD_SERVICE"
  echo "Removed. The token stays in $TOKEN_FILE."
  exit 0
fi

ADDRESS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --address) ADDRESS="${2:-}"; shift 2 ;;
    --then)
      [ -n "${2:-}" ] || { echo "usage: $0 [--address <ip>] [--then '<command>'] | remove"; exit 2; }
      mkdir -p "$CONFIG"
      (umask 077 && printf '%s\n' "$2" > "$THEN_FILE")
      shift 2
      ;;
    *) echo "usage: $0 [--address <ip>] [--then '<command>'] | remove"; exit 2 ;;
  esac
done

if [ -z "$ADDRESS" ]; then
  if [ "$SYSTEM" = Darwin ]; then
    card=$(route -n get default 2>/dev/null | awk '/interface:/ {print $2}')
    [ -n "$card" ] && ADDRESS=$(ipconfig getifaddr "$card" 2>/dev/null || true)
  else
    ADDRESS=$(ip -4 route get 192.0.2.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')
  fi
fi
[ -n "$ADDRESS" ] || { echo "No address on the home network found: give one with --address."; exit 1; }
python=$(command -v python3) || { echo "python3 is missing."; exit 1; }

mkdir -p "$CONFIG"
if [ ! -s "$TOKEN_FILE" ]; then
  (umask 077 && "$python" -c 'import secrets; print(secrets.token_hex(32))' > "$TOKEN_FILE")
  echo "New token in $TOKEN_FILE."
fi
chmod 600 "$TOKEN_FILE"
cp "$REPO/scripts/wake_service.py" "$SERVICE"
chmod 700 "$SERVICE"
# The service before the challenge took the token in clear: gone with this update.
rm -f "$OLD_SERVICE"

if [ "$SYSTEM" = Darwin ]; then
  mkdir -p "$(dirname "$PLIST")" "$(dirname "$LOG")"
  # inetd-style: launchd holds the port and starts the service per connection, which then
  # leaves caffeinate and the command running after it answers (AbandonProcessGroup).
  cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$NAME</string>
  <key>ProgramArguments</key>
  <array><string>$python</string><string>$SERVICE</string></array>
  <key>EnvironmentVariables</key>
  <dict><key>WAKE_LOG</key><string>$LOG</string></dict>
  <key>Sockets</key>
  <dict>
    <key>Listener</key>
    <dict>
      <key>SockNodeName</key><string>$ADDRESS</string>
      <key>SockServiceName</key><string>$PORT</string>
      <key>SockType</key><string>stream</string>
      <key>SockFamily</key><string>IPv4</string>
    </dict>
  </dict>
  <key>inetdCompatibility</key><dict><key>Wait</key><false/></dict>
  <key>AbandonProcessGroup</key><true/>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)/$NAME" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
else
  mkdir -p "$UNITS"
  cat > "$UNITS/$NAME.socket" <<UNIT
[Unit]
Description=Wake service for Lineup (docs/wake.md)

[Socket]
ListenStream=$ADDRESS:$PORT
FreeBind=true
Accept=yes

[Install]
WantedBy=sockets.target
UNIT
  cat > "$UNITS/$NAME@.service" <<UNIT
[Unit]
Description=Wake service for Lineup, one connection

[Service]
ExecStart=$python $SERVICE
StandardInput=socket
StandardOutput=socket
StandardError=journal
KillMode=process
UNIT
  systemctl --user daemon-reload
  systemctl --user enable "$NAME.socket"
  systemctl --user restart "$NAME.socket"
fi

echo "Listening on $ADDRESS:$PORT (log: $LOG)."
echo "On the agent's server, in this computer's WAKE_DEVICES entry:"
echo "  \"host\":\"$ADDRESS\",\"wake_port\":$PORT,\"wake_token\":\"<the token in $TOKEN_FILE>\""
