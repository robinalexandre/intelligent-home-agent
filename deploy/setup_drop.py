#!/usr/bin/env python3
"""What root takes from the setup page (deploy/lineup runs it): the page's container runs
as uid 10001 and writes only into its drop folder, which root reads as hostile.

    setup_drop.py apply --drop DIR --address ADDR --out /opt/lineup/.env --marker FILE
    setup_drop.py pair --env /opt/lineup/.env --status DIR
    setup_drop.py code --drop DIR
    setup_drop.py warden --drop D --status D --config D --address-file F   (hostinger.yml)

apply: drop/apply.env is read only when it is a regular file, not a link, with one name,
owned by the page's uid and small; opened with O_NOFOLLOW so that a link made after the
check is not followed either. It is parsed, every key checked against the short list the
page can write and every value against its form, and .env is written by root from what
passed: the Compose files, the address, the image's parts and the agent's API token are
root's own, never the page's. One key or value out of place refuses the whole file. It is
taken once: root's marker (in status/, which the page only reads) refuses any later one,
until the owner reopens setup on the server (lineup setup --reopen).

pair: root mints the app's pairing code with the agent's token, which never reaches the
page, and leaves only the code's link in status/pair.json for the page to show.

warden: the same in a container, for a Compose-only deploy with no root helper
(deploy/hostinger.yml; class Warden); with --gates, --switches and --files it also turns
the optional services on and off, for as long as it runs (class Gates), and with --updates
checks the agent's ask for a release and hands it to the updater (class UpdateRelay,
deploy/updater.py).

Standard library only: it runs on the host, before anything is installed.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import secrets
import shutil
import stat
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

PAGE_UID = 10001
MAX_SIZE = 64 * 1024
# Plain text: no double quote, backslash, "$" (Compose expands it in .env), backtick or
# "#"; an apostrophe ("L'Isle") but not first, where it would open a quoted value.
_TEXT = re.compile(r"[^\x00-\x1f\x7f\"'`\\$#][^\x00-\x1f\x7f\"`\\$#]{0,199}")
_SECRET = re.compile(r"[A-Za-z0-9._~+/=:-]{1,500}")
_URL = re.compile(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?(/[A-Za-z0-9._~/%-]*)?")
_NUMBER = re.compile(r"-?\d{1,3}(\.\d{1,6})?")
PROVIDERS = {
    "anthropic",
    "openai",
    "mistral",
    "gemini",
    "groq",
    "openrouter",
    "ollama",
    "openai-compatible",
}
# Every key the page writes (scripts/setup_web.py, build_env), with the form of its value.
FORMS: dict[str, re.Pattern[str] | set[str]] = {
    "LLM_PROVIDER": PROVIDERS,
    "LLM_API_KEY": _SECRET,
    "LLM_MODEL": re.compile(r"[A-Za-z0-9._:/@+-]{1,120}"),
    "LLM_BASE_URL": _URL,
    "ENGINE": {"subscription", "chatgpt-subscription"},
    "CLAUDE_CODE_OAUTH_TOKEN": _SECRET,
    "SUBSCRIPTION_MODEL": re.compile(r"[A-Za-z0-9._:/@+-]{1,120}"),
    "SUBSCRIPTION_DISPLAYS": re.compile(r"(chat|notification|voice)(,(chat|notification|voice))*"),
    "ASSISTANT_NAME": _TEXT,
    "USER_NAME": _TEXT,
    "LANGUAGE": {"en", "fr", "es", "zh"},
    "TIMEZONE": re.compile(r"[A-Za-z0-9_+/-]{1,60}"),
    "HOME_CITY": _TEXT,
    "HOME_COUNTRY": re.compile(r"[A-Z]{2}"),
    "HOME_LATITUDE": _NUMBER,
    "HOME_LONGITUDE": _NUMBER,
    "TELEGRAM_BOT_TOKEN": re.compile(r"\d{1,20}:[A-Za-z0-9_-]{1,100}"),
    "TELEGRAM_CHAT_IDS": re.compile(r"-?\d{1,20}"),
    "HUB_ENABLED": {"true"},
    # The published app's relay at its default address, or no pushes: the page never sets
    # the relay's address.
    "HUB_PUSH": {"off", "relay"},
    # The groups (lineup_agent.feature_groups): what needs no secret, as it is turned on
    # (or off, for what is on by default); what needs one is only named in WANTED_FEATURES.
    "MEMORY_STORE": {"off"},
    "DREAMS_ENABLED": {"true"},
    "FORESIGHT_ENABLED": {"true"},
    "STANDING_APPROVALS": {"true"},
    "MEMORY_NOTES": {"true"},
    "WHISPER_MODEL": {"small"},
    "SENTINEL": {"true"},
    "DEPARTURE_ON_LEAVING_HOME": {"true"},
    "GUIDES_ENABLED": {"true"},
    "MEALS_ENABLED": {"true"},
    "GOALS_ENABLED": {"true"},
    "APPLE_HEALTH_ENABLED": {"true"},
    "PROJECTS_ENABLED": {"true"},
    "WATCHES_ENABLED": {"true"},
    "LOCATION_ENABLED": {"true"},
    "LOCATION_PLACE_NAMES": {"true"},
    "DEPARTURE_CHECK": {"false"},
    "HUB_DEV": {"true"},
    "HUB_SESSIONS": {"true"},
    "HUB_SIGNING": {"true"},
    "WEB_PAGES_ENABLED": {"false"},
    "INVESTIGATIONS_ENABLED": {"true"},
    "STARTUP_REVIEWS_ENABLED": {"true"},
    # What the user chose that still needs a connection (lineup_agent.feature_groups); on
    # the Compose-only path the warden also turns on the services they need (OPTIONAL).
    "WANTED_FEATURES": re.compile(r"[a-z_]{1,30}(,[a-z_]{1,30}){0,59}"),
    # The user's own WhatsApp number, as WAHA names it.
    "WHATSAPP_CHAT_ID": re.compile(r"\d{6,15}@c\.us"),
    # The knowledge base synced with a notes repository instead of kept on the server.
    "KB_REPO": re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}"),
    "KB_GITHUB_TOKEN": _SECRET,
}
# Written by the page, checked, then set by root itself.
ROOTS_OWN = {
    "COMPOSE_PATH_SEPARATOR": {":"},
    "COMPOSE_FILE": {
        f"docker-compose.yml:compose/deploy.yml{ollama}{kb}"
        for ollama in ("", ":compose/ollama.yml")
        for kb in ("", ":compose/kb.yml")
    },
    "EXTRAS": {"documents,subscription", "documents,voice", "documents,subscription,voice"},
    "AGENT_DOMAIN": None,  # must be the address root gave
    "PUBLIC_URL": None,
}
AGENT = "http://127.0.0.1:8000"
# The agent's pairing link (lineup_agent.hub.pair_url); "scheme=http" for a server the owner
# chose to reach in plain HTTP on the home network.
PAIR_LINK = r"hub://pair\?host=[A-Za-z0-9.:%\[\]-]+&code=[A-Z0-9-]+(&scheme=http)?"
# After the answers are taken, as the page's own (scripts/setup_web.py, PAIRING_TTL);
# deploy/lineup closes the page at its end (lineup setup-close).
PAIRING_WINDOW = 30 * 60
MAX_CODES = 10
# deploy/hostinger.yml: the page runs as its own uid there, apart from the agent's 10001.
HOSTINGER_PAGE_UID = 10003
# How the server's HTTPS comes (LINEUP_HTTPS in /etc/lineup/lineup.conf, docs/install.md):
# a public certificate for its address (Caddy), a tailnet name and its certificate
# (Tailscale), or none, on the home network only (plain HTTP, the owner's explicit choice).
HTTPS_MODES = {
    "public": [],
    "tailscale": ["compose/deploy-tailscale.yml"],
    "lan-http": ["compose/deploy-http.yml"],
}
# The home network's addresses: plain HTTP is served on these and nowhere else.
HOME_NETWORKS = [
    ipaddress.ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
]


class Refused(ValueError):
    """The page's file is not taken: why, never with a value."""


