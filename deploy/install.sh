#!/bin/sh
# Installs Lineup on a new Debian or Ubuntu server: Docker, the code, the `lineup` command
# and a service that starts it at every boot. Run it as root, from a terminal or from a
# cloud config (deploy/cloud-init.yaml). docs/install.md says what it does, step by step.
#
#   curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sudo sh
#
# Run again, it changes nothing that is there already. Settings, from the environment or
# from /etc/lineup/install.env (a cloud config writes that file):
#   LINEUP_DIR    where the code goes (/opt/lineup)
#   LINEUP_REPO   the repository to clone (the project's own)
#   LINEUP_REF    the release tag or branch to check out (the latest release, which its
#                 images and the server's updates follow; main: the newest code, for
#                 developers, updated by hand)
#   LINEUP_SWAP   the swap file made on a machine with less than 3.5 GB of memory and no
#                 swap (2G; 0: none)
#   LINEUP_BUILD  yes: build the images here from the code, never pull the published ones
#                 (for developers; a build needs the memory and some minutes)
#   LINEUP_ADDRESS     the server's address for HTTPS, a name or an IP (its own public IPv4)
#   LINEUP_SETUP_HASH  the SHA-256 of a setup secret made in the user's browser (the site's
#                      cloud config); without it the server makes a code and shows it here
#   ACME_CA            another ACME directory than Let's Encrypt's (a test CA)
# A private address (a home server: 192.168.x.x, 10.x.x.x...) has no public certificate;
# the install asks which way instead, or takes it from:
#   LINEUP_HTTPS             tailscale (recommended): a name of your tailnet with a real
#                            certificate; or lan-http: no HTTPS, on the home network only
#   LINEUP_ACCEPT_HTTP=yes   lan-http only: you understand nothing is encrypted
#   LINEUP_TAILSCALE_AUTHKEY tailscale: an auth key, to sign in without a browser (from the
#                            environment or typed here, never from /etc/lineup/install.env)
set -eu

say() { printf '%s\n' "lineup: $*"; }
fail() { printf '%s\n' "lineup: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || fail "run this as root (sudo sh install.sh)."
if [ -r /etc/lineup/install.env ]; then
  # Only the settings above, in a plain form: the file is the cloud config's.
  # Never a Tailscale key from there: user data stays readable on the server.
  eval "$(grep -E '^(LINEUP_(DIR|REPO|REF|SWAP|ADDRESS|SETUP_HASH|HTTPS|ACCEPT_HTTP|BUILD)|ACME_CA)=[A-Za-z0-9_./:@+-]*$' \
    /etc/lineup/install.env)"
fi
if [ -r /etc/lineup/lineup.conf ] && [ -z "${LINEUP_HTTPS:-}" ]; then
  # Run again: the way chosen the first time stays, and with Tailscale the tailnet name it got.
  LINEUP_HTTPS=$(sed -n 's/^LINEUP_HTTPS=\([a-z-]*\)$/\1/p' /etc/lineup/lineup.conf)
  # Plain HTTP was accepted then, in so many words.
  [ "$LINEUP_HTTPS" != lan-http ] || LINEUP_ACCEPT_HTTP=yes
  if [ "$LINEUP_HTTPS" = tailscale ] && [ -z "${LINEUP_ADDRESS:-}" ]; then
    LINEUP_ADDRESS=$(sed -n 's/^LINEUP_ADDRESS=\([A-Za-z0-9.-]*\)$/\1/p' /etc/lineup/lineup.conf)
  fi
fi
if [ -r /etc/lineup/lineup.conf ] && [ -z "${LINEUP_BUILD:-}" ]; then
  LINEUP_BUILD=$(sed -n 's/^LINEUP_BUILD=\(yes\)$/\1/p' /etc/lineup/lineup.conf)
fi
LINEUP_DIR=${LINEUP_DIR:-/opt/lineup}
LINEUP_REPO=${LINEUP_REPO:-https://github.com/robinalexandre/lineup.git}
LINEUP_REF=${LINEUP_REF:-}
LINEUP_SWAP=${LINEUP_SWAP:-2G}
LINEUP_ADDRESS=${LINEUP_ADDRESS:-}
LINEUP_SETUP_HASH=${LINEUP_SETUP_HASH:-}
LINEUP_HTTPS=${LINEUP_HTTPS:-}
LINEUP_ACCEPT_HTTP=${LINEUP_ACCEPT_HTTP:-}
LINEUP_TAILSCALE_AUTHKEY=${LINEUP_TAILSCALE_AUTHKEY:-}
LINEUP_BUILD=${LINEUP_BUILD:-}
ACME_CA=${ACME_CA:-}
case "$LINEUP_BUILD" in
  "" | yes | no) ;;
  *) fail "LINEUP_BUILD is yes or no" ;;
