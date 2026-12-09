#!/bin/bash
# Makes the notes folder a clone of the config repository once (unlocked with the git-crypt
# key), then runs the sync engine's bridge (sync.sh bridge) every BRIDGE_EVERY_SECONDS: what
# Syncthing brought is committed and pushed, what the git computers pushed is merged in.
# The token is read from the environment by git's credential helper at each fetch and push;
# it is never written to disk.
set -u
DIR=${BRIDGE_DIR:-/notes}
if [ -z "${BRIDGE_REPO:-}" ] && [ -n "${NOTES_REPO:-}" ]; then
  case "$NOTES_REPO" in
    *://*) BRIDGE_REPO=$NOTES_REPO ;;
    *) BRIDGE_REPO="https://github.com/$NOTES_REPO.git" ;;
  esac
fi
: "${BRIDGE_REPO:?the bridge needs NOTES_REPO, the config repository (owner/repo)}"
: "${BRIDGE_GITHUB_TOKEN:?the bridge needs GITHUB_TOKEN, allowed to write that repository}"
MACHINE=${BRIDGE_MACHINE:-server}

# shellcheck disable=SC2016 # expanded by git's shell at each use, never stored
git config --global credential.helper '!f() { echo username=x-access-token; echo "password=$BRIDGE_GITHUB_TOKEN"; }; f'
git config --global user.name "${BRIDGE_GIT_NAME:-config bridge}"
git config --global user.email "${BRIDGE_GIT_EMAIL:-config-bridge@localhost.invalid}"
git config --global --add safe.directory "$DIR"

if [ ! -d "$DIR/.git" ]; then
  # Syncthing's own marker may be there already; any other file means the folder is not
  # this repository's, and is left alone.
  if [ -n "$(find "$DIR" -mindepth 1 -maxdepth 1 ! -name '.st*' -print -quit 2> /dev/null)" ]; then
    echo "bridge: $DIR holds files but no clone of $BRIDGE_REPO; nothing done" >&2
    exit 1
  fi
  tmp=$(mktemp -d)
  git clone -q "$BRIDGE_REPO" "$tmp/clone" || exit 1
  cp -a "$tmp/clone/." "$DIR/" && rm -rf "$tmp"
fi
cd "$DIR" || exit 1
if [ -n "${BRIDGE_CRYPT_KEY:-}" ] && [ ! -f .git/git-crypt/keys/default ]; then
  key=$(mktemp)
  printf '%s' "$BRIDGE_CRYPT_KEY" | base64 -d > "$key" && git-crypt unlock "$key"
  rc=$?
  rm -f "$key"
  [ "$rc" -eq 0 ] || {
    echo "bridge: could not unlock the encrypted folders" >&2
    exit 1
  }
fi
# Encrypted folders without the key: their files would be committed in clear.
if grep -q 'filter=git-crypt' .gitattributes 2> /dev/null && [ ! -f .git/git-crypt/keys/default ]; then
  echo "bridge: the repository encrypts folders (git-crypt): set NOTES_CRYPT_KEY" >&2
  exit 1
fi
printf '%s\n' "$MACHINE" > .machine
# This node only bridges: a sync started here by mistake must not capture anything.
if [ ! -f "machines/$MACHINE.json" ]; then
  mkdir -p machines
  printf '{\n  "syncMode": "syncthing",\n  "backupOnly": true\n}\n' > "machines/$MACHINE.json"
fi
[ -f sync.sh ] || {
  echo "bridge: $BRIDGE_REPO holds no sync engine (sync.sh); set the config sync up first" >&2
  exit 1
}

last=""
while true; do
  bash sync.sh bridge > /dev/null 2>&1
  err=$(cat .state/error 2> /dev/null)
  if [ "$err" != "$last" ]; then
    if [ -n "$err" ]; then echo "bridge: $err"; else echo "bridge: in step"; fi
    last=$err
  fi
  sleep "${BRIDGE_EVERY_SECONDS:-60}"
done