def on_home_network(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in net for net in HOME_NETWORKS)


def read_dropped(path: Path, uid: int = PAGE_UID) -> str:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError as error:
        raise Refused(f"{path.name}: not there") from error
    except OSError as error:
        raise Refused(f"{path.name}: not a plain file ({error.strerror})") from error
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise Refused(f"{path.name}: not a regular file")
        if info.st_uid != uid:
            raise Refused(f"{path.name}: owned by uid {info.st_uid}, not the page's {uid}")
        if info.st_nlink != 1:
            raise Refused(f"{path.name}: has other names (a hard link)")
        if info.st_size > MAX_SIZE:
            raise Refused(f"{path.name}: too large")
        data = os.read(fd, MAX_SIZE + 1)
    finally:
        os.close(fd)
    try:
        return data.decode()
    except UnicodeDecodeError as error:
        raise Refused(f"{path.name}: not text") from error


def checked(text: str, address: str) -> dict[str, str]:
    """The settings of apply.env, every one checked; Refused at the first one out of place."""
    env: dict[str, str] = {}
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    # Compose and python-dotenv do not split lines alike: a character one of them reads as
    # a line break (\r, \x0b, \x0c, \x1c-\x1e, \x85,  ,  ) could carry a second
    # KEY= past this check. Only "\n" ends a line here, and only when every reader agrees.
    if text.splitlines() != lines:
        raise Refused("a line break other than \\n")
    for number, line in enumerate(lines, 1):
        if not line.isprintable():
            raise Refused(f"line {number}: a character that is not printable")
        if not line.strip() or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise Refused(f"line {number}: not KEY=value")
        if key in env:
            raise Refused(f"{key}: set twice")
        if key == "AGENT_API_TOKEN":
            raise Refused("AGENT_API_TOKEN: made by root, never taken from the page")
        if key in ROOTS_OWN:
            allowed = ROOTS_OWN[key]
            if key == "AGENT_DOMAIN":
                allowed = {address}
            elif key == "PUBLIC_URL":
                allowed = {f"https://{address}"}
            if value not in allowed:
                raise Refused(f"{key}: not a value the page may write")
            env[key] = value
            continue
        form = FORMS.get(key)
        if form is None:
            raise Refused(f"{key}: not a setting the page may write")
        ok = value in form if isinstance(form, set) else bool(form.fullmatch(value))
        if not ok:
            raise Refused(f"{key}: not in the form it must have")
        env[key] = value
    if "LLM_PROVIDER" not in env:
        raise Refused("LLM_PROVIDER: missing")
    # On a ChatGPT plan without an API key, Codex picks the plan's own model.
    plan_alone = env.get("ENGINE") == "chatgpt-subscription" and "LLM_API_KEY" not in env
    if "LLM_MODEL" not in env and not plan_alone:
        raise Refused("LLM_MODEL: missing")
    return env


def check_https(https: str, address: str) -> None:
    """Plain HTTP only on the home network: never for a public address."""
    if https not in HTTPS_MODES:
        raise Refused(f"--https: one of {', '.join(HTTPS_MODES)}")
    if https == "lan-http" and not on_home_network(address):
        raise Refused("plain HTTP is for an address of the home network only")


