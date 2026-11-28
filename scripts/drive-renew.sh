#!/bin/sh
# Renew a drive's login in one command (docs/drives.md): iCloud Drive every 30 days, or an
# OAuth login the service revoked.
#   scripts/drive-renew.sh icloud
#       on the machine that runs the agent: logs the `icloud` remote in again inside the
#       rclone sidecar (asks for the password or code on this terminal), checks it, and
#       restarts the sidecar.
#   scripts/drive-renew.sh icloud user@server [ssh options...]
#       from your own computer, with rclone installed and a remote of the same name in its
#       config: logs it in again here, then replaces only that section of the server's
#       rclone config, through the SSH pipe, so the login never lands in a file on the
#       server (or anywhere else); the server's other remotes stay as they are.
#       DRIVE_RENEW_DIR is the agent's folder on the server (default: intelligent-home-agent,
#       under the SSH user's home).
# SKIP_RECONNECT=1 skips the login when it was just renewed by hand: only the copy and the
# check run. UPDATE_COMPOSE names another compose command, as for scripts/update.sh.
# Run it in a terminal of yours, not through an agent: the login asks for a code.
set -eu
[ $# -ge 1 ] || { echo "usage: $0 remote [user@server [ssh options...]]" >&2; exit 1; }
name=${1%:}
shift
case "$name" in
  "" | *[!A-Za-z0-9_.-]*) echo "not a remote name: $name" >&2; exit 1 ;;
esac
compose=${UPDATE_COMPOSE:-docker compose}

if [ $# -eq 0 ]; then
  cd "$(dirname "$0")/.."
  if [ "${SKIP_RECONNECT:-}" != 1 ]; then
    $compose run --rm -it --entrypoint rclone drive config reconnect "$name:"
  fi
  $compose restart drive >/dev/null
  $compose exec -T drive rclone lsd "$name:" >/dev/null
  echo "Login of $name: renewed and checked."
  exit 0
fi

dest=$1
shift
conf=$(rclone config file | tail -n 1)
grep -qx "\[$name\]" "$conf" || { echo "no remote $name in $conf" >&2; exit 1; }
if [ "${SKIP_RECONNECT:-}" != 1 ]; then
  rclone config reconnect "$name:"
fi
rclone lsd "$name:" >/dev/null

# Run inside the sidecar: the new section comes on stdin; the old one is replaced, the rest
# of the file kept; the login is checked before the backup goes.
swap='set -eu
f=/config/rclone/rclone.conf
new=$(cat)
case "$new" in
  "['"$name"']"*) ;;
  *) echo "input is not a ['"$name"'] section, nothing changed" >&2; exit 1 ;;
esac
touch "$f"
cp "$f" "$f.bak"
{
  awk '"'"'/^\[/{skip=($0=="['"$name"']")} !skip'"'"' "$f.bak"
  printf "\n%s\n" "$new"
} > "$f.tmp"
chmod 600 "$f.tmp"
mv "$f.tmp" "$f"
if ! rclone lsd '"$name"': >/dev/null; then
  mv "$f.bak" "$f"
  echo "the new login is refused on the server, the old config is back" >&2
  exit 1
fi
rm -f "$f.bak"'
encoded=$(printf '%s' "$swap" | base64 | tr -d '\n')
dir=${DRIVE_RENEW_DIR:-intelligent-home-agent}

awk -v head="[$name]" '/^\[/{keep=($0==head)} keep' "$conf" | grep -v '^$' |
  ssh "$@" "$dest" "cd '$dir' && $compose exec -T drive sh -c \"\$(echo $encoded | base64 -d)\" && $compose restart drive >/dev/null"
echo "Login of $name: renewed on $dest."
