#!/bin/bash
# The wake service of a computer the agent wakes at home (docs/wake.md). The system starts it
# for each connection on the wake port (launchd on macOS, a systemd socket on Linux), the
# connection on stdin and stdout. One line comes in: the token, then how many minutes to
# stay awake. A good one keeps the computer awake that long and runs the command the setup
# was given (the notes' sync, which starts the handoff runs due here).
# scripts/wake_service_setup.sh copies it to ~/.config/intelligent-home-agent.
CONFIG="$HOME/.config/intelligent-home-agent"
TOKEN_FILE="$CONFIG/wake-token"
THEN_FILE="$CONFIG/wake-then"
LOG="${WAKE_LOG:-$CONFIG/wake.log}"

note() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$LOG"; }

line=""
IFS= read -r -t 5 line || true
line=${line%$'\r'}
token=${line%% *}
minutes=${line#"$token"}
minutes=${minutes// /}
expected=$(cat "$TOKEN_FILE" 2> /dev/null)
if [ -z "$expected" ] || [ "$token" != "$expected" ]; then
  echo denied
  note "refused a wake (wrong token)"
  exit 0
fi
case "$minutes" in '' | *[!0-9]*) minutes=15 ;; esac
[ "$minutes" -lt 1 ] && minutes=1
[ "$minutes" -gt 240 ] && minutes=240

# Taken before answering: a Mac woken by the network may be in a dark wake that ends a few
# seconds in.
seconds=$((minutes * 60))
if command -v caffeinate > /dev/null 2>&1; then
  nohup caffeinate -ims -t "$seconds" > /dev/null 2>&1 < /dev/null &
elif command -v systemd-inhibit > /dev/null 2>&1; then
  nohup systemd-inhibit --what=sleep:idle --why="woken by the agent" sleep "$seconds" \
    > /dev/null 2>&1 < /dev/null &
fi
echo "awake $minutes"
exec > /dev/null 2>> "$LOG" < /dev/null
note "awake for $minutes min"
if [ -s "$THEN_FILE" ]; then
  nohup bash -c "$(cat "$THEN_FILE")" >> "$LOG" 2>&1 < /dev/null &
fi
