#!/bin/sh
# The App Store screenshots of Lineup, on sample data (the mock of ARCHITECTURE §9.2), with no
# hub and no tap: an iPhone 6.9" simulator, the iPhone Duo simulator and an iPad 13" simulator
# for iOS, the Mac snapshot tests for macOS.
#
#   sh apple/AppStore/screenshots.sh [output folder]     # default apple/build/appstore-screenshots
#
# Needs Xcode (DEVELOPER_DIR, default /Applications/Xcode.app/Contents/Developer), xcodegen,
# python3, and an iOS runtime with the "iPhone 18 Pro Max" device type (LINEUP_SHOT_DEVICE to
# change it), one with the "iPhone Duo" device type, and one with the "iPad Pro 13-inch (M5)"
# device type (LINEUP_SHOT_IPAD to change it). Each simulator is created for its set
# and deleted as soon as the set is taken, so only one runs at a time. Runs headless: the Mac pictures come from the app's own windows
# (ARCHITECTURE §9.4), no screen recording.
# The bundle id is read from the app just built, so a build with its own identity
# (Config/Signing.xcconfig) works the same.
# What App Store Connect takes: iPhone 6.9" 1320 x 2868 (or 1290 x 2796) portrait, iPhone Duo
# inner display 2853 x 2007 landscape (or 2007 x 2853), iPad 13" 2752 x 2064 landscape (or
# 2064 x 2752), Mac 2560 x 1600; the script prints each picture's size.
# LINEUP_SHOT_LANGUAGE=en (or fr, es, zh-Hans…) takes them in that language, when the app
# speaks it; unset, the app's own default. The sample data follows the app's language
# (-HubMockLanguage app, Tests/Fixtures/demo-words).
# LINEUP_SHOT_SETS="iphone duo ipad mac" (the default) picks the sets to take, and
# LINEUP_SHOT_ONLY="01-today 07-recipe" retakes only those pictures of the iPhone and iPad sets.
set -eu

export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
apple="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:-$apple/build/appstore-screenshots}"
device_type="${LINEUP_SHOT_DEVICE:-iPhone 18 Pro Max}"
ipad_type="${LINEUP_SHOT_IPAD:-iPad Pro 13-inch (M5)}"
dd="$apple/build/DerivedData"
language="${LINEUP_SHOT_LANGUAGE:-}"
sets=" ${LINEUP_SHOT_SETS:-iphone duo ipad mac} "
launch_language=""
test_language=""
if [ -n "$language" ]; then
  launch_language="-AppleLanguages ($language)"
  test_language="-testLanguage $language"
fi
only=" ${LINEUP_SHOT_ONLY:-} "
wants() { case "$sets" in *" $1 "*) return 0 ;; *) return 1 ;; esac; }
picked() { case "$only" in "  ") return 0 ;; *" $1 "*) return 0 ;; *) return 1 ;; esac; }
size() { sips -g pixelWidth -g pixelHeight "$1" | awk '/pixel/ {printf "%s ", $2}'; }
cd "$apple"

xcodegen generate --quiet

sims=""
cleanup() {
  for sim in $sims; do
    xcrun simctl shutdown "$sim" >/dev/null 2>&1 || true
    xcrun simctl delete "$sim" >/dev/null 2>&1 || true
  done
}
trap cleanup EXIT INT TERM

# Boots a simulator of that device type in $sim, light, 9:41, full battery, on the first iOS
# runtime that has the device type: the iPhone Duo comes with a runtime of its own.
simulator() {
  for runtime in $(xcrun simctl list runtimes | awk '/^iOS/ && !/unavailable/ {print $NF}'); do
    if sim=$(xcrun simctl create "lineup-appstore-$$" "$1" "$runtime" 2>/dev/null); then
      sims="$sims $sim"
      xcrun simctl boot "$sim"
      xcrun simctl bootstatus "$sim" -b >/dev/null 2>&1 || true
      xcrun simctl status_bar "$sim" override --time 9:41 --dataNetwork wifi --wifiBars 3 \
        --cellularMode active --cellularBars 4 --batteryState charged --batteryLevel 100 || true
      xcrun simctl ui "$sim" appearance light
      xcrun simctl install "$sim" "$app"
      return
    fi
  done
  echo "no iOS simulator runtime for the device type \"$1\"" >&2
  exit 1
}