esac
case "$LINEUP_HTTPS" in
  "" | public | tailscale | lan-http) ;;
  *) fail "LINEUP_HTTPS is tailscale or lan-http" ;;
esac
case "$LINEUP_SETUP_HASH" in
  "" | [0-9a-f]*) ;;
  *) fail "LINEUP_SETUP_HASH is a SHA-256 in hexadecimal" ;;
esac
[ -z "$LINEUP_SETUP_HASH" ] || [ "${#LINEUP_SETUP_HASH}" = 64 ] \
  || fail "LINEUP_SETUP_HASH is a SHA-256 in hexadecimal (64 characters)"

# shellcheck disable=SC1091
. /etc/os-release 2>/dev/null || fail "no /etc/os-release: this script knows Debian and Ubuntu."
case " ${ID:-} ${ID_LIKE:-} " in
  *" debian "* | *" ubuntu "*) ;;
  *) fail "this script knows Debian and Ubuntu; on ${PRETTY_NAME:-this system} follow docs/setup.md." ;;
esac

export DEBIAN_FRONTEND=noninteractive
missing=""
for tool in curl git; do
  command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
done
[ -e /etc/ssl/certs/ca-certificates.crt ] || missing="$missing ca-certificates"
command -v python3 >/dev/null 2>&1 || missing="$missing python3"
if [ -n "$missing" ]; then
  say "installing$missing"
  apt-get update -qq
  # shellcheck disable=SC2086
  apt-get install -y -qq $missing >/dev/null
fi

if ! docker compose version >/dev/null 2>&1; then
  say "installing Docker, from Docker's own script (get.docker.com)"
  # A directory of its own, never a fixed name in /tmp another user could make first.
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  curl -fsSL https://get.docker.com -o "$work/get-docker.sh"
  sh "$work/get-docker.sh" >/dev/null
  rm -rf "$work"
  trap - EXIT
fi
systemctl enable --now docker >/dev/null 2>&1 || true

memory_kb=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
if [ "$LINEUP_SWAP" != 0 ] && [ "$memory_kb" -lt 3500000 ] && [ -z "$(swapon --show=NAME --noheadings 2>/dev/null)" ] \
  && [ ! -e /swapfile ]; then
  say "adding a $LINEUP_SWAP swap file: this server has little memory for what Lineup may run"
  if fallocate -l "$LINEUP_SWAP" /swapfile 2>/dev/null && chmod 600 /swapfile && mkswap /swapfile >/dev/null \
    && swapon /swapfile 2>/dev/null; then
    echo "/swapfile none swap sw 0 0" >>/etc/fstab
  else
    swapoff /swapfile 2>/dev/null || true
    rm -f /swapfile
    say "no swap could be added here; Lineup may stop for lack of memory"
  fi
fi

latest_release() {
  # The newest published release's tag (v1.2.3), from the repository's releases page on
  # GitHub (no token); nothing when it cannot be read.
  slug=$(printf '%s' "$LINEUP_REPO" | sed -n 's#^https://github\.com/\([A-Za-z0-9_.-]*/[A-Za-z0-9_.-]*\)$#\1#p')
  slug=${slug%.git}
  [ -n "$slug" ] || return 0
  curl -fsSL --max-time 20 -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/$slug/releases/latest" 2>/dev/null \
    | sed -n 's/^ *"tag_name": *"\(v[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)",*$/\1/p' | head -n 1
}

if [ -d "$LINEUP_DIR/.git" ]; then
  say "the code is already in $LINEUP_DIR: kept as it is (lineup update fetches the new one)"
else
  if [ -z "$LINEUP_REF" ]; then
    # A release: its images are published, and the server's updates follow releases
    # (docs/updates.md). LINEUP_REF=main for the newest code instead.
    LINEUP_REF=$(latest_release)
    if [ -z "$LINEUP_REF" ]; then
      say "the latest release could not be found on GitHub: the newest code (main) instead"
      LINEUP_REF=main
    fi
  fi
  say "fetching the code ($LINEUP_REF) into $LINEUP_DIR"
  mkdir -p "$(dirname "$LINEUP_DIR")"
  git clone --quiet --branch "$LINEUP_REF" "$LINEUP_REPO" "$LINEUP_DIR"
fi

home_network() {
  # The home network's ranges: the only addresses plain HTTP is ever served on.
  case "$1" in
    10.* | 192.168.* | 172.1[6-9].* | 172.2[0-9].* | 172.3[01].* | 169.254.*) return 0 ;;
    *) return 1 ;;
  esac
}

