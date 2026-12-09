"""Google Chrome in place of Chromium in the remote browser: the image, its policies, and
the user's profile carried over from Chromium's (compose/browser/browser-profile.sh)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compose" / "browser" / "browser-profile.sh"
COMPOSE = yaml.safe_load((ROOT / "compose" / "browser.yml").read_text())
CHROME_START = "#!/bin/bash\nwrapped-chrome ${CHROME_CLI}\n"
CHROMIUM_START = "#!/bin/bash\nwrapped-chromium ${CHROME_CLI}\n"


def run(home: Path, defaults: Path) -> str:
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("no POSIX shell")
    start = defaults / "autostart_wayland"
    start.parent.mkdir(parents=True, exist_ok=True)
    start.write_text(CHROME_START)
    done = subprocess.run(
        [sh, str(SCRIPT)],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "BROWSER_HOME": str(home), "BROWSER_AUTOSTART": str(start)},
    )
    return done.stdout


def chromium_profile(home: Path) -> Path:
    old = home / ".config" / "chromium"
    (old / "Default").mkdir(parents=True)
    (old / "Default" / "Cookies").write_bytes(b"v10 sessions")
    (old / "Default" / "Login Data").write_bytes(b"v10 passwords")
    (old / "Local State").write_text("{}")
    (old / "SingletonLock").symlink_to("old-container-42")
    start = home / ".config" / "labwc" / "autostart"
    start.parent.mkdir(parents=True)
    start.write_text(CHROMIUM_START)
    return old


def test_chrome_gets_a_copy_of_chromiums_profile_which_stays_as_it_was(tmp_path):
    old = chromium_profile(tmp_path)

    out = run(tmp_path, tmp_path / "defaults")

    new = tmp_path / "chrome-profile"
    assert (new / "Default" / "Cookies").read_bytes() == b"v10 sessions"
    assert (new / "Default" / "Login Data").read_bytes() == b"v10 passwords"
    assert (new / "Local State").read_text() == "{}"
    assert not list(new.glob("Singleton*"))  # the old container's lock
    assert (old / "Default" / "Cookies").read_bytes() == b"v10 sessions"
    assert os.path.islink(old / "SingletonLock")
    assert not (tmp_path / "chrome-profile.copying").exists()
    assert not (tmp_path / ".config" / "google-chrome").exists()
    assert "profile copied" in out


def test_the_profile_chrome_used_in_its_default_folder_is_the_one_taken(tmp_path):
    chromium_profile(tmp_path)
    used = tmp_path / ".config" / "google-chrome"
    (used / "Default").mkdir(parents=True)
    (used / "Default" / "Cookies").write_bytes(b"v10 sessions upgraded by chrome")

    run(tmp_path, tmp_path / "defaults")

    new = tmp_path / "chrome-profile"
    assert (new / "Default" / "Cookies").read_bytes() == b"v10 sessions upgraded by chrome"
    assert (used / "Default" / "Cookies").read_bytes() == b"v10 sessions upgraded by chrome"


def test_chrome_is_pointed_at_a_profile_outside_its_default_folder():
    # Chrome 136+ refuses --remote-debugging-port on ~/.config/google-chrome, and the
    # image's launcher passes a bare --user-data-dir before these flags: this one wins.
    flags = COMPOSE["services"]["browser"]["environment"]["CHROME_CLI"].split()

    assert "--user-data-dir=/config/chrome-profile" in flags


def test_chromes_own_profile_is_never_overwritten(tmp_path):
    chromium_profile(tmp_path)
    run(tmp_path, tmp_path / "defaults")
    new = tmp_path / "chrome-profile"
    (new / "Default" / "Cookies").write_bytes(b"newer sessions")
    (new / "SingletonLock").symlink_to("chrome-container-7")

    out = run(tmp_path, tmp_path / "defaults")

    assert (new / "Default" / "Cookies").read_bytes() == b"newer sessions"
    assert not list(new.glob("Singleton*"))
    assert "profile copied" not in out


def test_the_start_command_left_by_chromium_becomes_chromes(tmp_path):
    chromium_profile(tmp_path)
    start = tmp_path / ".config" / "labwc" / "autostart"

    run(tmp_path, tmp_path / "defaults")

    assert start.read_text() == CHROME_START
    assert start.stat().st_mode & 0o777 == 0o550
    assert "start command" not in run(tmp_path, tmp_path / "defaults")


@pytest.mark.parametrize("link", [".config", ".config/labwc", ".config/labwc/autostart"])
def test_a_symbolic_link_in_the_users_folders_is_never_followed(tmp_path, link):
    # The browser's user owns these folders: a link there would have root write elsewhere.
    home, elsewhere = tmp_path / "home", tmp_path / "elsewhere"
    chromium_profile(elsewhere)
    target = elsewhere / link
    (home / link).parent.mkdir(parents=True, exist_ok=True)
    (home / link).symlink_to(target)

    out = run(home, tmp_path / "defaults")

    assert (elsewhere / ".config" / "labwc" / "autostart").read_text() == CHROMIUM_START
    assert "is a symbolic link: left alone" in out
    assert "start command" not in out


@pytest.mark.parametrize("link", [".config/chromium", "chrome-profile", "chrome-profile.copying"])
def test_a_profile_path_that_is_a_symbolic_link_is_left_alone(tmp_path, link):
    old = chromium_profile(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "Default").mkdir(parents=True)
    (elsewhere / "SingletonLock").write_text("not the browser's")
    if link == ".config/chromium":
        old.rename(tmp_path / "moved")
        old.symlink_to(elsewhere)
    else:
        (tmp_path / link).symlink_to(elsewhere)

    out = run(tmp_path, tmp_path / "defaults")

    assert "is a symbolic link: left alone" in out and "profile copied" not in out
    assert (elsewhere / "SingletonLock").read_text() == "not the browser's"
    assert sorted(p.name for p in elsewhere.iterdir()) == ["Default", "SingletonLock"]


def test_a_new_volume_is_left_to_the_image(tmp_path):
    run(tmp_path, tmp_path / "defaults")

    assert not (tmp_path / ".config").exists()


def test_the_browser_is_google_chrome_stable_unless_the_settings_name_another_image():
    browser = COMPOSE["services"]["browser"]

    assert browser["image"].startswith("${BROWSER_IMAGE:-lscr.io/linuxserver/chrome:")
    # Before the downloads, and before Chrome starts.
    volumes = browser["volumes"]
    assert "./compose/browser/browser-profile.sh:/custom-cont-init.d/05-profile:ro" in volumes
    assert "./compose/browser/init-downloads.sh:/custom-cont-init.d/10-downloads:ro" in volumes
    assert "browser_profile:/config" in volumes
    # Where Google Chrome reads its managed policies, and Chromium (BROWSER_IMAGE) its own.
    policies = "./compose/browser/chrome-policies.json:{}/policies/managed/agent.json:ro"
    assert policies.format("/etc/opt/chrome") in volumes
    assert policies.format("/etc/chromium") in volumes
    assert os.access(SCRIPT, os.X_OK)


def test_chrome_keeps_no_password_card_or_address_of_its_own():
    """Passwords go through the phone's AutoFill or an opt-in vault, never Chrome's own store
    on the server, and Chrome sends no password to a leak check either."""
    policies = json.loads((ROOT / "compose/browser/chrome-policies.json").read_text())

    for name in (
        "PasswordManagerEnabled",
        "PasswordLeakDetectionEnabled",
        "AutofillCreditCardEnabled",
        "AutofillAddressEnabled",
    ):
        assert policies[name] is False, name


def test_logins_outlive_a_restart_of_chrome_or_of_the_container():
    """The profile is a volume, and Chrome restores its last session: the cookies a site sets
    without an end date (no "remember me") are kept too, and nothing is cleared on exit."""
    policies = json.loads((ROOT / "compose/browser/chrome-policies.json").read_text())

    assert policies["RestoreOnStartup"] == 1
    assert policies.get("ClearBrowsingDataOnExitList", []) == []
    assert "browser_profile" in COMPOSE["volumes"]
    assert (
        "--user-data-dir=/config/chrome-profile"
        in (COMPOSE["services"]["browser"]["environment"]["CHROME_CLI"])
    )
    hostinger = yaml.safe_load((ROOT / "deploy/hostinger.yml").read_text())
    assert "browser_profile:/config" in hostinger["services"]["browser"]["volumes"]
    assert "browser_profile" in hostinger["volumes"]


def test_the_browser_is_healthy_when_chrome_answers_its_control_port():
    health = COMPOSE["services"]["browser"]["healthcheck"]

    assert health["test"][0] == "CMD-SHELL"
    assert health["test"][1].startswith("curl -sf http://127.0.0.1:9222/json/version")
    assert "pgrep -a chrom" in health["test"][1]  # what runs, when it doesn't answer
    assert health["start_period"] == "120s"


def test_chrome_starts_again_when_its_window_is_closed_or_it_dies():
    assert COMPOSE["services"]["browser"]["environment"]["RESTART_APP"] == "true"


def test_chrome_has_the_users_language_and_time_zone_and_no_automation_flag():
    browser = COMPOSE["services"]["browser"]
    flags = browser["environment"]["CHROME_CLI"].split()

    assert browser["environment"]["TZ"] == "${TIMEZONE:-Etc/UTC}"
    assert "--lang=${LANGUAGE:-en}" in flags
    assert "--disable-blink-features=AutomationControlled" in flags
    assert "--remote-debugging-port=9222" in flags
    assert not any(
        f.startswith(("--headless", "--enable-automation", "--user-agent")) for f in flags
    )