# sim, then the launch arguments that open the screen (ARCHITECTURE §9.2).
launch() {
  sim=$1
  shift
  xcrun simctl terminate "$sim" "$bundle" >/dev/null 2>&1 || true
  # shellcheck disable=SC2086 # two words, or none
  launched=$(xcrun simctl launch "$sim" "$bundle" -HubMock 1 -HubMockClock fixed -HubMockLanguage app $launch_language "$@" |
    awk '{print $NF}')
  sleep 6
}

# The app's process id now, empty when it is not running.
running() {
  xcrun simctl spawn "$1" launchctl list 2>/dev/null | awk -v app="$bundle" 'index($3, app) {print $1; exit}'
}

# Réglages › Fonctionnalités opens with the groups that show switches and Configure unfolded.
features_open="talk,home_car"

if wants iphone || wants duo || wants ipad; then
  xcodebuild -project Lineup.xcodeproj -scheme Lineup-iOS -destination 'generic/platform=iOS Simulator' \
    -derivedDataPath "$dd" CODE_SIGNING_ALLOWED=NO build -quiet
  app="$dd/Build/Products/Debug-iphonesimulator/Lineup.app"
  bundle=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Info.plist")
fi

# --- iPhone 6.9" ---------------------------------------------------------------------------
if wants iphone; then
  mkdir -p "$out/iphone-6.9"
  simulator "$device_type"
  iphone=$sim
  shoot() {
    name=$1
    shift
    picked "$name" || return 0
    launch "$iphone" "$@"
    xcrun simctl io "$iphone" screenshot --type=png "$out/iphone-6.9/$name.png" >/dev/null 2>&1
    echo "iphone-6.9/$name.png $(size "$out/iphone-6.9/$name.png")"
  }
  shoot 01-today -HubTab today
  shoot 02-pull-request -HubRoute hub://pr/widgets-433-f14854f9
  shoot 03-pro -HubTab pro
  shoot 04-features -HubSheet settings -SettingsOpen features -settings.features.open "$features_open" \
    -SettingsScrollTo push
  shoot 05-connector -HubSheet settings -SettingsOpen features -settings.features.open money \
    -SettingsConfigure connectors
  shoot 06-accounts -HubSheet settings -SettingsOpen accounts
  shoot 07-password-fill -HubSheet settings -SettingsOpen features -SettingsFill 1
  shoot 08-meals -HubFeature meals
  shoot 09-knowledge -HubFeature knowledge
  shoot 10-places -HubTab places
  cleanup
  sims=""
fi

# --- iPhone Duo, unfolded --------------------------------------------------------------------
# No command unfolds the simulator (ARCHITECTURE §9.3): the app is moved to a resizable
# session at the inner display's size in landscape, 890 x 626 pt, where the panes split side by
# side, and the picture (2670 x 1878 px, at 3x) is scaled to the 2853 x 2007 px App Store
# Connect takes, the inner display's own pixels for the same points. It has no status bar.
if wants duo; then
  mkdir -p "$out/iphone-duo"
  simulator "iPhone Duo"
  duo=$sim
  raw="$apple/build/appstore-duo-raw.png"
  # On a loaded Mac the resizable session is sometimes captured before it draws (a black
  # picture of a few KB) or before it exists (another display's size), or the app was killed
  # and the resize started it again without the launch arguments (the welcome screen, another
  # process). Such a picture is taken again.
  shoot_duo() {
    name=$1
    shift
    picked "$name" || return 0
    for attempt in 1 2 3; do
      launch "$duo" "$@"
      xcrun devicectl device appResize start --device "$duo" --preferred-size 890x626 --quiet &
      resize=$!
      sleep $((8 + 4 * (attempt - 1)))
      display=$(xcrun simctl io "$duo" enumerate | awk '/Resizable/ {found=1} found && /Display ID|ID:/ {print $NF; exit}')
      xcrun simctl io "$duo" screenshot --type=png --display="${display:-5}" "$raw" >/dev/null 2>&1 || true
      still=$(running "$duo")
      kill -INT "$resize" 2>/dev/null || true
      wait "$resize" 2>/dev/null || true
      sleep 2
      if [ "$still" = "$launched" ] && [ "$(size "$raw" 2>/dev/null)" = "2670 1878 " ] &&
        [ "$(wc -c <"$raw")" -gt 150000 ]; then break; fi
      echo "iphone-duo/$name.png: blank capture, taking it again" >&2
    done
    sips -z 2007 2853 "$raw" --out "$out/iphone-duo/$name.png" >/dev/null
    echo "iphone-duo/$name.png $(size "$out/iphone-duo/$name.png")(from $(size "$raw"))"
  }
  shoot_duo 01-today -HubTab today -HubRoute hub://handoff/2026-11-25-ops-notes
  shoot_duo 02-pull-request -HubRoute hub://pr/widgets-433-f14854f9
  shoot_duo 03-assistant -HubTab assistant -HubRoute hub://portrait
  shoot_duo 04-features -HubSheet settings -SettingsOpen features -settings.features.open "$features_open" \
    -SettingsScrollTo push
  shoot_duo 05-connector -HubSheet settings -SettingsOpen features -settings.features.open money \
    -SettingsConfigure connectors
  shoot_duo 06-accounts -HubSheet settings -SettingsOpen accounts
  # No fill sheet here: in landscape its keyboard covers it.
  shoot_duo 07-meals -HubFeature meals
  shoot_duo 08-knowledge -HubFeature knowledge
  shoot_duo 09-sport -HubRoute hub://guide/programme-haut-du-corps
  shoot_duo 10-recipe -HubRoute hub://guide/poulet-riz-brocoli
  rm -f "$raw"
  cleanup
  sims=""