private_address() {
  # No public certificate can name these: the home network's, and the carrier-grade NAT
  # range (an operator's shared address, a Tailscale 100.x.y.z).
  home_network "$1" && return 0
  case "$1" in
    127.* | 100.6[4-9].* | 100.[7-9][0-9].* | 100.1[01][0-9].* | 100.12[0-7].*) return 0 ;;
    *) return 1 ;;
  esac
}

can_ask() {
  # A person at a terminal (not a cloud config): the questions go to it, whatever stdin is
  # (curl ... | sudo sh). In a subshell: a failed redirection must not end the install.
  (true </dev/tty >/dev/tty) 2>/dev/null
}

ask_https() {
  # On /dev/tty: the two ways for a private address, and an explicit "yes" for the second.
  {
    say "this server's address, $LINEUP_ADDRESS, is private (a home network): no public"
    say "certificate can name it, and browsers and the Lineup app refuse a connection"
    say "without one. Two ways:"
    say "  1. Tailscale (recommended): the server joins your Tailscale network and gets a name"
    say "     such as lineup.<your tailnet>.ts.net, with a real HTTPS certificate. Your phone and"
    say "     computers need the Tailscale app, signed in to the same account (free for"
    say "     personal use)."
    say "  2. No HTTPS, on the home network only: the connection is not encrypted. Someone on"
    say "     the same Wi-Fi could see what you exchange, the pairing code included. Avoid it"
    say "     on a shared Wi-Fi."
  } >/dev/tty
  while :; do
    printf '%s' "lineup: your choice, 1 or 2 [1]: " >/dev/tty
    read -r answer </dev/tty || answer=1
    case "${answer:-1}" in
      1) LINEUP_HTTPS=tailscale; return 0 ;;
      2)
        if ! home_network "$LINEUP_ADDRESS"; then
          say "$LINEUP_ADDRESS is not an address of a home network: plain HTTP is not offered" >/dev/tty
          continue
        fi
        printf '%s' "lineup: type yes if you understand that nothing is encrypted: " >/dev/tty
        read -r answer </dev/tty || answer=""
        case "$answer" in
          yes | YES | Yes | oui | OUI | Oui) LINEUP_HTTPS=lan-http; LINEUP_ACCEPT_HTTP=yes; return 0 ;;
        esac ;;
    esac
  done
}

ask_tailscale_key() {
  [ -z "$LINEUP_TAILSCALE_AUTHKEY" ] || return 0
  {
    say "Tailscale: paste an auth key (admin console > Settings > Keys), or press Enter to sign"
    say "in from a link shown here in a moment."
    printf '%s' "lineup: auth key (hidden): "
  } >/dev/tty
  stty -echo </dev/tty 2>/dev/null || true
  read -r LINEUP_TAILSCALE_AUTHKEY </dev/tty || LINEUP_TAILSCALE_AUTHKEY=""
  stty echo </dev/tty 2>/dev/null || true
  printf '\n' >/dev/tty
  case "$LINEUP_TAILSCALE_AUTHKEY" in
    "" | tskey-*) ;;
    *) say "that is not a Tailscale auth key (tskey-...): the link instead" >/dev/tty
      LINEUP_TAILSCALE_AUTHKEY="" ;;
  esac
}

if [ -z "$LINEUP_ADDRESS" ]; then
  # The address this server goes out with (no packet is sent to find it).
  LINEUP_ADDRESS=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')
  [ -n "$LINEUP_ADDRESS" ] \
    || say "no address found: set LINEUP_ADDRESS in /etc/lineup/lineup.conf (a name or an IP)"