def render(
    env: dict[str, str], address: str, acme_ca: str | None = None, https: str = "public"
) -> str:
    """.env as root writes it: the page's checked settings, then root's own, the agent's
    API token included, made here."""
    check_https(https, address)
    # The agent's published image, pulled, never built here (deploy/lineup builds it from
    # the checkout only when asked: LINEUP_BUILD).
    files = [
        "docker-compose.yml",
        "compose/prebuilt.yml",
        "compose/deploy.yml",
        *HTTPS_MODES[https],
    ]
    if env.get("LLM_PROVIDER") == "ollama" and "LLM_BASE_URL" not in env:
        files.append("compose/ollama.yml")
    # The knowledge base, when the page chose it (its Compose file, checked above).
    if "compose/kb.yml" in env.get("COMPOSE_FILE", "").split(":"):
        files.append("compose/kb.yml")
    scheme = "http" if https == "lan-http" else "https"
    own = {
        "AGENT_API_TOKEN": secrets.token_urlsafe(32),
        "COMPOSE_PATH_SEPARATOR": ":",
        "COMPOSE_FILE": ":".join(files),
        "AGENT_DOMAIN": address,
        "PUBLIC_URL": f"{scheme}://{address}",
    }
    # The image's optional parts, from the checked settings that need them.
    extras = ["documents"]
    if env.get("ENGINE") == "subscription":
        extras.append("subscription")
    if env.get("WHISPER_MODEL"):
        extras.append("voice")
    if len(extras) > 1:
        own["EXTRAS"] = ",".join(extras)
    if "voice" in extras:
        # The published image without the speech model's libraries has no voice.
        own["AGENT_VARIANT"] = "full"
    if acme_ca:
        # Kept from /etc/lineup/lineup.conf, so that Caddy keeps the same CA after setup.
        own["ACME_CA"] = acme_ca
    lines = [
        "# Written by deploy/setup_drop.py from the setup page's answers (docs/install.md).",
        "",
    ]
    lines += [f"{k}={v}" for k, v in env.items() if k not in ROOTS_OWN]
    lines += ["", "# The server's own (deploy/install.sh)"]
    lines += [f"{k}={v}" for k, v in own.items()]
    return "\n".join(lines) + "\n"