fi

# --- iPad 13", landscape ---------------------------------------------------------------------
# The same scenes as the Duo: held on its side the iPad shows its sidebar, then a list and
# its item side by side (AdaptivePanes). No simctl command rotates a simulator, so a UI test turns it to
# landscape once (StoreScreenshotTests); it stays so, and simctl takes 2752 x 2064 pictures.
if wants ipad; then
  mkdir -p "$out/ipad-13"
  simulator "$ipad_type"
  ipad=$sim
  TEST_RUNNER_LINEUP_STORE_SHOTS=1 xcodebuild -project Lineup.xcodeproj -scheme Lineup-iOS-UITests \
    -destination "platform=iOS Simulator,id=$ipad" -derivedDataPath "$dd" CODE_SIGNING_ALLOWED=NO \
    -only-testing:LineupUITests-iOS/StoreScreenshotTests test -quiet >/dev/null
  shoot_ipad() {
    name=$1
    shift
    picked "$name" || return 0
    launch "$ipad" "$@"
    # The two panes settle after the arrangement's own animation.
    sleep 6
    xcrun simctl io "$ipad" screenshot --type=png "$out/ipad-13/$name.png" >/dev/null 2>&1
    echo "ipad-13/$name.png $(size "$out/ipad-13/$name.png")"
  }
  shoot_ipad 01-today -HubTab today -HubRoute hub://handoff/2026-11-25-ops-notes
  shoot_ipad 02-pull-request -HubRoute hub://pr/widgets-433-f14854f9
  shoot_ipad 03-assistant -HubTab assistant -HubRoute hub://portrait
  shoot_ipad 04-features -HubSheet settings -SettingsOpen features -settings.features.open "$features_open" \
    -SettingsScrollTo push
  shoot_ipad 05-connector -HubSheet settings -SettingsOpen features -settings.features.open money \
    -SettingsConfigure connectors
  shoot_ipad 06-accounts -HubSheet settings -SettingsOpen accounts
  shoot_ipad 07-meals -HubFeature meals
  shoot_ipad 08-knowledge -HubFeature knowledge
  shoot_ipad 09-sport -HubRoute hub://guide/programme-haut-du-corps
  shoot_ipad 10-recipe -HubRoute hub://guide/poulet-riz-brocoli
  cleanup
  sims=""
fi

# --- Mac ---------------------------------------------------------------------------------
if wants mac; then
  mkdir -p "$out/mac"
  results="$apple/build/appstore-mac.xcresult"
  attachments="$apple/build/appstore-mac-attachments"
  rm -rf "$results" "$attachments"
  # shellcheck disable=SC2086 # two words, or none
  xcodebuild -project Lineup.xcodeproj -scheme Lineup-macOS-Snapshots -destination 'platform=macOS' \
    -derivedDataPath "$dd" -resultBundlePath "$results" $test_language \
    -only-testing:MacSnapshots/ShellSnapshots/testSidebarPlaces \
    -only-testing:MacSnapshots/ShellSnapshots/testDeepLinkLandsUnderItsList test -quiet
  xcrun xcresulttool export attachments --path "$results" --output-path "$attachments" >/dev/null
  python3 "$apple/AppStore/pick_mac_shots.py" "$attachments" "$out/mac"
  for file in "$out"/mac/*.png; do
    echo "mac/$(basename "$file") $(size "$file")"
  done
fi
echo "Screenshots in $out"
