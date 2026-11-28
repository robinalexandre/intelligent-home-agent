#!/bin/sh
# Run by the linuxserver image at start, after its own setup, before the browser starts
# (compose/browser.yml).
#
# Google Chrome refuses its debugging port, the agent's only way in, on its default profile
# folder (~/.config/google-chrome, Chrome 136 and later), so the profile lives in
# ~/chrome-profile (CHROME_CLI's --user-data-dir), with Chrome as with Chromium (the image
# for arm64 machines, BROWSER_IMAGE). Both keep their default folder in the browser_profile
# volume, and lock their cookies and saved passwords with the same key
# (--password-store=basic, set by both images), so one reads the other's profile as it is:
# the first time ~/chrome-profile is missing, the profile found in a default folder is
# copied there once, and that folder stays untouched beside it, to go back to. Chrome's
# own default folder (an earlier Chrome start) is the newer one and is taken first.
#
# The image only writes its start command (autostart) when there is none, so one left by
# the other image, which calls a launcher this one doesn't have, is replaced.
set -eu

HOME_DIR="${BROWSER_HOME:-/config}"
AUTOSTART="${BROWSER_AUTOSTART:-/defaults/autostart_wayland}"
NEW="$HOME_DIR/chrome-profile"

for OLD in "$HOME_DIR/.config/google-chrome" "$HOME_DIR/.config/chromium"; do
  if [ -d "$OLD" ] && [ ! -e "$NEW" ]; then
    rm -rf "$NEW.copying"
    cp -a "$OLD" "$NEW.copying"
    mv "$NEW.copying" "$NEW"
    echo "[browser-profile] profile copied from $OLD; $OLD is left as it was"
  fi
done

# A lock left by a container that is gone names another host: the browser would refuse the
# profile as one in use on another computer.
if [ -d "$NEW" ]; then
  rm -f "$NEW"/Singleton*
fi

START="$HOME_DIR/.config/labwc/autostart"
if [ -f "$START" ] && [ -f "$AUTOSTART" ] && ! cmp -s "$AUTOSTART" "$START"; then
  cp "$AUTOSTART" "$START"
  echo "[browser-profile] start command set to this image's"
  # As the image leaves it with RESTART_APP: its watchdog runs it, the user can't change it.
  if [ "$(id -u)" = 0 ] && grep -q '^abc:' /etc/group; then
    chown root:abc "$START"
  fi
  chmod 550 "$START"
fi