def write_root_file(path: Path, text: str, mode: int = 0o600, group: int | None = None) -> None:
    """The mode (and group) from the first byte, through a new file renamed over the old
    one: never through a link someone left at either name."""
    tmp = path.with_name(f".{path.name}.new")
    try:
        tmp.unlink()
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    if group is not None:
        os.fchown(fd, -1, group)
    os.fchmod(fd, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def configured(env_file: Path) -> bool:
    try:
        return bool(re.search(r"^AGENT_API_TOKEN=.", env_file.read_text(), flags=re.M))
    except OSError:
        return False


def apply(
    drop: Path,
    address: str,
    out: Path,
    marker: Path,
    uid: int,
    acme_ca: str | None,
    *,
    out_group: int | None = None,
    compose_only: bool = False,
    https: str = "public",
) -> dict[str, str]:
    """Takes the page's answers once: refused when they were taken already (the marker)
    or the server is set up (.env with a token). ``out_group``: .env readable by that group
    too (the agent's, when no root starts it); ``compose_only``: nothing that needs another
    container than the published image (deploy/hostinger.yml), which has Claude Code in it
    for the subscription but runs no Ollama next to it. Returns the checked settings."""
    try:
        if os.path.lexists(marker):
            raise Refused("answers already applied once: sudo lineup setup --reopen first")
        if configured(out):
            raise Refused(f"{out} is set up already: sudo lineup setup --reopen first")
        if acme_ca and not _URL.fullmatch(acme_ca):
            raise Refused("--acme-ca: not an https URL")
        env = checked(read_dropped(drop / "apply.env", uid), address)
        if compose_only and env.get("LLM_PROVIDER") == "ollama" and "LLM_BASE_URL" not in env:
            raise Refused("this model needs a server installed by deploy/install.sh")
        if compose_only and env.get("WHISPER_MODEL"):
            raise Refused("voice messages need a server installed by deploy/install.sh")
        mode = 0o600 if out_group is None else 0o640
        write_root_file(out, render(env, address, acme_ca, https), mode, group=out_group)
        write_root_file(marker, time.strftime("%Y-%m-%dT%H:%M:%SZ\n", time.gmtime()), 0o644)
        return env
    finally:
        # Taken or refused, never read again.
        try:
            (drop / "apply.env").unlink()
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            pass


def read_env_token(env_file: Path) -> str:
    found = re.search(r"^AGENT_API_TOKEN=(.+)$", env_file.read_text(), flags=re.M)
    if not found:
        raise Refused("no AGENT_API_TOKEN in .env")
    return found.group(1).strip()


def pair(
    env_file: Path,
    status: Path,
    agent: str = AGENT,
    opener=urllib.request.urlopen,
    group: int = PAGE_UID,
    marker: Path | None = None,
    clock=time.time,
) -> None:
    """A fresh pairing code from the agent, with its token from .env; status/pair.json
    gets the link only. Only within PAIRING_WINDOW of the answers being taken (root's
    marker) and MAX_CODES times in all, whatever the page asks."""
    if marker is not None:
        try:
            taken_at = os.lstat(marker).st_mtime
        except FileNotFoundError as error:
            raise Refused("no answers taken: no pairing code") from error
        if clock() - taken_at > PAIRING_WINDOW:
            raise Refused("the pairing window is over: sudo lineup setup --reopen")
        count_file = status / "pair-count"
        try:
            count = int(count_file.read_text().strip() or 0)
        except (FileNotFoundError, ValueError):
            count = 0
        if count >= MAX_CODES:
            raise Refused(f"{MAX_CODES} pairing codes made already: ask the assistant for more")
        write_root_file(count_file, f"{count + 1}\n")
    token = read_env_token(env_file)
    request = urllib.request.Request(  # noqa: S310 (a fixed http URL on this machine)
        f"{agent}/hub/v1/pairing-codes",
        data=json.dumps({"kind": "app"}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener(request, timeout=10) as response:
            minted = json.load(response)
    except (OSError, ValueError) as error:
        raise Refused(f"the agent minted no pairing code ({type(error).__name__})") from error
    link = str(minted.get("pair_url", ""))
    if not re.fullmatch(PAIR_LINK, link):
        raise Refused("the agent's answer is not a pairing link")
    shown = {"link": link, "expires_at": str(minted.get("expires_at", ""))[:40]}
    # Readable by root and the page's group only (status/ is root:10001 0750); deleted
    # when setup is done.
    write_root_file(status / "pair.json", json.dumps(shown), 0o640, group=group)


# --- Optional services, Compose-only (deploy/hostinger.yml) ---------------------------------
#
# Docker Manager creates every service of the Compose file, the optional ones included; each
# of those waits at its gate, an entrypoint that idles until "on" is in the service's own
# gate volume (read-only there), then runs the image's own command. "on" gone, the gate
# stops that command; Docker starts the container again and it idles. The warden alone
# writes the gates: no container gets the Docker socket, so the most a switch can do is run
# or stop a container the Compose file declares, as it declares it.


@dataclass(frozen=True)
class OptionalService:
    """One switch: ``name`` is its gate volume (``/gates/<name>``) and the agent's request
    file; ``items`` the setup's choices (``WANTED_FEATURES``) that turn it on; ``agent`` the
    agent's settings while it is on and ``own`` the service's environment, where
    ``{SECRET}`` is one of ``secrets`` (made by the warden once, kept in the gate) and
    ``{address}`` the server's; ``files`` a folder of the image's files it runs with."""

    name: str
    items: tuple[str, ...]
    agent: dict[str, str]
    own: dict[str, str] = field(default_factory=dict)
    secrets: tuple[str, ...] = ()
    files: str | None = None


OPTIONAL = (
    OptionalService(
        "whatsapp",
        items=("whatsapp",),
        agent={"WAHA_URL": "http://waha:3000", "WAHA_API_KEY": "{WAHA_API_KEY}"},
        own={
            "WAHA_API_KEY": "{WAHA_API_KEY}",
            "WAHA_DASHBOARD_PASSWORD": "{WAHA_DASHBOARD_PASSWORD}",
            "WHATSAPP_SWAGGER_PASSWORD": "{WAHA_DASHBOARD_PASSWORD}",
        },
        secrets=("WAHA_API_KEY", "WAHA_DASHBOARD_PASSWORD"),
    ),
    OptionalService(
        "browser",
        items=("browser",),
        agent={
            "BROWSER_CDP_HOST": "browser",
            # Its page, on the server's own address, behind the agent's door (browser_door.py).
            "BROWSER_PUBLIC_URL": "https://{address}:8443",
            "BROWSER_DOOR": "true",
        },
        # As compose/browser.yml has them; the user's own time zone and language, which a
        # bot check compares with the address the pages come from.
        own={
            "TZ": "{TIMEZONE}",
            "CHROME_CLI": "--user-data-dir=/config/chrome-profile --remote-debugging-port=9222"
            " --proxy-server=http://10.89.42.30:3128 --proxy-bypass-list=<-loopback>"
            " --force-webrtc-ip-handling-policy=disable_non_proxied_udp --start-maximized"
            " --lang={LANGUAGE} --disable-blink-features=AutomationControlled about:blank",
        },
        files="browser",
    ),
)
# The agent's settings a service's own may take (checked by FORMS when they were taken).
SHARED = {"TIMEZONE": "Etc/UTC", "LANGUAGE": "en"}
OPTIONAL_BY_NAME = {service.name: service for service in OPTIONAL}
# The agent's settings the warden keeps, under this line at the end of .env.
SERVICES_MARK = "# Optional services, kept by the warden (deploy/setup_drop.py, Gates)"
# Settings the warden learns once a service runs (the linked WhatsApp number).
LEARNT = ("WHATSAPP_CHAT_ID",)
_SERVICE_NAME = re.compile(r"[a-z]{1,30}")
# The agent's ask for a release, beside the services' switches (UpdateRelay).
UPDATE_ASK = "update"
_WHATSAPP_ID = re.compile(r"\d{6,15}@c\.us")


def services_of(env: dict[str, str]) -> dict[str, bool]:
    """The services the setup's answers turn on: those of the items in WANTED_FEATURES."""
    chosen = set(env.get("WANTED_FEATURES", "").split(","))
    return {s.name: True for s in OPTIONAL if chosen & set(s.items)}


def _parse_env(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text.split("\n"):
        key, sep, value = line.partition("=")
        if sep and re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            found[key] = value
    return found


class Gates:
    """The warden's switches for the optional services. It takes what the agent asks (one
    file per service in the agent's switches volume, ``on`` or ``off``, read as hostile as
    the page's drop), turns each gate on or off, keeps the services' secrets in their gates
    (root's, mode 600), the agent's settings for them in .env, and what is on in
    ``services.json`` next to it for the agent to read."""

    def __init__(
        self,
        gates: Path,
        switches: Path,
        config: Path,
        files: Path,
        address: str,
        *,
        agent_uid: int = PAGE_UID,
        agent_gid: int = PAGE_UID,
        opener=urllib.request.urlopen,
        clock=time.time,
        log=None,
        updates: UpdateRelay | None = None,
    ) -> None:
        self.gates, self.switches, self.config, self.files = gates, switches, config, files
        self.updates = updates
        self.address = address
        self.agent_uid, self.agent_gid = agent_uid, agent_gid
        self.opener, self.clock = opener, clock
        self.log = log or (lambda text: print(f"setup-warden: {text}", flush=True))
        self.env = config / ".env"
        self._asked_waha = 0.0

    def prepare(self) -> None:
        """Each gate root's, read by its service; the switches folder the agent's alone."""
        for service in OPTIONAL:
            gate = self.gates / service.name
            gate.mkdir(parents=True, exist_ok=True)
            if gate.is_symlink():
                raise Refused(f"{gate}: a link")
            os.chown(gate, 0, 0)
            os.chmod(gate, 0o700)
        self.switches.mkdir(parents=True, exist_ok=True)
        if self.switches.is_symlink():
            raise Refused(f"{self.switches}: a link")
        os.chown(self.switches, self.agent_uid, self.agent_gid)
        os.chmod(self.switches, 0o700)
        if self.updates is not None:
            self.updates.prepare()

    def on(self) -> dict[str, bool]:
        return {s.name: os.path.lexists(self.gates / s.name / "on") for s in OPTIONAL}

    def available(self, service: OptionalService) -> bool:
        """Whether this image brings what the service runs with (an older one may not)."""
        return service.files is None or (self.files / service.files).is_dir()

    def _secrets(self, service: OptionalService) -> dict[str, str]:
        """The service's secrets, from its gate; made the first time."""
        try:
            kept = _parse_env((self.gates / service.name / "secrets").read_text())
        except FileNotFoundError:
            kept = {}
        made = {name: kept.get(name) or secrets.token_hex(32) for name in service.secrets}
        if made != {k: v for k, v in kept.items() if k in service.secrets}:
            text = "".join(f"{k}={v}\n" for k, v in made.items())
            write_root_file(self.gates / service.name / "secrets", text, 0o600)
        return made

    def _filled(self, values: dict[str, str], made: dict[str, str]) -> dict[str, str]:
        given = _parse_env(self.env.read_text()) if configured(self.env) else {}
        shared = {k: given.get(k) or default for k, default in SHARED.items()}
        out = {}
        for key, value in values.items():
            for name, secret in {**made, **shared}.items():
                value = value.replace("{" + name + "}", secret)
            out[key] = value.replace("{address}", self.address)
        return out

    def set(self, wanted: dict[str, bool], why: str) -> None:
        """Turns each named service on or off; a name not in OPTIONAL was refused before."""
        for name, on in wanted.items():
            service = OPTIONAL_BY_NAME[name]
            gate = self.gates / name
            if on and not self.available(service):
                self.log(f"refused: {name} needs a newer image (its files are not in it)")
                continue
            if on:
                own = self._filled(service.own, self._secrets(service))
                write_root_file(gate / "env", "".join(f"{k}={v}\n" for k, v in own.items()), 0o600)
                write_root_file(gate / "on", "on\n", 0o644)
            else:
                (gate / "on").unlink(missing_ok=True)
            self.log(f"{name} turned {'on' if on else 'off'} ({why})")
        self.write_settings()

    def _block(self) -> list[str]:
        on = self.on()
        lines: list[str] = []
        for service in OPTIONAL:
            if on[service.name]:
                filled = self._filled(service.agent, self._secrets(service))
                lines += [f"{k}={v}" for k, v in filled.items()]
        learnt = self._learnt()
        lines += [f"{k}={v}" for k, v in learnt.items()]
        return lines

    def _learnt(self) -> dict[str, str]:
        try:
            return {
                k: v
                for k, v in _parse_env((self.gates / "whatsapp" / "learnt").read_text()).items()
                if k in LEARNT
            }
        except FileNotFoundError:
            return {}

    def write_settings(self) -> None:
        """The agent's settings for what is on, under SERVICES_MARK at the end of .env; the
        rest of .env is left as it is. Written only when it changes: the agent starts again
        when its settings do. Nothing before setup wrote .env."""
        if configured(self.env):
            text = self.env.read_text()
            head = text.split("\n" + SERVICES_MARK + "\n")[0].rstrip("\n")
            # Above the mark is the page's and root's, kept as it is: a number typed on the
            # page wins over the one learnt.
            given = _parse_env(head)
            block = [ln for ln in self._block() if ln.partition("=")[0] not in given]
            new = head + "\n"
            if block:
                new += "\n" + SERVICES_MARK + "\n" + "\n".join(block) + "\n"
            if new != text:
                write_root_file(self.env, new, 0o640, group=self.agent_gid)
        status = {
            "on": sorted(name for name, on in self.on().items() if on),
            "available": [s.name for s in OPTIONAL if self.available(s)],
        }
        write_root_file(
            self.config / "services.json", json.dumps(status) + "\n", 0o640, group=self.agent_gid
        )

    def take_requests(self) -> None:
        """The agent's asks: ``<service>`` holding ``on`` or ``off``, a plain file of the
        agent's uid. Anything else is removed unread and logged; each is taken once. A
        dotted name is one being written, left a minute."""
        if not self.switches.is_dir():
            return
        wanted: dict[str, bool] = {}
        for entry in sorted(self.switches.iterdir()):
            name = entry.name
            try:
                if name.startswith(".") and self.clock() - os.lstat(entry).st_mtime < 60:
                    continue  # being written: the agent renames it when it is whole
            except FileNotFoundError:
                continue
            try:
                if name == UPDATE_ASK and self.updates is not None:
                    self.updates.ask(read_dropped(entry, self.agent_uid).strip())
                    continue
                if name not in OPTIONAL_BY_NAME or not _SERVICE_NAME.fullmatch(name):
                    raise Refused(f"{name[:40]!r}: not a service")
                answer = read_dropped(entry, self.agent_uid).strip()
                if answer not in ("on", "off"):
                    raise Refused(f"{name}: neither on nor off")
                wanted[name] = answer == "on"
            except Refused as error:
                self.log(f"refused the agent's ask: {error}")
            finally:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
        if wanted:
            self.set(wanted, "asked from the app")

    def learn_whatsapp_number(self) -> None:
        """Once WhatsApp is linked, its number is the chat the agent talks in (your own
        number's "Message yourself"): asked of WAHA every 30 seconds until it is known,
        unless the page gave one."""
        if not self.on()["whatsapp"] or self._learnt() or not configured(self.env):
            return
        if "WHATSAPP_CHAT_ID" in _parse_env(self.env.read_text()):
            return
        if self.clock() - self._asked_waha < 30:
            return
        self._asked_waha = self.clock()
        key = self._secrets(OPTIONAL_BY_NAME["whatsapp"])["WAHA_API_KEY"]
        request = urllib.request.Request(  # noqa: S310 (a fixed http URL of the stack)
            "http://waha:3000/api/sessions/default/me", headers={"X-Api-Key": key}
        )
        try:
            with self.opener(request, timeout=5) as response:
                me = json.loads(response.read(4096) or b"null")
        except (OSError, ValueError):
            return
        number = me.get("id") if isinstance(me, dict) else None
        if isinstance(number, str) and _WHATSAPP_ID.fullmatch(number):
            write_root_file(self.gates / "whatsapp" / "learnt", f"WHATSAPP_CHAT_ID={number}\n")
            self.log("WhatsApp is linked: the agent talks in its own chat")
            self.write_settings()

    def tick(self) -> None:
        self.take_requests()
        self.learn_whatsapp_number()
        if self.updates is not None:
            self.updates.relay_status()


class Warden:
    """Root's part when no root helper runs: Hostinger's Docker deploy runs only a Compose
    file (deploy/hostinger.yml), so this container, root without the dangerous
    capabilities, does what deploy/lineup does on a server: takes the page's answers once,
    writes the agent's .env with its own token, mints the pairing codes within the window
    and closes setup at its end. The page's drop folder is read as hostile, as there."""

    def __init__(
        self,
        drop: Path,
        status: Path,
        config: Path,
        address: str,
        *,
        agent: str = "http://agent:8000",
        page_uid: int = HOSTINGER_PAGE_UID,
        page_gid: int | None = None,
        agent_gid: int = PAGE_UID,
        opener=urllib.request.urlopen,
        clock=time.time,
        sleep=time.sleep,
        log=None,
        gates: Gates | None = None,
    ) -> None:
        self.gates = gates
        self.drop, self.status, self.config = drop, status, config
        self.address = address
        self.agent = agent
        self.page_uid, self.agent_gid = page_uid, agent_gid
        self.page_gid = page_uid if page_gid is None else page_gid
        self.opener, self.clock, self.sleep = opener, clock, sleep
        self.log = log or (lambda text: print(f"setup-warden: {text}", flush=True))
        self.marker = status / "applied"
        self.env = config / ".env"

    def prepare(self) -> None:
        """The three folders, each for whom it is: drop/ the page's alone; status/ root's,
        read by the page's group; config/ root's, read by the agent's group."""
        for path, owner, group, mode in (
            (self.drop, self.page_uid, self.page_gid, 0o700),
            (self.status, 0, self.page_gid, 0o750),
            (self.config, 0, self.agent_gid, 0o750),
        ):
            path.mkdir(parents=True, exist_ok=True)
            if path.is_symlink():
                raise Refused(f"{path}: a link")
            os.chown(path, owner, group)
            os.chmod(path, mode)

    def _say_status(self, stage: str) -> None:
        write_root_file(self.status / "apply-status", stage + "\n", 0o640, group=self.page_gid)

    def _taken(self, name: str) -> bool:
        """Whether the page left this file; it is removed either way, never followed."""
        path = self.drop / name
        if not os.path.lexists(path):
            return False
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
        return True

    def window_over(self) -> bool:
        try:
            return self.clock() - os.lstat(self.marker).st_mtime > PAIRING_WINDOW
        except FileNotFoundError:
            return False

    def healthy(self, tries: int = 120, pause: float = 5) -> bool:
        for _ in range(tries):
            try:
                with self.opener(f"{self.agent}/health", timeout=5) as response:  # noqa: S310
                    if response.status == 200:
                        return True
            except (OSError, ValueError):
                pass
            self.sleep(pause)
        return False

    def _pair(self) -> None:
        pair(
            self.env,
            self.status,
            agent=self.agent,
            opener=self.opener,
            group=self.page_gid,
            marker=self.marker,
            clock=self.clock,
        )

    def close(self, why: str) -> None:
        for entry in list(self.drop.iterdir()) if self.drop.is_dir() else []:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        for name in ("pair.json", "pair-count", "apply-status"):
            (self.status / name).unlink(missing_ok=True)
        write_root_file(self.status / "closed", why + "\n", 0o640, group=self.page_gid)
        self.log(f"setup is closed for good ({why})")

    def tick(self) -> bool:
        """One look at the drop folder; False once setup is over for good."""
        if self.window_over():
            self.close("the pairing window is over")
            return False
        if os.path.lexists(self.drop / "apply.env"):
            if os.path.lexists(self.marker) or configured(self.env):
                self._taken("apply.env")
                self.log("refused: the setup page's answers were applied once already")
            else:
                self._say_status("building")
                try:
                    answers = apply(
                        self.drop,
                        self.address,
                        self.env,
                        self.marker,
                        self.page_uid,
                        None,
                        out_group=self.agent_gid,
                        compose_only=True,
                    )
                except Refused as error:
                    self.log(f"refused: {error}")
                    self._say_status("failed")
                    return True
                if self.gates is not None:
                    self.gates.set(services_of(answers), "chosen on the setup page")
                self.log("answers taken: the agent starts")
                self._say_status("starting")
                try:
                    if not self.healthy():
                        raise Refused("the agent did not answer")
                    self._pair()
                    self._say_status("ready")
                except Refused as error:
                    self.log(f"failed: {error}")
                    self._say_status("failed")
        if self._taken("pair-seen"):
            (self.status / "pair.json").unlink(missing_ok=True)
        if self._taken("pair-request") and os.path.lexists(self.marker):
            try:
                self._pair()
            except Refused as error:
                self.log(f"refused: {error}")
        if self._taken("done"):
            self.close("setup is done")
            return False
        return True

    def run(self, interval: float = 2) -> int:
        """Setup until it closes; the optional services' switches for as long as it runs."""
        self.prepare()
        if self.gates is not None:
            self.gates.prepare()
            self.gates.write_settings()
        setup_open = not os.path.lexists(self.status / "closed")
        if setup_open:
            self.log("waiting for the setup page's answers")
        elif self.gates is None:
            self.log("setup was closed for good: nothing to do")
            return 0
        while True:
            if setup_open:
                setup_open = self.tick()
            if self.gates is not None:
                self.gates.tick()
            elif not setup_open:
                return 0
            self.sleep(interval)


# --- The server's updates (docs/updates.md) ---------------------------------------------------
#
# The agent asks for a release, ``v<MAJOR.MINOR.PATCH>`` and nothing else; root's side (this
# warden on the Hostinger path, deploy/self_update.py on a server of deploy/install.sh) checks
# it against the project's published releases before anything is fetched.

REPOSITORY = "robinalexandre/lineup"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
RELEASE_TAG = re.compile(r"v(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
UPDATES_A_DAY = 3


def version_of(text: str) -> tuple[int, int, int] | None:
    found = RELEASE_TAG.fullmatch("v" + text) if isinstance(text, str) and text else None
    return (int(found.group(1)), int(found.group(2)), int(found.group(3))) if found else None


def code_version(folder: Path) -> str:
    """The release the code in ``folder`` says it is (src/lineup_agent/__init__.py)."""
    try:
        text = (folder / "src" / "lineup_agent" / "__init__.py").read_text()
    except OSError:
        return ""
    found = re.search(r'^__version__ = "(\d+\.\d+\.\d+)"$', text, flags=re.M)
    return found.group(1) if found else ""


def published(opener=urllib.request.urlopen) -> list[str]:
    """The versions of the project's published releases (no draft, no pre-release)."""
    request = urllib.request.Request(  # noqa: S310 (a fixed https URL)
        RELEASES_URL, headers={"Accept": "application/vnd.github+json"}
    )
    with opener(request, timeout=20) as response:
        releases = json.loads(response.read(2_000_000))
    found = []
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        tag = RELEASE_TAG.fullmatch(str(release.get("tag_name") or ""))
        if tag:
            found.append(".".join(tag.groups()))
    return found


def check_release(version: str, current: str, opener=urllib.request.urlopen) -> None:
    """Refused unless ``version`` is a published release, later than ``current`` and of its
    major version (a new major is installed by hand)."""
    wanted, now = version_of(version), version_of(current)
    if wanted is None or now is None:
        raise Refused(f"{version!r} or the running {current!r} is not a version")
    if wanted[0] != now[0] or wanted <= now:
        raise Refused(f"{version} is not a later release of {now[0]}.x than {current}")
    try:
        releases = published(opener)
    except (OSError, ValueError) as error:
        raise Refused(f"the releases could not be read ({type(error).__name__})") from error
    if version not in releases:
        raise Refused(f"{version} is not a published release")


class Tries:
    """The updates tried in the last day, kept in root's own file: UPDATES_A_DAY at most."""

    def __init__(self, path: Path, clock=time.time) -> None:
        self.path, self.clock = path, clock

    def recent(self) -> list[float]:
        try:
            kept = json.loads(self.path.read_text())
        except (OSError, ValueError):
            kept = []
        day = self.clock() - 86400
        return (
            [t for t in kept if isinstance(t, int | float) and t > day]
            if isinstance(kept, list)
            else []
        )

    def allowed(self) -> bool:
        return len(self.recent()) < UPDATES_A_DAY

    def add(self) -> None:
        write_root_file(self.path, json.dumps([*self.recent(), self.clock()]) + "\n", 0o600)


class UpdateRelay:
    """The warden's part of an update on the Hostinger path: the agent's ask (``update`` in
    its switches folder, read as hostile by ``Gates``) checked here, then handed to the
    updater, the one container with the Docker socket (deploy/updater.py), as a file of
    root's in their shared volume; the updater's status copied for the agent to read
    (``update.json`` next to its .env)."""

    def __init__(
        self,
        queue: Path,
        config: Path,
        code: Path = Path("/app"),
        *,
        agent_gid: int = PAGE_UID,
        opener=urllib.request.urlopen,
        clock=time.time,
        log=None,
    ) -> None:
        self.queue, self.config, self.code = queue, config, code
        self.agent_gid = agent_gid
        self.opener, self.clock = opener, clock
        self.tries = Tries(queue / "tries.json", clock)
        self.log = log or (lambda text: print(f"setup-warden: {text}", flush=True))
        self._relayed = b""

    def prepare(self) -> None:
        self.queue.mkdir(parents=True, exist_ok=True)
        if self.queue.is_symlink():
            raise Refused(f"{self.queue}: a link")
        os.chown(self.queue, 0, 0)
        os.chmod(self.queue, 0o700)

    def ask(self, text: str) -> None:
        """The agent's ask, ``v<version>``: handed on once checked, else logged."""
        try:
            if not RELEASE_TAG.fullmatch(text):
                raise Refused("update: not v<MAJOR.MINOR.PATCH>")
            if os.path.lexists(self.queue / "request"):
                raise Refused("an update is already waiting")
            if not self.tries.allowed():
                raise Refused(f"{UPDATES_A_DAY} updates tried in a day already")
            check_release(text[1:], code_version(self.code), self.opener)
        except Refused as error:
            self.log(f"refused the agent's update: {error}")
            return
        self.tries.add()
        write_root_file(self.queue / "request", text + "\n", 0o600)
        self.log(f"update to {text[1:]} handed to the updater")

    def relay_status(self) -> None:
        """The updater's status, as the agent reads it; only when it changed."""
        try:
            data = (self.queue / "status.json").read_bytes()[:4096]
        except OSError:
            return
        if data == self._relayed:
            return
        try:
            status = json.loads(data)
        except ValueError:
            return
        if not isinstance(status, dict):
            return
        kept = {k: status.get(k) for k in ("state", "version", "from", "reason", "at")}
        write_root_file(
            self.config / "update.json", json.dumps(kept) + "\n", 0o640, group=self.agent_gid
        )
        self._relayed = data


def read_address(path: Path) -> str:
    address = path.read_text().strip()
    ipv4 = r"(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}"
    name = r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
    if not re.fullmatch(f"{ipv4}|{name}", address):
        raise Refused(f"{path}: not an IPv4 address or a DNS name")
    return address


def tailscale_status(text: str) -> str:
    """``tailscale status --json`` read for deploy/lineup: its state, the server's tailnet
    name, and whether the tailnet gives HTTPS certificates ("yes" or "no")."""
    try:
        status = json.loads(text)
        state = str(status.get("BackendState") or "")
        name = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
        certs = bool(status.get("CertDomains"))
    except (ValueError, AttributeError) as error:
        raise Refused("not Tailscale's status") from error
    if not re.fullmatch(r"[A-Za-z]{1,20}", state):
        raise Refused("not Tailscale's status")
    if not re.fullmatch(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+ts\.net", name):
        name = ""
    return f"{state} {name or '-'} {'yes' if certs else 'no'}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=["apply", "code", "pair", "warden", "tailscale-status"])
    parser.add_argument("--config", type=Path, help="warden: the agent's settings folder")
    parser.add_argument("--address-file", type=Path, help="warden: the server's address")
    parser.add_argument("--gates", type=Path, help="warden: the optional services' gates")
    parser.add_argument("--switches", type=Path, help="warden: the agent's asks for them")
    parser.add_argument("--files", type=Path, help="warden: the image's files they run with")
    parser.add_argument("--updates", type=Path, help="warden: the folder shared with the updater")
    parser.add_argument("--drop", type=Path)
    parser.add_argument("--address")
    parser.add_argument("--out", type=Path, help="apply: the .env to write")
    parser.add_argument("--marker", type=Path, help="apply: root's mark of answers taken")
    parser.add_argument("--env", type=Path, help="pair: the agent's .env")
    parser.add_argument("--status", type=Path, help="pair: root's folder the page reads")
    parser.add_argument("--uid", type=int, default=PAGE_UID)
    parser.add_argument("--acme-ca", help="root's ACME directory, kept in .env")
    parser.add_argument(
        "--https",
        default="public",
        help="apply: how the server's HTTPS comes (LINEUP_HTTPS): public, tailscale, lan-http",
    )
    args = parser.parse_args(argv)
    try:
        if args.what == "tailscale-status":
            print(tailscale_status(sys.stdin.read(1_000_000)))
            return 0
        if args.what == "code":
            code = read_dropped(args.drop / "setup-code", args.uid).strip()
            if not re.fullmatch(r"[2-9A-Z]{5}(-[2-9A-Z]{5}){2}", code):
                raise Refused("setup-code: not a setup code")
            print(code)
        elif args.what == "warden":
            if not (args.drop and args.status and args.config and args.address_file):
                parser.error("warden needs --drop, --status, --config and --address-file")
            address = read_address(args.address_file)
            gates = None
            if args.gates and args.switches and args.files:
                updates = UpdateRelay(args.updates, args.config) if args.updates else None
                gates = Gates(
                    args.gates, args.switches, args.config, args.files, address, updates=updates
                )
            return Warden(args.drop, args.status, args.config, address, gates=gates).run()
        elif args.what == "pair":
            if not (args.env and args.status and args.marker):
                parser.error("pair needs --env, --status and --marker")
            pair(args.env, args.status, marker=args.marker)
        else:
            if not (args.drop and args.address and args.out and args.marker):
                parser.error("apply needs --drop, --address, --out and --marker")
            apply(
                args.drop,
                args.address,
                args.out,
                args.marker,
                args.uid,
                args.acme_ca,
                https=args.https,
            )
    except Refused as error:
        print(f"setup_drop: refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