fi
# A private address, found or given: HTTPS comes another way, chosen here.
if [ -n "$LINEUP_ADDRESS" ] && private_address "$LINEUP_ADDRESS"; then
  if [ -z "$LINEUP_HTTPS" ] || [ "$LINEUP_HTTPS" = public ]; then
    if can_ask; then
      ask_https
    else
      say "this server's address, $LINEUP_ADDRESS, is private: no public certificate can name it."
      say "It joins your Tailscale network instead, for a real certificate on a .ts.net name"
      say "(docs/install.md, a server at home). For no HTTPS on the home network, set"
      say "LINEUP_HTTPS=lan-http and LINEUP_ACCEPT_HTTP=yes and run this again."
      LINEUP_HTTPS=tailscale
    fi
  fi
fi
LINEUP_HTTPS=${LINEUP_HTTPS:-public}
if [ "$LINEUP_HTTPS" = lan-http ]; then
  home_network "$LINEUP_ADDRESS" \
    || fail "plain HTTP is for an address of the home network only, never $LINEUP_ADDRESS"
  [ "$LINEUP_ACCEPT_HTTP" = yes ] \
    || fail "no HTTPS needs LINEUP_ACCEPT_HTTP=yes: nothing between your devices and the server is encrypted"
  say "no HTTPS: Lineup answers in plain HTTP on $LINEUP_ADDRESS, on the home network only."
fi
if [ "$LINEUP_HTTPS" = tailscale ] && can_ask; then
  ask_tailscale_key
fi

mkdir -p /etc/lineup
umask 022
cat >/etc/lineup/lineup.conf <<EOF
# Written by deploy/install.sh: where Lineup is, read by the lineup command.
LINEUP_DIR=$LINEUP_DIR
LINEUP_ADDRESS=$LINEUP_ADDRESS
LINEUP_HTTPS=$LINEUP_HTTPS
ACME_CA=$ACME_CA
LINEUP_BUILD=$LINEUP_BUILD
EOF
if [ -n "$LINEUP_TAILSCALE_AUTHKEY" ]; then
  # Root's only, read once to sign the server in, then deleted (deploy/lineup).
  (umask 077 && printf 'TS_AUTHKEY=%s\n' "$LINEUP_TAILSCALE_AUTHKEY" >/etc/lineup/tailscale.env)
fi
ln -sf "$LINEUP_DIR/deploy/lineup" /usr/local/bin/lineup
for unit in lineup.service lineup-apply.path lineup-apply.service lineup-update.path \
  lineup-update.service lineup-supervisor.service; do
  install -m 644 "$LINEUP_DIR/deploy/$unit" "/etc/systemd/system/$unit"
done
if [ ! -s /etc/lineup/supervisor.key ]; then
  # The secret the agent signs its asks to the supervisor with (deploy/supervisor.py), made
  # here once, root's alone; lineup start gives the agent its read-only copy.
  (umask 077 && python3 -c 'import secrets; print(secrets.token_hex(32))' >/etc/lineup/supervisor.key)
fi
install -m 755 "$LINEUP_DIR/deploy/motd.sh" /etc/update-motd.d/99-lineup 2>/dev/null || true
systemctl daemon-reload
systemctl enable lineup.service >/dev/null 2>&1
systemctl enable --now lineup-apply.path >/dev/null 2>&1
# The updates the agent asks for, once the user said yes (docs/updates.md).
systemctl enable --now lineup-update.path >/dev/null 2>&1
# The parts added from the app (docs/install.md): started by lineup start, which makes its
# folders, at every boot after.
systemctl enable lineup-supervisor.service >/dev/null 2>&1

if lineup configured; then
  say "already set up: starting it"
  systemctl start lineup.service
  lineup status
  exit 0
fi

say "installed. One step is left, the questions: a name, the AI model, where you live, how"
say "you talk to it. They write $LINEUP_DIR/.env, readable by root only."
if [ -n "$LINEUP_SETUP_HASH" ] && [ ! -e /var/lib/lineup/setup/drop/state.json ]; then
  # The secret stays in the user's browser; only its hash comes here, in root's folder,
  # which the page only reads (at its first start).
  install -d -m 755 /var/lib/lineup/setup
  install -d -m 750 -o root -g 10001 /var/lib/lineup/setup/status
  printf '%s\n' "$LINEUP_SETUP_HASH" >/var/lib/lineup/setup/status/given.sha256
  chmod 644 /var/lib/lineup/setup/status/given.sha256
fi
lineup setup
say "or answer them in this terminal instead:  sudo lineup setup --terminal"
