"""Runtime configuration, loaded from environment variables (or a .env file).

Run ``python scripts/setup.py`` to write a .env interactively; .env.example lists every
setting with a comment.
"""

import ipaddress
import re
from collections.abc import Callable
from datetime import date, time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    Field,
    PrivateAttr,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic.fields import FieldInfo
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    NoDecode,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from lineup_agent.activities import resolve
from lineup_agent.feature_groups import DEFAULT_PUSH_RELAY_URL
from lineup_agent.llm import (
    ANTHROPIC,
    CUSTOM,
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_ANTHROPIC_SEARCH_MODEL,
    DOCUMENT_PROVIDERS,
    PROVIDERS,
    WEB_SEARCH_PROVIDERS,
    needs_key,
)
from lineup_agent.speech import DEFAULT_MODEL, DEFAULT_VOICE_ID

CsvList = Annotated[list[str], NoDecode]
# ENGINE's value for Codex on a ChatGPT plan (docs/chatgpt-subscription.md).
CHATGPT_ENGINE = "chatgpt-subscription"
# Same rule as tools.ridexp.ID_PATTERN: the id goes into RideXP API paths and links.
RideXPId = Annotated[str, Field(pattern=r"^[0-9A-Za-z_-]{1,64}$")]

# Lineup's shared Google OAuth client for the iPhone and Mac apps (an iOS client: public,
# PKCE, no secret; Google Calendar scopes only). docs/accounts.md#what-the-server-owner-sets-up
LINEUP_GOOGLE_IOS_CLIENT_ID = (
    "814447775749-d7k68jif2mbhdg60u50nn4e2v303j8qp.apps.googleusercontent.com"
)
# Lineup's shared Microsoft Entra app (public client, any tenant and personal accounts, the
# device code flow, no secret): Graph calendars, Outlook IMAP and SMTP.
# docs/accounts.md#what-the-server-owner-sets-up
LINEUP_MICROSOFT_CLIENT_ID = "15b86e82-737d-44ae-9341-7222832c11a3"
# Settings whose empty value turns a feature off where every other empty value means "not
# set": these have Lineup's own value as default, and an owner may want none.
EMPTY_TURNS_OFF = ("google_ios_client_id", "microsoft_client_id")

# The chats what the agent says by itself and the code's questions may go to
# (main_channels.py), in the order the app lists them; MAIN_CHANNELS also takes "both"
# (WhatsApp and the app) and "all" (every one set up).
MAIN_CHANNELS = ("lineup", "whatsapp", "telegram")
MAIN_CHANNEL_ALIASES = {"both": ("whatsapp", "lineup"), "all": MAIN_CHANNELS}


def parse_main_channels(value: str) -> tuple[str, ...]:
    """MAIN_CHANNELS as channel ids, each once; () for empty: the first chat set up."""
    ids: list[str] = []
    for item in (part.strip().lower() for part in value.split(",")):
        if not item:
            continue
        found = MAIN_CHANNEL_ALIASES.get(item, (item,))
        unknown = [i for i in found if i not in MAIN_CHANNELS]
        if unknown:
            known = ", ".join([*MAIN_CHANNELS, *MAIN_CHANNEL_ALIASES])
            raise ValueError(f"unknown chat channel {unknown[0]!r}; known: {known}")
        ids += [i for i in found if i not in ids]
    return tuple(ids)


# Where measured wind can come from (tools/live_wind.py), each with its own coverage.
LIVE_WIND_SOURCES = ("openwindmap", "metar", "meteofrance")

# Sections the morning briefing and the evening recap can include.
BRIEF_SECTIONS = (
    "calendar",
    "travel",
    "mail",
    "pull_requests",
    "reminders",
    "weather",
    "activities",
)


class WindSpot(BaseModel):
    name: str
    latitude: float
    longitude: float
    # Compass points the spot works with (e.g. ["W", "SW", "NW"]); empty means any direction.
    directions: list[str] = []
    min_knots: float = 12
    # Days the user is near it (a season, a move); outside, it is left out unless asked for.
    active_from: date | None = None
    active_until: date | None = None
    # With RIDEXP_ENABLED: the RideXP spot to read (the id in its page address); empty, the
    # nearest one.
    ridexp_id: RideXPId | None = None


class SurfSpot(BaseModel):
    name: str
    latitude: float
    longitude: float
    # Compass point the beach faces (towards the sea): offshore wind comes from the opposite.
    facing: str
    min_wave_m: float = 0.5
    max_wave_m: float = 2.5
    active_from: date | None = None
    active_until: date | None = None
    ridexp_id: RideXPId | None = None


class HomeMove(BaseModel):
    """Where the user lives from a given day (a move, a season elsewhere), instead of
    HOME_LATITUDE/HOME_LONGITUDE."""

    active_from: date
    latitude: float
    longitude: float


class LocationZone(BaseModel):
    """A named place the phone watches (hub_location.py): entering or leaving it is told to
    the hub. Home and the spots in season are zones by themselves."""

    name: str
    latitude: float
    longitude: float
    radius_m: Annotated[int, Field(ge=100, le=5000)] = 300


Place = tuple[float, float]
# Home as of now, or None when unknown: the user may move.
HomeNow = Callable[[], Place | None]


def home_on(home: Place | None, moves: list[HomeMove], day: date) -> Place | None:
    started = [m for m in moves if m.active_from <= day]
    if not started:
        return home
    latest = max(started, key=lambda m: m.active_from)
    return (latest.latitude, latest.longitude)


def home_now(home: Place | HomeNow | None) -> HomeNow:
    return home if callable(home) else lambda: home


def in_season(spot: WindSpot | SurfSpot, day: date) -> bool:
    return (spot.active_from is None or spot.active_from <= day) and (
        spot.active_until is None or day <= spot.active_until
    )


class MailAccount(BaseModel):
    name: str
    host: str
    username: str
    # The login's password; empty with ``oauth``.
    password: SecretStr | None = None
    # Logs in with OAuth (XOAUTH2) instead of a password: "microsoft" or "google", with the
    # sign-in made from the Lineup app's Accounts screen for this username (accounts.py).
    oauth: Literal["google", "microsoft"] | None = None
    port: int = 993
    mailbox: str = "INBOX"
    # Let the agent save drafts, flag emails and file them into the user's own folders in
    # this account. It never deletes, and sends only with "send" below on the user's tap.
    # Off: the account is only read.
    write: bool = False
    # The From address of the drafts, when the login isn't the address (some providers
    # log in with a user name).
    address: str | None = None
    # The special folders, when the server neither marks them (SPECIAL-USE) nor gives them
    # a usual name: their exact names, e.g. "INBOX.Drafts". Empty: found by itself.
    drafts: str | None = None
    sent: str | None = None
    trash: str | None = None
    # Watch the inbox for new mail as it arrives (IMAP IDLE, mail_watch.py) when
    # MAIL_REALTIME is on. Off: this account is only read by the tasks and on request.
    realtime: bool = True
    # Sending (docs/mail-calendar.md#sending-an-email): the agent may send one of this
    # account's drafts, each only on the user's own tap on that exact email. Needs write.
    # This is the starting value of the account's switch in the Lineup app, which wins once
    # it was used (DATA_DIR/mail-send.json).
    send: bool = False
    # The SMTP submission server; empty: the IMAP host with "imap." made "smtp."
    # (imap.gmail.com gives smtp.gmail.com). 587 is STARTTLS, 465 TLS from the start.
    smtp_host: str | None = None
    smtp_port: int = 587
    # The SMTP login when it differs from the IMAP one; empty: the same.
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # Save a copy of what was sent in the Sent folder. Empty: yes, except on Gmail, which
    # saves it by itself; false for another provider that does too.
    sent_copy: bool | None = None
    # Servers typed in the app (accounts.py): each IMAP and SMTP connection checks again
    # that the name resolves to public addresses only, and goes to one of them
    # (typed_hosts.py). Never needed in .env.
    guarded: bool = False

    @model_validator(mode="after")
    def _send_needs_write(self) -> "MailAccount":
        if self.send and not self.write:
            raise ValueError(f'Mail account {self.name}: "send" needs "write": true.')
        if self.smtp_port not in (465, 587, 25, 2525):
            raise ValueError(f"Mail account {self.name}: smtp_port is 587, 465, 25 or 2525.")
        return self

    @property
    def smtp_server(self) -> str | None:
        """Where this account submits email, or None when no server is known."""
        if self.smtp_host:
            return self.smtp_host.strip() or None
        if self.host.lower().startswith("imap."):
            return "smtp." + self.host[len("imap.") :]
        return None

    # Where the access token of an ``oauth`` login comes from, set by accounts.py, and
    # whether that sign-in allows sending over SMTP too.
    _token: Callable[[], str] | None = PrivateAttr(default=None)
    _token_sends: bool = PrivateAttr(default=False)

    @model_validator(mode="after")
    def _has_a_login(self) -> "MailAccount":
        if self.password is None and self.oauth is None:
            raise ValueError(f"mail account {self.name}: a password or oauth is needed")
        return self

    def use_token(self, token: Callable[[], str] | None, *, sends: bool = False) -> "MailAccount":
        self._token = token
        self._token_sends = sends
        return self

    @property
    def oauth_sends(self) -> bool:
        """An OAuth login whose sign-in allows SMTP submission (XOAUTH2)."""
        return self.oauth is not None and self._token is not None and self._token_sends

    def xoauth2(self) -> str | None:
        """The SASL XOAUTH2 string of an OAuth login (blocking: it may refresh the token),
        or None for a password login."""
        if self.oauth is None:
            return None
        if self._token is None:
            raise ValueError(f"{self.name}: no {self.oauth} sign-in for {self.username}")
        return f"user={self.username}\x01auth=Bearer {self._token()}\x01\x01"


class McpServer(BaseModel):
    """A remote MCP server the agent may use (docs/connectors.md)."""

    # Short name in the agent's tool names: "bank" gives bank_help, bank_read, bank_write.
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,19}$")
    # What the user calls it, e.g. the bank's name; the name when empty.
    label: str = ""
    url: str
    # How to log in: a fixed token; OAuth client credentials (client_id, client_secret,
    # token_url); or an OAuth refresh token from a sign-in made in the app or with
    # scripts/mcp_login.py (client_id, refresh_token, token_url). Nothing set: no login.
    token: SecretStr | None = None
    token_url: str | None = None
    client_id: str | None = None
    client_secret: SecretStr | None = None
    refresh_token: SecretStr | None = None
    resource: str | None = None
    scope: str | None = None
    # A sign-in made from the app (connector_sign_in.py): who it is, when, and where the
    # service revokes it. Shown in the app; the agent never uses them.
    account: str = ""
    signed_in_at: str | None = None
    revocation_url: str | None = None
    # off: the agent only reads. confirm: a write waits for the user's yes, shown whole.
    writes: Literal["off", "confirm"] = "off"
    # Server tools that only read, though the server doesn't flag them read-only.
    read_tools: list[str] = []
    # An HTTP proxy to reach the server through, e.g. the tailnet sidecar's
    # (http://tailscale:1055) for the private bridge on the user's computer.
    proxy: str | None = None

    @model_validator(mode="after")
    def _login_is_whole(self) -> "McpServer":
        if not self.url.startswith(("https://", "http://")):
            raise ValueError(f"{self.name}: url must start with https:// or http://")
        if self.token is None and (self.client_id or self.refresh_token or self.client_secret):
            if not (self.client_id and self.token_url):
                raise ValueError(f"{self.name}: an OAuth login needs client_id and token_url")
            if self.refresh_token is None and self.client_secret is None:
                raise ValueError(f"{self.name}: set client_secret or refresh_token")
        if self.proxy is not None and not self.proxy.startswith(("http://", "https://")):
            raise ValueError(f"{self.name}: proxy must start with http:// or https://")
        return self


WAKE_METHODS = ("wol", "home_assistant", "sleep_proxy")
LIMITED_BROADCAST = "255.255.255.255"
# A home network's addresses: RFC 1918, shared (a tailnet's), unique local.
HOME_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7")
)
_MAC = re.compile(r"^[0-9A-Fa-f]{2}([:-]?)(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}$")


def home_address_refused(address: str) -> str | None:
    """Why an address typed for a computer at home is refused: only the home network's
    private ranges (RFC 1918, unique local, shared), never a public, loopback, link-local
    (the cloud's metadata address), multicast or reserved one."""
    try:
        ip = ipaddress.ip_address(address.strip("[]").split("%")[0])
    except ValueError:
        return "not an address"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return "a loopback, link-local, multicast or unspecified address"
    if not any(ip in network for network in HOME_NETWORKS):
        return "not an address of the home network"
    return None


class WakeDevice(BaseModel):
    """A computer of the user's that the agent may wake at home (docs/wake.md)."""

    # Short name the tool takes, e.g. "desktop".
    name: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,19}$")
    # What the user calls it; the name when empty.
    label: str = ""
    # Its name in the handoff notes' `for:` (the runner's machines folder); the name when
    # empty. A run note due for it wakes it.
    machine: str = Field("", pattern=r"^([a-z0-9][a-z0-9._-]{0,39})?$")
    # wol: a Wake-on-LAN magic packet sent by this server, which must be on the home network.
    # home_assistant: the same packet sent by Home Assistant (its wake_on_lan integration).
    # sleep_proxy: a connection to `port` through HOME_PROXY_URL, which a Bonjour Sleep
    # Proxy (an Apple TV, a HomePod, an AirPort) answers by waking a sleeping Mac.
    method: Literal["wol", "home_assistant", "sleep_proxy"] = "wol"
    # The network card's MAC address, for wol and home_assistant.
    mac: str | None = None
    # The home network's broadcast address for the packet (192.168.1.255); empty: the
    # limited broadcast, 255.255.255.255.
    broadcast: str | None = None
    # Its fixed address on the home network (a static lease), and a TCP port it answers on
    # when awake (SSH: 22): knocked by sleep_proxy, and how the agent tells it woke.
    host: str | None = None
    port: int = Field(22, ge=1, le=65535)
    # The wake service on the computer (scripts/wake_service_setup.sh) and its token: told
    # how long to stay awake, it also runs what it was set up to run (the notes' sync).
    wake_port: int | None = Field(None, ge=1, le=65535)
    wake_token: SecretStr | None = None
    # The MCP_SERVERS name of a connector that runs on this computer (the private bridge):
    # a call that finds it unreachable wakes it and tries once more.
    connector: str = ""

    @property
    def machine_name(self) -> str:
        return self.machine or self.name

    @property
    def shown(self) -> str:
        return self.label or self.name

    @model_validator(mode="after")
    def _whole(self) -> "WakeDevice":
        if self.method in ("wol", "home_assistant"):
            if not self.mac or not _MAC.match(self.mac):
                raise ValueError(f"{self.name}: {self.method} needs mac, like 00:00:5e:00:53:01")
        elif not self.host:
            raise ValueError(f"{self.name}: sleep_proxy needs host")
        if self.wake_port is not None and not (self.host and self.wake_token):
            raise ValueError(f"{self.name}: wake_port needs host and wake_token")
        # Addresses, never names: a name could later point anywhere, and the home's own names
        # (desktop.local) don't resolve from a server elsewhere.
        if self.host and (why := home_address_refused(self.host)) is not None:
            raise ValueError(f"{self.name}: host is {why}")
        if self.broadcast and self.broadcast != LIMITED_BROADCAST:
            try:
                ipaddress.IPv4Address(self.broadcast)
            except ValueError:
                raise ValueError(f"{self.name}: broadcast is an IPv4 address") from None
            if (why := home_address_refused(self.broadcast)) is not None:
                raise ValueError(f"{self.name}: broadcast is {why}")
        return self


class Drive(BaseModel):
    """A file drive: one remote of the rclone sidecar (docs/drives.md)."""

    # Short name the tools take, e.g. "gdrive", "nas".
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,19}$")
    # What the user calls it ("Google Drive", "Home NAS"); the service's name when empty.
    label: str = ""
    # The remote as rclone's config names it, with an optional folder: "gdrive:",
    # "nas:Documents", or a view made with rclone's combine or alias.
    remote: str = Field(pattern=r"^[\w][\w .+@-]*:[^\x00-\x1f]*$")
    # rclone's type of the storage behind it (drive, iclouddrive, onedrive, dropbox,
    # webdav, sftp, s3...): only used to say what to do when its login fails, and where
    # the service keeps what is deleted. Empty: general advice.
    backend: str = ""
    # The agent only lists, searches and reads there.
    read_only: bool = False
    # Index the text inside its files for search_drive_content (every readable file is
    # downloaded once): false for a drive too big or billed by the download.
    content: bool = True


class _EmptyTurnsOff(PydanticBaseSettingsSource):
    """The settings of EMPTY_TURNS_OFF set empty, in the environment or else the .env file,
    which ``env_ignore_empty`` would drop for their default."""

    def __init__(self, settings_cls: type[BaseSettings], env_file: Any) -> None:
        super().__init__(settings_cls)
        self.sources = (
            EnvSettingsSource(settings_cls, env_ignore_empty=False),
            DotEnvSettingsSource(settings_cls, env_file=env_file, env_ignore_empty=False),
        )

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        found: dict[str, Any] = {}
        for name in EMPTY_TURNS_OFF:
            for source in self.sources:
                if name in source.env_vars:
                    if not (source.env_vars[name] or "").strip():
                        found[name] = ""
                    break
        return found


class Settings(BaseSettings):
    # Empty values (HOME_LATITUDE=) mean "not set", as in .env.example, except for
    # EMPTY_TURNS_OFF's, where empty turns the feature off.
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", populate_by_name=True, env_ignore_empty=True
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        env_file = getattr(dotenv_settings, "env_file", None)
        return (
            init_settings,
            _EmptyTurnsOff(settings_cls, env_file),
            env_settings,
            dotenv_settings,
            file_secret_settings,
        )

    # --- API exposed to clients (Siri Shortcut, Home Assistant, scheduled tasks...) ----
    agent_api_token: SecretStr = Field(description="Bearer token every client must send.")
    # FastAPI's /docs, /redoc and /openapi.json, which it serves without the token.
    api_docs: bool = False

    # --- Language model ----------------------------------------------------------------
    # anthropic, one of the Chat Completions endpoints known by name (openai, mistral, groq,
    # openrouter, gemini, ollama, lmstudio), or openai-compatible with LLM_BASE_URL.
    llm_provider: str = ANTHROPIC
    # Not needed by a local server (ollama, lmstudio, openai-compatible).
    llm_api_key: SecretStr | None = Field(
        None, validation_alias=AliasChoices("llm_api_key", "anthropic_api_key")
    )
    # Required except for anthropic, where it defaults to DEFAULT_ANTHROPIC_MODEL.
    llm_model: str = Field("", validation_alias=AliasChoices("llm_model", "anthropic_model"))
    # Where the Chat Completions API is, ending in /v1 for most servers. Required for
    # openai-compatible; for a named provider it replaces the usual address (e.g. Ollama
    # on another machine: http://192.168.1.20:11434/v1).
    llm_base_url: str | None = None
    max_tokens: int = 1024
    max_tool_iterations: int = 8
    # A reply read in a chat (display "chat") may be longer and take more rounds of tools
    # than a spoken one: the user can wait for it.
    max_chat_tokens: int = 4096
    max_chat_tool_iterations: int = 30

    # --- Claude on a Claude subscription instead of the API (docs/subscription.md) -----
    # Who answers. "api": the provider's API with the key above. "subscription", only
    # with LLM_PROVIDER=anthropic: Claude Code through the Agent SDK (the "subscription"
    # extra), signed in with CLAUDE_CODE_OAUTH_TOKEN, on the user's Claude plan. The API
    # takes what the subscription can't (a file to read, a usage limit, an error) when
    # LLM_API_KEY is set; without a key those turns get a reply that says so.
    # "chatgpt-subscription", only with LLM_PROVIDER=openai: Codex on the user's ChatGPT
    # plan (docs/chatgpt-subscription.md), signed in from the chat with a device code; the
    # same SUBSCRIPTION_MODEL, SUBSCRIPTION_DISPLAYS and API key rules.
    engine: Literal["api", "subscription", "chatgpt-subscription"] = "api"
    # The token `claude setup-token` prints (valid a year).
    claude_code_oauth_token: SecretStr | None = None
    # Empty: LLM_MODEL.
    subscription_model: str = ""
    # Where the subscription answers, among voice, notification, chat: it starts a Claude
    # Code process per turn, a few seconds a chat can wait for and a voice hardly can. The
    # API answers the others; without LLM_API_KEY the subscription answers everywhere.
    subscription_displays: CsvList = ["chat"]

    # --- Home Assistant (optional: without a token, the home tools are off) ------------
    ha_url: str = "http://homeassistant.local:8123"
    ha_token: SecretStr | None = None
    ha_timeout_seconds: float = 10.0
    # HTTP proxy to reach Home Assistant, e.g. a VPN sidecar's outbound proxy.
    ha_proxy_url: str | None = None
    # Only entities in these domains are visible / controllable by the agent.
    ha_exposed_domains: CsvList = [
        "light",
        "switch",
        "cover",
        "climate",
        "fan",
        "media_player",
        "scene",
        "script",
        "vacuum",
        "sensor",
        "binary_sensor",
        "weather",
        "lock",
        "alarm_control_panel",
    ]
    # Actions on these domains need an explicit spoken confirmation in a *later* turn.
    ha_sensitive_domains: CsvList = ["lock", "alarm_control_panel", "cover"]
    # Entities the agent must never see or touch, whatever their domain.
    ha_entity_denylist: CsvList = []

    # --- Home devices driven directly, without Home Assistant (docs/home-devices.md) ---
    # HTTP proxy to reach the home network from elsewhere; HA_PROXY_URL when empty.
    home_proxy_url: str | None = None
    home_timeout_seconds: float = 10.0
    # Philips Hue bridge: its address on the home network and an app key.
    hue_bridge_url: str | None = None
    hue_app_key: SecretStr | None = None
    # Devialet Phantom speaker: its address; no login. Volumes are capped.
    devialet_url: str | None = None
    devialet_max_volume: int = Field(70, ge=0, le=100)
    # A Google TV / Android TV device (a TV, a projector, a box): its address, and the
    # client certificate scripts/android_tv_pair.py had it accept. Needs the android-tv
    # extra. ANDROID_TV_NAME is what the user calls it ("TV", "projector").
    android_tv_host: str | None = None
    android_tv_client_cert: SecretStr | None = None
    android_tv_client_key: SecretStr | None = None
    android_tv_max_volume: int = Field(70, ge=0, le=100)
    android_tv_name: str = "TV"
    # Apps besides the built-in ones (netflix, youtube, prime video, disney+), as JSON:
    # {"name": {"package": "...", "link": "deep link, or null"}}; "name": null drops one.
    android_tv_apps: dict[str, Any] = {}
    # The live TV app (one of the apps) that takes a channel number typed on the remote,
    # and names for those numbers, as JSON: {"news one": 1}. Empty: no live channels.
    android_tv_channel_app: str | None = None
    android_tv_channels: dict[str, Any] = {}
    # navigate_tv: a helper model that sees the device's screen over ADB and presses the
    # remote's keys to reach something inside an app. Needs the adb program and the device
    # paired with scripts/android_tv_adb.py. The model must read pictures; empty: a small
    # Claude model with Anthropic, LLM_MODEL otherwise. At most that many actions per goal.
    android_tv_navigator: bool = False
    android_tv_navigator_model: str = ""
    android_tv_navigator_actions: int = Field(25, ge=1, le=100)
    # Apple TV and HomePods through pyatv (the apple extra): the profile JSON that
    # `scripts/apple_devices.py profile` prints on the home network, and the Apple TV's
    # pairing from `scripts/apple_devices.py pair`. Empty profile: no tool.
    apple_devices: str = ""
    apple_tv_companion_credentials: SecretStr | None = None
    apple_tv_airplay_credentials: SecretStr | None = None
    # Nuki smart lock through the Nuki Web API (token from web.nuki.io > API).
    nuki_api_token: SecretStr | None = None
    # Proof only the user has, asked before a door opens (scripts/unlock_codes_setup.py):
    # an authenticator app's secret and/or a secret phrase. Neither: opening always waits
    # for the user's go in a later message.
    unlock_totp_secret: SecretStr | None = None
    unlock_phrase: SecretStr | None = None
    # A connected car through its maker's cloud (tools/car.py, docs/home-devices.md).
    # Off by default. CAR_PROVIDER names the make: "audi" (myAudi) is the only one so
    # far, through the private API of the maker's app: unofficial, it may break, and
    # the maker's terms may not allow it. scripts/audi_login.py writes the refresh
    # token, the client id and the VIN. CAR_PIN (Audi: the S-PIN) allows locking and
    # the heating; unlocking also needs the unlock codes above. CAR_NAME: how you call
    # the car ("the Audi").
    car_provider: Literal["", "audi"] = ""
    car_vin: str | None = None
    car_refresh_token: SecretStr | None = None
    car_client_id: str | None = None
    car_pin: SecretStr | None = None
    car_name: str = ""
    # Netatmo cameras, weather station, thermostat (scripts/netatmo_login.py).
    netatmo_client_id: str | None = None
    netatmo_client_secret: SecretStr | None = None
    netatmo_refresh_token: SecretStr | None = None
    # Cameras seen now (tools/cameras.py, docs/home-devices.md#cameras): Netatmo's come with
    # the settings above. CAMERAS_RTSP: cameras with an RTSP stream on the home network,
    # "Name=rtsp://user:password@host:554/path", several separated by ";" (the "video"
    # extra reads them). An Aqara camera with a privacy mode can also be woken for a picture
    # and turned, through Aqara's cloud (unofficial): AQARA_TOKEN, AQARA_PHONE_ID and
    # AQARA_CAMERA_DID come from scripts/aqara_login.py, AQARA_REGION is the account's
    # region, AQARA_CAMERA the camera's name in CAMERAS_RTSP (empty: the only one there).
    # CAMERA_WAKE_SECONDS and CAMERA_TURN_SECONDS: how long it is left to get ready after
    # waking and after a turn, before its picture.
    cameras_rtsp: SecretStr | None = None
    aqara_token: SecretStr | None = None
    aqara_phone_id: str | None = None
    aqara_camera_did: str | None = None
    aqara_region: Literal["EU", "US", "CN"] = "EU"
    aqara_camera: str = ""
    camera_wake_seconds: float = Field(5.0, ge=0, le=60)
    camera_turn_seconds: float = Field(3.0, ge=0, le=60)
    # PetKit feeder and litter box (cloud, unofficial API: the petkit extra), through a
    # second PetKit account the devices are shared with. PETKIT_REGION: a country code
    # PetKit routes to its regional server; HOME_COUNTRY when empty.
    petkit_username: str | None = None
    petkit_password: SecretStr | None = None
    petkit_region: str | None = None
    # With a chat or NTFY_URL: a message when the litter or the food gets under these
    # levels (%), and when the waste bin is full, again every PETKIT_BIN_REMIND_MINUTES;
    # nothing between
    # PETKIT_QUIET_START and PETKIT_QUIET_END (hours of the day).
    petkit_alerts: bool = True
    petkit_litter_alert_percent: int = Field(50, ge=0, le=100)
    petkit_food_alert_percent: int = Field(45, ge=0, le=100)
    petkit_bin_remind_minutes: int = Field(120, ge=1)
    petkit_check_minutes: int = Field(180, ge=1)
    petkit_quiet_start: int = Field(22, ge=0, le=23)
    petkit_quiet_end: int = Field(8, ge=0, le=23)
    # Leaving home (POST /v1/departure, departure.py): what is still unlocked, on or
    # playing among the devices set up, each fix waiting for the user's go.
    departure_check: bool = True
    # Two more ways to learn that the user left, both off by default; either one makes a
    # departure checked once, whichever sees it first, and shows the check in Lineup's places
    # with a switch. DEPARTURE_ON_LEAVING_HOME: Lineup's phone leaving the home zone
    # (LOCATION_ENABLED). DEPARTURE_WIFI_MINUTES: the phone off the home Wi-Fi this long,
    # read on the router (ROUTER_PROVIDER), only between DEPARTURE_WIFI_FROM_HOUR and
    # DEPARTURE_WIFI_TO_HOUR (a sleeping phone drops the Wi-Fi too), looked at every
    # DEPARTURE_WIFI_POLL_SECONDS; 0 is off. DEPARTURE_WIFI_DEVICE: that phone as the router
    # names it (empty: the first of ROUTER_PRESENCE_DEVICES).
    departure_on_leaving_home: bool = False
    departure_wifi_minutes: int = Field(0, ge=0, le=240)
    departure_wifi_device: str = ""
    departure_wifi_from_hour: int = Field(8, ge=0, le=23)
    departure_wifi_to_hour: int = Field(22, ge=1, le=24)
    departure_wifi_poll_seconds: int = Field(120, ge=30, le=3600)
    # Off the Wi-Fi with no fresh Lineup position: the phone is asked for one with a silent
    # push (hub_locate.py) and given this long to answer before the Wi-Fi decides; 0 asks
    # nothing. Needs LOCATION_ENABLED and pushes (HUB_PUSH).
    departure_locate_seconds: int = Field(60, ge=0, le=300)
    # Leaving the car (POST /v1/car-left): how long the car is given to report it is
    # parked and locked before it is checked.
    car_left_wait_seconds: int = Field(180, ge=0, le=900)
    # The home's router, read-only (tools/router.py, docs/home-devices.md#router): who is
    # on the home network, and the sentinel's new-device rule. ROUTER_PROVIDER names it:
    # "livebox" (an Orange Livebox, through its web interface's own calls: unofficial) is
    # the only one so far. ROUTER_URL: its address (empty: the provider's usual one);
    # ROUTER_USERNAME: its admin user (empty: the provider's usual one); ROUTER_PASSWORD:
    # its admin password. ROUTER_PRESENCE_DEVICES: the phones who_is_home looks for by
    # default, as the router names them. Reached through HOME_PROXY_URL from elsewhere.
    router_provider: Literal["", "livebox"] = ""
    router_url: str | None = None
    router_username: str | None = None
    router_password: SecretStr | None = None
    router_presence_devices: CsvList = []
    # The home sentinel (sentinel.py, docs/home-devices.md#the-sentinel): rules in code
    # that alert the user, never act. Motion on the Netatmo cameras while the user is away
    # reads Lineup's location, the Wi-Fi departure watch and, when set,
    # SENTINEL_PRESENCE_ENTITY, a Home Assistant entity that says whether they are home (a
    # person.*, a device_tracker.*); batteries and devices offline need a Nuki lock or
    # Netatmo. SENTINEL_DESCRIBE_MODEL describes an event's picture (empty: as
    # DRIVE_OCR_MODEL); its picture goes to that model's provider.
    sentinel: bool = False
    sentinel_presence_entity: str | None = None
    sentinel_describe_model: str = ""

    # --- Assistant persona -------------------------------------------------------------
    assistant_name: str = "Assistant"
    # What the assistant calls the user; empty: no name.
    user_name: str | None = None
    # A text file the owner writes about the assistant, the home and how to answer, added
    # to the system prompt (docs/plugins.md).
    persona_file: str | None = None
    language: str = "en"
    timezone: str = "UTC"
    conversation_ttl_seconds: int = 300
    # A chat (display "chat") is answered hours later: its conversation, with the files
    # sent in it and what waits for the user's go, is kept longer.
    chat_conversation_ttl_seconds: int = 12 * 3600
    max_history_messages: int = 40

    # --- Home location (weather, travel time, web search relevance) --------------------
    home_latitude: float | None = None
    home_longitude: float | None = None
    home_city: str | None = None
    home_country: str | None = None

    # --- Briefing and recap ------------------------------------------------------------
    brief_sections: CsvList = list(BRIEF_SECTIONS)
    weather_detail: Literal["off", "short", "detailed"] = "short"

    # --- Outdoor activities and forecasts (Open-Meteo, no key needed) ------------------
    # Names or aliases from activities.CATALOG, e.g. "surf,wingfoil,cycling".
    outdoor_activities: CsvList = []
    open_meteo_timeout_seconds: float = 10.0
    # Open-Meteo model for wind forecasts; best_match picks one, regional models can be
    # sharper (e.g. meteofrance_seamless, icon_seamless, gfs_seamless).
    wind_model: str = "best_match"
    # Wind, waves and harbour tides at the spots from RideXP (ridexp.net, tools/ridexp.py)
    # instead of Open-Meteo, which stands in for a spot RideXP can't serve. Off by default.
    ridexp_enabled: bool = False
    wind_spots: list[WindSpot] = []
    surf_spots: list[SurfSpot] = []
    # Where the user lives from a given day, when home moves:
    # [{"active_from":"2027-03-01","latitude":0.0,"longitude":0.0}].
    home_moves: list[HomeMove] = []
    # Wind measured now near the spots (tools/live_wind.py, docs/outdoor.md). Sources, each
    # optional: openwindmap (open beacons, no key), metar (airport stations worldwide, no
    # key), meteofrance (stations in France, needs METEOFRANCE_APPLICATION_ID).
    live_wind_sources: CsvList = []
    live_wind_radius_km: float = Field(20.0, gt=0, le=200)
    meteofrance_application_id: SecretStr | None = None
    # Activities the agent watches and tells the user about when a good window is coming
    # (activity_alerts.py); the user can also ask for one in a request. Needs a way to
    # reach the user (a chat, or NTFY_URL).
    activity_alerts: CsvList = []
    # How long before a good window the user is told, at most.
    activity_alerts_lead_hours: int = Field(24, ge=1, le=72)
    # No alert is sent between these hours (22 to 8 by default).
    activity_alerts_quiet_start: int = Field(22, ge=0, le=23)
    activity_alerts_quiet_end: int = Field(8, ge=0, le=23)

    # --- Web search (a separate model request that only sees the query) ----------------
    web_search_enabled: bool = True
    # native: the provider's own search tool (anthropic). duckduckgo (no key), searxng
    # (WEB_SEARCH_URL), brave or tavily (WEB_SEARCH_API_KEY): results fetched by the
    # agent, answer written by the model. auto: native where it exists, else duckduckgo.
    web_search_backend: Literal["auto", "native", "duckduckgo", "searxng", "brave", "tavily"] = (
        "auto"
    )
    web_search_url: str | None = None
    web_search_api_key: SecretStr | None = None
    # Empty: a small Claude model with anthropic, LLM_MODEL with the other providers.
    web_search_model: str = ""
    web_search_max_uses: int = 3
    web_search_results: int = 5

    # --- Web pages and investigations (docs/web.md) -------------------------------------
    # Opening public pages and downloading public documents (no logins). Private and
    # internal addresses are always refused.
    web_pages_enabled: bool = True
    # After a request read emails, files or other private content, the only sites it can
    # still open (a URL can carry data out) are the public services of HOME_COUNTRY
    # (tools/web_pages.py, PUBLIC_SERVICES) plus these domains, subdomains included.
    web_trusted_domains: CsvList = []
    # France's public open data (data.gouv.fr's official MCP server, no key, read-only),
    # offered when HOME_COUNTRY is FR.
    data_gouv_enabled: bool = True
    # Investigating a photo, a document, a link or a site from public registries and
    # archives (RDAP, the Wayback Machine, crt.sh, OpenStreetMap, DNS): no key needed.
    investigations_enabled: bool = False
    # The agent's own public address (https://agent.example.com), when it has one: lets
    # it put a photo the user sent online for a few minutes, for a reverse image search.
    public_url: str | None = None
    # A deploy whose optional services a warden turns on and off (deploy/hostinger.yml):
    # the folder the agent asks it in, one file per service; the warden's answer is
    # services.json next to .env. The agent also starts again when the warden changes .env.
    service_switches_dir: str | None = None

    # --- Updates of the server (self_update.py, docs/updates.md) ------------------------
    # Before a choice made in the app: ask (each release proposed in the main chats), auto
    # (installed by itself, during the day) or never (none looked for).
    self_update: Literal["ask", "auto", "never"] = "ask"
    # Set by the deploy files, not by hand: the folder where the agent asks the server's
    # root side for a release, and the file where that side says how it went. Unset: the
    # server is updated by hand, and only told about a release.
    self_update_requests: str | None = None
    self_update_status: str | None = None

    # --- Parts added from the app (server_bricks.py, docs/install.md) -------------------
    # Set by compose/deploy.yml, not by hand: the socket of root's supervisor
    # (deploy/supervisor.py) and the key the agent signs its asks with. Unset: the app says
    # how to add a container or a part of the image by hand.
    supervisor_socket: str | None = None
    supervisor_key_file: str | None = None

    # --- Remote browser the user logs into (compose/browser.yml, docs/browser.md) ------
    # Chrome's control port, on an internal network only (the browser-cdp relay); set by
    # compose/browser.yml. Empty: no remote browser tools.
    browser_cdp_host: str | None = None
    browser_cdp_port: int = 9223
    # The page, behind a login, where the user logs into sites: sent to them as a link.
    browser_public_url: str | None = None
    # The page has no login of its own: the agent is its door (browser_door.py), and the
    # link sent opens it once, for this browser (deploy/hostinger.yml sets it).
    browser_door: bool = False
    # Chrome's downloads, shared read-only with the agent (set by compose/browser.yml).
    browser_downloads_dir: str = "browser-downloads"
    # Pages seen from another country (compose/vpn.yml sets the three): the filtering
    # proxy's port that leaves through the VPN container, and that container's control
    # server with its key. Without a key: no country on browser_open.
    browser_abroad_proxy: str | None = None
    vpn_control_url: str = "http://vpn:8000"
    vpn_control_key: SecretStr | None = None
    # Sites that refuse a server's address (a shop blocking data centers): the filtering
    # proxy hands their pages to the VPN from the shared window too (compose/vpn.yml), in
    # that country (gluetun's English name), so the user's login and robot check there are
    # kept for the agent's visits. Each with its subdomains.
    browser_vpn_sites: CsvList = []
    browser_vpn_country: str | None = None
    # Sites that refuse a VPN's addresses too: the filtering proxy hands their pages to an
    # HTTP proxy whose connections leave from the user's home (compose/browser-home.yml sets
    # it, or a proxy the user runs at home), which the agent asks whether home answers.
    # Each with its subdomains.
    browser_home_sites: CsvList = []
    browser_home_proxy: str | None = None
    # The filtering proxy (host:port), where the agent wakes its home parent up once the
    # home connection answers (tools/home_exit.py); set by compose/browser.yml.
    browser_home_filter_proxy: str | None = None
    # The exit node the home connection starts with, and the small server beside browser-home
    # that lists the tailnet's exit nodes and switches it (compose/browser/home-control),
    # with the key it answers to. The folder where the filtering proxy's site lists are written
    # from the exits set in the app (browser_exits.py), and where the user's own exits file is.
    browser_home_exit_node: str = ""
    browser_home_control_url: str | None = None
    browser_home_control_key: SecretStr | None = None
    browser_sites_dir: str | None = None
    # Logins filled from the user's own passwords (password_fill.py): the Lineup app's sheet
    # offers the phone's AutoFill (Apple Passwords, 1Password, Bitwarden...) and types the
    # login into the remote page's focused field, only on the origin the user was shown.
    browser_password_fill: bool = True
    # Server-side vaults the filler (never the model) looks a login up in, by the https
    # page's address (the item's exact host by default). Off by default; keep a dedicated
    # vault with only the logins the assistant may use
    # (docs/browser.md#logins-from-a-password-vault).
    # Bitwarden or Vaultwarden: a dedicated account's personal API key and its password.
    bitwarden_enabled: bool = False
    bitwarden_url: str = "https://vault.bitwarden.com"
    bitwarden_email: str | None = None
    bitwarden_client_id: str | None = None
    bitwarden_client_secret: SecretStr | None = None
    bitwarden_password: SecretStr | None = None
    # Only the logins of this collection (its id), when the account sees more.
    bitwarden_collection: str | None = None
    # 1Password: a service account token that reads one dedicated vault (its id).
    onepassword_enabled: bool = False
    onepassword_token: SecretStr | None = None
    onepassword_vault: str | None = None

    # --- Calendar (CalDAV) -------------------------------------------------------------
    caldav_url: str | None = None
    caldav_username: str | None = None
    caldav_password: SecretStr | None = None
    # Only read these calendars (by name); empty means all of them.
    caldav_calendars: CsvList = []
    # Let the agent add events (docs/mail-calendar.md). Off: the calendar is only read.
    caldav_write: bool = False
    # The calendar new events go to, by name; empty: the one the server gives as default.
    caldav_default_calendar: str | None = None

    # --- Accounts added from the Lineup app (accounts.py, docs/accounts.md) -------------
    # The app's Accounts screen: mailboxes, calendars and contacts added, paused and removed
    # from the app, kept in DATA_DIR/accounts.json with the ones of this file. Needs the hub.
    accounts_in_app: bool = True
    # Google sign-in (Google Calendar): the OAuth client ids of a Google Cloud project. The
    # iOS client for the Apple app (no secret), the web client for the web app (with its
    # secret, Google asks for it, and PUBLIC_URL for the way back). Without a web client the
    # web app sends the user to the Apple app for it. Unset: Lineup's shared iOS client
    # (public, no secret); empty: no Google sign-in.
    google_ios_client_id: str | None = LINEUP_GOOGLE_IOS_CLIENT_ID
    google_web_client_id: str | None = None
    google_web_client_secret: SecretStr | None = None
    # Advanced: Gmail over IMAP and SMTP with the Google sign-in instead of an app password.
    # Asks for Google's restricted mail scope, which a client used by others may only ask
    # for after Google's yearly security assessment (CASA): for a server's own client.
    google_mail_oauth: bool = False
    # Microsoft sign-in (Outlook.com, Microsoft 365: mail and calendar): the application
    # (client) id of an Entra app registration with public client flows allowed. Unset:
    # Lineup's shared app; empty: no Microsoft sign-in.
    microsoft_client_id: str | None = LINEUP_MICROSOFT_CLIENT_ID
    # common: work, school and personal accounts; organizations, consumers, or a tenant id.
    microsoft_tenant: str = "common"

    # --- Contacts' birthdays (CardDAV, read-only) --------------------------------------
    # Shown as all-day events in the calendar. Username and password default to CalDAV's.
    carddav_url: str | None = None
    carddav_username: str | None = None
    carddav_password: SecretStr | None = None

    # --- Apple Reminders, Notes and Find My (iCloud's web services, docs/apple.md) -----
    # The Apple ID logged in by hand with `python -m lineup_agent.icloud_web`,
    # or from the chat (icloud_login) when PUBLIC_URL is set; only the session that login
    # leaves is kept, in DATA_DIR/icloud-web. Empty: none of these tools, and reminders
    # are made by the client app on the phone.
    icloud_apple_id: str | None = None
    # Only these Reminders lists (by name); empty means all of them.
    icloud_reminder_lists: CsvList = []
    # Where a new reminder goes without a list; empty: the list with the most open ones.
    icloud_reminders_default_list: str | None = None
    icloud_notes: bool = True
    icloud_find_my: bool = True
    # Find My's credential on the session lapses by itself and is renewed only against the
    # password: a light request (no locating) every N minutes keeps it in use. 0: none.
    icloud_find_my_keep_alive_minutes: int = Field(default=5, ge=0)

    # --- Email (IMAP; each account is read-only unless it says "write": true) ----------
    mail_accounts: list[MailAccount] = []
    # Follow-ups: after a draft that expects an answer, the agent may offer to watch it;
    # this many days after it was sent without an answer, the code asks in the chat
    # whether to draft a reminder. Needs an account with "write" and a chat channel.
    follow_ups: bool = True
    follow_up_days: int = Field(5, ge=1, le=30)
    # New mail as it arrives (docs/mail-calendar.md): one IMAP IDLE connection per account
    # whose "realtime" is on; what matters is told between these hours, the rest is left to
    # the tasks. Needs a way to reach the user (a chat or ntfy).
    mail_realtime: bool = True
    mail_realtime_from_hour: int = Field(7, ge=0, le=23)
    mail_realtime_to_hour: int = Field(22, ge=1, le=24)
    # Folder suggestions (docs/mail-calendar.md): when the user reads an email, one of their
    # own folders is proposed for it, from where that sender's emails were filed, else by
    # name, else by one small model call; nothing moves without their tap. Needs an account
    # with "write". The model for that call; empty: LLM_MODEL.
    mail_folder_suggestions: bool = True
    mail_folder_model: str = ""
    # Sending a draft on the user's tap (docs/mail-calendar.md#sending-an-email), for the
    # accounts whose "send" is on: false turns it off for all of them. At most this many
    # emails an hour, each held this many seconds after the tap so it can still be cancelled.
    mail_send: bool = True
    mail_send_per_hour: int = Field(10, ge=1, le=100)
    mail_send_undo_seconds: int = Field(10, ge=0, le=60)

    # --- Travel time from home (OpenStreetMap: Nominatim + OSRM, no key) ---------------
    travel_enabled: bool = True
    travel_margin_minutes: int = 10
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    osrm_url: str = "https://router.project-osrm.org"

    # --- GitHub (token that can read the user's repositories) --------------------------
    github_token: SecretStr | None = None
    # Let the agent list the user's repositories, read and search their files, and check
    # their dependencies for known flaws (OSV.dev). Read-only.
    github_repositories: bool = False

    # --- Notes repository (docs/tasks.md): reminders and handoff notes for coding sessions
    # A repository of notes the token can read, "owner/repo": reminders left with a coding
    # assistant, one Markdown file each. Empty: no assistant reminders.
    # ASSISTANT_REMINDERS_REPO is its former name.
    notes_repo: str | None = Field(
        None, validation_alias=AliasChoices("notes_repo", "assistant_reminders_repo")
    )
    assistant_reminders_path: str = "reminders"
    handoffs_path: str = "handoffs"
    # Let the agent leave reminders and handoff notes there and close reminders (the token
    # must be allowed to write the repository's contents). Off: the repository is only read.
    notes_write: bool = False
    # Optional, for a repository that encrypts folders with git-crypt: the key it exported
    # (git-crypt export-key), as one base64 line. Empty: MEMORY_CRYPT_KEY when the memory
    # is in the same repository.
    notes_crypt_key: SecretStr | None = None
    # The same notes as a folder of this server, the user's config sync folder that
    # Syncthing keeps the same on their computers (docs/tasks.md, "The notes folder"): read
    # and written as plain files, in place of NOTES_REPO through GitHub. NOTES_REPO and
    # GITHUB_TOKEN, when set too, still serve what lives on GitHub only (pr-watch's shared
    # snapshot). Empty: the notes come from NOTES_REPO.
    notes_dir: str | None = None
    # The folder never goes to a git host: every folder of it counts as private (where the
    # memory's notes may go). Off: only the folders its .gitattributes encrypts.
    notes_dir_private: bool = False
    # How often the hub looks for files Syncthing brought: one stat per file.
    notes_dir_poll_seconds: float = Field(5, gt=0)

    # --- Tasks the agent runs by itself (docs/tasks.md) ---------------------------------
    # They need a way to reach the user (a chat, or NTFY_URL); without one, there are none.
    # local: Markdown files in DATA_DIR/tasks. github: a folder of NOTES_REPO (the token
    # must be allowed to write its contents). off: none.
    tasks_store: Literal["local", "github", "off"] = "local"
    # Where the folder is. Empty: tasks, in DATA_DIR (local) or in a folder named after
    # the assistant (github: "Nova" keeps nova/tasks).
    tasks_path: str = ""
    tasks_poll_seconds: float = Field(60, gt=0)
    # The briefing and the recap, sent every day at that local time ("07:30"). Empty: only
    # when asked.
    morning_briefing_at: str | None = None
    evening_recap_at: str | None = None

    # --- Standing approvals (docs/standing-approvals.md) ---------------------------------
    # A few reversible writes (filing or flagging an email, ticking a reminder) the user
    # approved this many times are offered, once, to run without asking from then on; the
    # code asks in the chat. Off: every such write waits for the user's go as before.
    standing_approvals: bool = False
    standing_approvals_threshold: int = Field(3, ge=2, le=10)

    # --- The hub for the Lineup app (docs/hub.md, docs/hub-api.md) -----------------------
    # The API the Lineup app (iPhone, Mac) talks to, under /hub/v1 of PUBLIC_URL: paired
    # devices, the notes of NOTES_REPO, push notifications. Off: every /hub/v1 route is 404.
    hub_enabled: bool = False
    # Where it keeps its devices, settings and copies. Empty: DATA_DIR/hub.
    hub_dir: str = ""
    # The user's Pro/Perso rule set, until the app changes it (docs/hub-api.md §3): the
    # kinds always Pro (reminder, handoff, task, note, session...), the reminder groups that
    # are Pro, and the topics of the knowledge base's notes. By default only the reminders
    # of the group "work" are Pro; everything else is Perso.
    hub_pro_kinds: CsvList = []
    hub_pro_groups: CsvList = ["work"]
    hub_kb_pro_topics: CsvList = []
    hub_kb_perso_topics: CsvList = []
    # Two rules of the server only, off by default: a reminder that names the repository
    # folder it was written in or the computer it waits for (where:, machine:) is Pro; the
    # notes under these knowledge base roots are Pro (memory-repos, memory-folders: what
    # the coding tool remembers of a repository or a folder).
    hub_pro_reminder_fields: bool = False
    hub_kb_pro_roots: CsvList = []
    # Confidential work: an item that names one of these hosts (a link, a git remote; its
    # subdomains too), repositories (owner/name) or computers (where a note was written, is
    # for or runs) is Pro, so its text never travels in a push.
    hub_pro_hosts: CsvList = []
    hub_pro_repos: CsvList = []
    hub_pro_machines: CsvList = []
    # Push notifications: off; direct (your own APNs key, for a Lineup you build and sign
    # yourself); relay (the published app, through its publisher's relay). Unset: direct
    # when HUB_APNS_KEY is set, else relay (``push_mode``).
    hub_push: Literal["off", "direct", "relay"] | None = None
    # The app's bundle id, the APNs topic: needed for direct, optional for relay. With
    # HUB_APNS_TEAM_ID it also names the app in apple-app-site-association (lineup_links.py).
    hub_apns_bundle_id: str | None = None
    # direct: the .p8 key (its PEM text, or that text in base64 on one line), its key id
    # and your Apple team id.
    hub_apns_key: SecretStr | None = None
    hub_apns_key_id: str | None = None
    hub_apns_team_id: str | None = None
    # relay: the relay's https address; by default the published app's free relay. "off":
    # no relay, so no pushes without a key of your own.
    hub_push_relay_url: str | None = DEFAULT_PUSH_RELAY_URL
    # The host whose universal links open Lineup (docs/hub.md#universal-links). Unset: this
    # server's own PUBLIC_URL/lineup/… links, for a Lineup you build yourself. A shared link
    # host (lineup-agent.tech for the published app): https://<host>/h/<this host>/….
    lineup_link_host: str | None = None
    # Handoff notes that run by themselves on one of the user's computers: the hub signs the
    # run notes the app (or the assistant, on the user's own message) writes, with its own
    # key in HUB_DIR, for the handoff runner of claude-code-kit, which runs them once each
    # computer trusts that key. Off: no note the hub writes runs by itself.
    hub_signing: bool = False
    # The user's computers the agent may wake at home (docs/wake.md), a JSON list: a run
    # note due on one of them, or a connector that needs it (the private bridge), wakes it
    # first, and wake_device wakes it on the user's word. Empty: nothing is ever woken.
    wake_devices: list[WakeDevice] = []
    # A chat with the assistant inside the app (docs/hub-api.md §20), with the same rules
    # as WhatsApp and Telegram, which it makes optional. Needs HUB_ENABLED.
    hub_chat: bool = True
    # What the user chose at setup that needs an account, a key or a login, by the keys of
    # feature_groups.ITEMS (mail, calendar, drives...): the app lists those not connected
    # yet (GET /hub/v1/to-connect). Written by the setup; nothing else reads it.
    wanted_features: CsvList = []

    # --- Where the user is, sent by Lineup on their phone (docs/location.md) ------------
    # The last position and the latest zone crossings, kept in HUB_DIR, for get_my_location
    # and the tasks that wait for an arrival or a departure (on_zone). Needs HUB_ENABLED.
    # Off: no location route nor tool.
    location_enabled: bool = False
    # Days of positions kept for Lineup's history and get_my_location_history, until the
    # app changes it; 0 keeps the last position only.
    location_history_days: int = Field(3, ge=0, le=366)
    # A phone with Lineup's regular tracking on that tells the hub nothing for this many hours
    # is said lost, once, in the main chats with its last position, until the app changes it;
    # 0 never. Not during LOCATION_QUIET_START to LOCATION_QUIET_END (hours of the day).
    location_lost_phone_hours: int = Field(6, ge=0, le=72)
    location_quiet_start: int = Field(22, ge=0, le=23)
    location_quiet_end: int = Field(8, ge=0, le=23)
    # The home zone's name (around HOME_LATITUDE/HOME_LONGITUDE). Empty: "Home" in LANGUAGE.
    location_home_name: str = ""
    # More places to watch, JSON: [{"name":"Office","latitude":0.0,"longitude":0.0,
    # "radius_m":300}]. Home and the wind and surf spots in season are zones already.
    location_zones: list[LocationZone] = []
    # Name a position outside the zones (street, neighbourhood, town) with the Nominatim
    # server of NOMINATIM_URL: each such lookup sends that position to it. Off: the
    # assistant says how far from home and gives a map link.
    location_place_names: bool = False
    # The User-Agent sent to that server; OpenStreetMap's public one asks for one that
    # identifies your install (an app name and a contact). Empty: a generic one.
    nominatim_user_agent: str = ""

    # --- Coding sessions in the Lineup app (docs/sessions.md) ---------------------------
    # The Claude Code sessions of your computers (and of the coder), sent by the session
    # uploader (clients/session_upload) and read, searched and followed in the app.
    # Needs HUB_ENABLED.
    hub_sessions: bool = False

    # --- Dev activity in the Lineup app (docs/dev-activity.md) -------------------------
    # PRs, review requests, CI runs and issues, from the pr-watch folder of NOTES_REPO (the
    # pr-watch skill of claude-code-kit) and from GitHub with GITHUB_TOKEN. Needs the hub.
    hub_dev: bool = False
    # Lets the app approve, merge and rerun on GitHub, with GITHUB_TOKEN.
    hub_github_actions: bool = False
    # How often the server pulls GitHub itself (PRs, review requests, issues, runs); 0
    # leaves GitHub to the computers' pr-watch.
    hub_github_poll_seconds: int = 180
    # How often a PR, or a repo's runs, is read again anyway while its repo's webhook
    # speaks: the safety net for a delivery missed or failed.
    hub_github_resync_seconds: int = 1800
    # GitHub's webhook signature secret (POST /hub/v1/github/webhook); empty: the route
    # answers 404.
    hub_webhook_secret: SecretStr | None = None
    # The followed repositories' sign-in from the app (OAuth's device flow): the client id
    # of a GitHub App or OAuth app with device flow on (github.com), of a GitLab application
    # (gitlab.com), and "host=client_id" pairs, comma-separated, for GitHub Enterprise and
    # self-managed GitLab. A client id is not a secret. Empty: the app asks for a token.
    github_oauth_client_id: str | None = None
    gitlab_oauth_client_id: str | None = None
    dev_oauth_clients: str | None = None
    # Self-managed code hosts on the user's own network: "host" or "host:port" entries,
    # comma-separated. Only these may resolve to a private address (for an account the user
    # put on their local network), and only these may use a port besides 443 and 8443.
    dev_local_hosts: str | None = None
    # How often the server reads GitLab and Azure DevOps (with a token) for the followed
    # repositories; 0 turns it off.
    dev_provider_poll_seconds: int = 300

    # --- Guides: workouts, recipes, step-by-step guides (docs/guides.md) ---------------
    # Written by the assistant, followed in the Lineup app (HUB_ENABLED) with timers, and
    # the workout sessions logged there. Off: no guide tool and no guide route.
    guides_enabled: bool = False
    # Where they are kept (guides, logs, their images). Empty: DATA_DIR/guides.
    guides_dir: str = ""

    # --- Goals and the activity view (docs/goals.md) --------------------------------------
    # A few long-term goals (sessions, steps, a weight...) over a week, a month or a year,
    # measured against the sessions, activity, measures and meals already read. Off: no goal
    # tool or route.
    goals_enabled: bool = False
    # Where they are kept. Empty: DATA_DIR/goals.
    goals_dir: str = ""

    # --- Apple Health (docs/apple-health.md) ------------------------------------------------
    # What the Lineup app on an iPhone or iPad reads from Apple Health, type by type as the
    # user allows it, sent to this server only and merged with Withings in the health tools.
    # Needs HUB_ENABLED. Off: the routes answer 404 and the app offers nothing.
    apple_health_enabled: bool = False
    # --- Projects (docs/projects.md) ------------------------------------------------------
    # Long tasks planned in dated steps (holidays, a route, a move): the assistant drafts
    # them, the user validates, each step becomes a reminder. Goals show there as measured
    # projects. Off: no project tool or route.
    projects_enabled: bool = False
    # Where the plans are kept. Empty: DATA_DIR/projects.
    projects_dir: str = ""

    # --- The food journal (docs/meals.md) -------------------------------------------------
    # Meals noted in Lineup (a photo, a few words), estimated by the model, with the day's
    # totals against the targets and a word on its balance. Off: no meal tool or route.
    meals_enabled: bool = False
    # Where they are kept (meals, photos, advice). Empty: DATA_DIR/meals.
    meals_dir: str = ""
    # The day's targets, low and high: protein in grams, energy in kcal.
    meals_protein_target_g: Annotated[list[int], NoDecode] = [60, 100]
    meals_kcal_target: Annotated[list[int], NoDecode] = [2000, 2500]
    # The user's goal in their own words ("build muscle", "eat more vegetables"), given to
    # the model with each estimate and advice. Empty: none.
    meals_goal: str = ""
    # Each meal noted or changed in the app is estimated right away, and each day gets its
    # advice; off, only the assistant estimates them, in a chat.
    meals_auto_estimate: bool = True
    # The model of those estimates. Empty: LLM_MODEL. It must read pictures for photos.
    meals_estimate_model: str = ""

    # --- Watches: searches and prices followed across sites (docs/watches.md) ----------
    # A search (a flat, an object, a car, a trip, a hotel) or a price followed on the sites
    # named or any site, told only when something changes. Off: no watch tool or route.
    watches_enabled: bool = False
    # The model that reads a page the code can't (no tool, one page). Empty: LLM_MODEL.
    watches_model: str = ""
    # Calls a watch may spend (a web search, the model reading a page), per run and per
    # calendar month: its cost cap. Sites read by the code alone (an API, a feed, a
    # product page's data) spend none.
    watches_calls_per_run: int = 8
    watches_calls_per_month: int = 200
    # Hours (local, 0-23) when the runs' messages wait: they are sent once it ends.
    watches_quiet_start: int = 22
    watches_quiet_end: int = 8
    # eBay's Browse API, with an application's keys (developer.ebay.com). Empty: eBay is
    # read through a web search restricted to it. The marketplace (EBAY_FR, EBAY_US...):
    # empty follows HOME_COUNTRY.
    watches_ebay_client_id: str = ""
    watches_ebay_client_secret: SecretStr | None = None
    watches_ebay_marketplace: str = ""
    # The private bridge's MCP_SERVERS name (docs/private-bridge.md): the sites that refuse
    # servers are read in the browser on your computer. Empty: they show "needs your
    # computer".
    watches_computer: str = ""

    # --- Health: Withings scale (weigh-ins, read-only; docs/health.md) -----------------
    withings_client_id: str | None = None
    withings_client_secret: SecretStr | None = None
    withings_refresh_token: SecretStr | None = None
    # withings_login: a link to connect Withings again from the phone, which brings the
    # user back to PUBLIC_URL/v1/withings/callback (registered in the Withings app).
    withings_login_link: bool = False

    # --- Parcels the agent notes when it reads a shipping email (needs MAIL_ACCOUNTS) ---
    deliveries_enabled: bool = True

    # --- Connectors: remote MCP servers (a bank, a hosting provider...), JSON list ------
    mcp_servers: list[McpServer] = []

    # --- The user's servers at a hosting provider (docs/hosting.md) --------------------
    # The provider and an API token made in its console. Empty: no tool. For a provider
    # that is not listed but has an MCP server, see MCP_SERVERS above.
    hosting_provider: Literal["", "hostinger", "hetzner"] = ""
    hosting_api_token: SecretStr | None = None

    # --- Investments, read-only: Trade Republic first (docs/investments.md) -------------
    # Through pytr (the "investments" extra) and Trade Republic's private web API:
    # unofficial, it may break at any update. The login's phone number (international,
    # +49...) and 4-digit PIN, sent to Trade Republic only; each login is confirmed in its
    # app. Empty: no investment tools.
    trade_republic_phone: SecretStr | None = None
    trade_republic_pin: SecretStr | None = None
    # A Fernet key that keeps the session, encrypted, in DATA_DIR/trade-republic.session
    # across restarts; empty, each restart needs a new login.
    trade_republic_session_key: SecretStr | None = None
    # awswaf: solve Trade Republic's firewall challenge before the login, if it blocks it.
    trade_republic_waf: Literal["off", "awswaf"] = "off"

    # --- Startup reviews: an analyst run over a deal's documents (docs/startup-reviews.md)
    # review_startup and compare_startups: a verdict and a PDF memo in the chat. Needs the
    # documents extra (PDFs), and the Claude subscription or Anthropic's API (web search).
    startup_reviews_enabled: bool = False
    # Empty: SUBSCRIPTION_MODEL on the subscription, else LLM_MODEL.
    startup_review_model: str = ""
    # The platform the user invests through (a club, a crowdfunding site), as they call
    # it, and its sites: only pages of those among the sites the user is logged into, and
    # their downloads, go with a review (besides the files the user sent).
    startup_review_platform: str = ""
    startup_review_sites: CsvList = []
    startup_review_max_searches: int = Field(25, ge=1, le=100)
    startup_review_max_fetches: int = Field(20, ge=0, le=100)

    # --- Documents, PDFs and pictures (docs/documents.md) ------------------------------
    # The files of the conversation listed and opened, PDFs written, forms filled, pages
    # copied, drawings rendered. Nothing leaves the machine. What needs the "documents"
    # extra is simply absent without it.
    documents_enabled: bool = True
    # auto: US Letter where it is the usual paper (from HOME_COUNTRY), else A4.
    paper_size: Literal["auto", "a4", "letter"] = "auto"
    # A folder with the fonts to write PDFs and drawings in (a Regular and a Bold .ttf or
    # .otf of one family). Empty: DejaVu Sans, which the Docker image installs.
    pdf_font_dir: str | None = None
    # Photos of gym and home exercises from a public-domain bank on GitHub.
    exercise_photos_enabled: bool = False
    # Calculations and charts run as Python in the model provider's sandbox, billed there.
    # Anthropic only (it needs a code execution tool and a Files API).
    code_execution_enabled: bool = False
    # Empty: LLM_MODEL.
    code_execution_model: str = ""

    # --- Pictures and videos made by an AI model, billed by its provider ---------------
    # Google (AI Studio key): Gemini's image model and Veo.
    generation_gemini_api_key: SecretStr | None = None
    generation_gemini_image_model: str = "gemini-2.5-flash-image"
    generation_gemini_video_model: str = "veo-3.1-lite-generate-001"
    # OpenAI (gpt-image, Sora), or with GENERATION_OPENAI_BASE_URL any server that speaks
    # OpenAI's images API (a local one needs no key). A model set to "off": none of that
    # kind, e.g. GENERATION_OPENAI_VIDEO_MODEL=off for a server that only makes pictures.
    generation_openai_api_key: SecretStr | None = None
    generation_openai_base_url: str | None = None
    generation_openai_image_model: str = "gpt-image-2"
    generation_openai_video_model: str = "sora-2"
    # The provider used when the model names none; the first one configured when empty.
    generation_default_provider: Literal["", "gemini", "openai"] = ""
    # Most of each a single request may make.
    generation_max_images: int = Field(6, ge=0)
    generation_max_videos: int = Field(2, ge=0)

    # --- Lineup, the hub's web app (docs/lineup-web.md) ---------------------------------
    # The folder of its build (`npm run build` in web/lineup), served at /lineup/. The image
    # builds it there; missing, /lineup/ answers 404.
    lineup_web_dir: str = "web/lineup/dist"

    # --- Plugins: code of your own loaded at startup (docs/plugins.md) -----------------
    # Python modules with a setup(ctx), comma-separated; plus every module and package of
    # PLUGINS_DIR, and every installed package's lineup_agent.plugins entry point.
    plugins: CsvList = []
    plugins_dir: str | None = None

    # --- What the agent keeps on disk --------------------------------------------------
    # Where the agent keeps what must survive a restart (the journal, a connector's rotated
    # login); a volume in Docker.
    data_dir: str = "data"
    # The journal: one line per request (what was asked, the tools called, the reply) in
    # DATA_DIR/journal, one file per day, removed after this many days. 0: no journal.
    journal_keep_days: int = Field(365, ge=0)
    # Files sent in a chat or made by the agent, kept in DATA_DIR/files for this many
    # days, so they survive a restart and can be used again later. 0: memory only.
    files_keep_days: int = Field(30, ge=0)

    # --- Memory: facts about the user and how-tos that worked (docs/memory.md) ---------
    # local: Markdown files in DATA_DIR. github: paths of a repository (MEMORY_REPO, with
    # GITHUB_TOKEN allowed to write its contents), editable from any computer. off: none.
    memory_store: Literal["local", "github", "off"] = "local"
    # "owner/repo", for MEMORY_STORE=github.
    memory_repo: str | None = None
    # Where the two files are. Empty: memory.md and procedures.md, in DATA_DIR (local) or
    # in a folder named after the assistant (github: "Nova" keeps nova/memory.md).
    memory_path: str = ""
    procedures_path: str = ""
    # Optional, for a repository that encrypts that folder with git-crypt: the key it
    # exported (git-crypt export-key), as one base64 line.
    memory_crypt_key: SecretStr | None = None
    # MEMORY_STORE=github: the folder where a copy of the two files is kept, in step with
    # each read and write, used while GitHub can't be reached. Empty: DATA_DIR/memory-copy.
    memory_copy_dir: str = ""
    # The memory and the procedures again, one note per fact or how-to, for the knowledge
    # base's map (tools/memory_notes.py, docs/memory-notes.md): in the notes kept on this
    # server (KB_STORE_DIR), else in the notes repository (NOTES_REPO), there only in a
    # folder the repository encrypts.
    memory_notes: bool = False
    # Their folder. Empty: "assistant/facts" on this server, "<assistant>/facts"
    # ("nova/facts") in a notes repository. kb names a root after its last folder: keep it
    # "facts" for the map to show the assistant.
    memory_notes_path: str = ""
    # The small model that gives each note its subject topics, cached by fact. Empty:
    # SUBSCRIPTION_MODEL, else LLM_MODEL.
    memory_notes_topics_model: str = ""

    # --- Knowledge base (the kb container of compose/kb.yml, docs/knowledge.md) --------
    kb_url: str | None = None
    # Empty: the one in KB_STORE_DIR, made at the first start, which kb reads there too.
    kb_token: SecretStr | None = None
    # The volume the agent shares with kb (compose/kb.yml sets it): the notes kept on this
    # server (kb_store.py) and kb's token.
    kb_store_dir: str = ""
    # A notes repository kb indexes instead of the notes on this server (owner/repo or a
    # git URL); the store is then left as it is.
    kb_repo: str | None = None

    # --- File drives through an rclone sidecar (compose/drive.yml, docs/drives.md) -----
    # Where the sidecar's API is (set by compose/drive.yml) and the password both share.
    # Tools exist once the URL, the password and at least one drive are set.
    drive_url: str | None = None
    drive_user: str = "agent"
    drive_password: SecretStr | None = None
    # The drives, a JSON list: name, remote, and optionally label, backend, read_only,
    # content.
    drives: list[Drive] = []
    # How old the index of file names may get before it is rebuilt.
    drive_index_hours: float = Field(24, gt=0)
    # Copies of what the agent deletes, in DATA_DIR/drive-trash: how long they are kept,
    # the biggest item copied and the most the trash may hold. Beyond that, a deletion
    # waits for the user to accept it without a copy.
    drive_trash_days: float = Field(30, gt=0)
    drive_trash_max_item_mb: int = Field(1024, ge=0)
    drive_trash_max_total_mb: int = Field(5120, ge=0)
    # Index the text inside the files (PDF, office, text) for search by content.
    drive_content: bool = True
    # Scanned PDFs: "model" has the model read them (a few per hour, each a paid request;
    # needs a provider that takes PDFs, anthropic today), "off" lists them by name only.
    drive_ocr: Literal["off", "model"] = "off"
    # Empty: a small Claude model with anthropic.
    drive_ocr_model: str = ""

    # --- Coding jobs handed to a subagent that works on its own (docs/jobs.md) ----------
    # For people who code; off by default. Who runs them: "claude_code", Claude Code in
    # the coder container (compose/coder.yml) on the user's Claude subscription, or
    # "managed", an Anthropic Managed Agents session billed to the API (it needs
    # LLM_PROVIDER=anthropic and its key). Reports reach the user as the agent's other
    # reports do (NTFY_URL, a chat): without a way to reach them there are no jobs.
    jobs_runner: Literal["off", "claude_code", "managed"] = "off"
    # claude_code: who codes in the coder container. "claude", Claude Code on a Claude plan
    # (CLAUDE_CODE_OAUTH_TOKEN); "codex", Codex on a ChatGPT plan (signed in once with a
    # device code, the login kept in the coder's volume) or on JOBS_OPENAI_API_KEY. Also
    # read by compose/coder.yml, which hands it to the coder.
    jobs_engine: Literal["claude", "codex"] = "claude"
    # claude_code: where the coder container is (set by compose/coder.yml) and the secret
    # both share.
    coder_url: str | None = None
    coder_token: SecretStr | None = None
    # managed: the agent, the environment and the vault scripts/jobs_setup.py creates.
    jobs_agent_id: str | None = None
    jobs_environment_id: str | None = None
    jobs_vault_id: str | None = None
    # GitHub token with contents and pull-requests write on the repositories the coder may
    # work on, and nothing else: its scope is what a job can touch. claude_code: the coder
    # container holds it. managed: the session mounts the repository with it.
    jobs_github_token: SecretStr | None = None
    # managed: hard cap on what one job may spend, at list prices, and how many times the
    # grader may send the coder back to its pull request.
    jobs_budget_usd: float = Field(10, gt=0)
    jobs_max_iterations: int = Field(5, ge=1)
    jobs_workspace: str = "default"
    # The git identity of the coder's commits (yours, on GitHub).
    jobs_git_name: str | None = None
    jobs_git_email: str | None = None
    # claude_code: the coder's model, chosen by the agent per job from the request's
    # complexity. managed: the model in agents/coder.md applies. With JOBS_ENGINE=codex a
    # Claude model left here means Codex's own default for the plan.
    jobs_model_simple: str = "claude-sonnet-5-5"
    jobs_model_normal: str = "claude-opus-5-5"
    jobs_model_complex: str = "claude-fable-5-1"
    # A job's progress lines while it runs; off, only its report when it ends and its
    # questions when it waits for the user.
    jobs_progress_updates: bool = False
    # claude_code: every Claude Code session of the coder is listed and can be answered
    # through the agent (the ones you open through Remote Control too). With the watch
    # on, you are told when one finished its work or asks something, and when a restart
    # of the container cut sessions; false keeps the tools and turns the news off.
    coder_sessions_watch: bool = True
    coder_sessions_poll_seconds: int = Field(60, ge=10)

    # --- Nightly review of the agent's own requests (docs/review.md) --------------------
    # Off by default. Your OWN copy of this repository ("owner/repo", one the jobs' token
    # can push to): each night, once REVIEW_AT (local time, HH:MM) has passed, a coding
    # job reads the day before's journal (your conversations) and opens a pull request
    # there when something is worth fixing. Needs the coding jobs and the journal.
    review_repo: str | None = None
    review_at: time = time(5, 30)
    # The journal only goes to a repository GitHub says is private, unless this is true.
    review_allow_public: bool = False
    # Optional: the notes repository your knowledge base indexes ("owner/repo",
    # GITHUB_TOKEN allowed to write its contents) and its folder; the review's lessons
    # are curated into notes there. Needs the "curation" extra. Empty: not curated.
    review_lessons_repo: str | None = None
    review_lessons_path: str = "knowledge"

    # --- Night dreams (docs/dreams.md) --------------------------------------------------
    # Off by default. Each night after DREAMS_AT (local time), two model calls without
    # tools: a deep sleep that keeps the day before's gist and facts worth remembering,
    # then a dream on it. The morning briefing tells it; one no briefing took by
    # DREAMS_TELL_BY goes as a short message of its own. Needs the journal and a chat or
    # NTFY_URL.
    dreams_enabled: bool = False
    dreams_at: time = time(4, 45)
    dreams_tell_by: time = time(10, 0)
    # Empty: the agent's own model (SUBSCRIPTION_MODEL on the subscription, else LLM_MODEL).
    dreams_model: str = ""
    # One night in this many also reads two older days of the journal. 0: never.
    dreams_far_every: int = Field(3, ge=0)
    # Topics the night never brings up, beside health and body measurements.
    dreams_leave_out: CsvList = []
    # Optional: the notes repository ("owner/repo", read with GITHUB_TOKEN) and its folder,
    # whose notes of the last days the dream reads. Empty: none.
    dreams_notes_repo: str | None = None
    dreams_notes_path: str = "knowledge"

    # --- Foresight (docs/foresight.md) ---------------------------------------------------
    # Off by default; needs the night dreams. After the dream, by the same model: the
    # day's guesses are checked against its journal, the next day's are made (told only
    # once they prove right), an idea is proposed some nights, and once a week a portrait
    # of the user is rewritten, which every request reads only after they adopt it.
    foresight_enabled: bool = False

    # --- Push notifications (ntfy, optional) -------------------------------------------
    # Full topic URL, e.g. https://ntfy.sh/some-long-random-topic or a self-hosted server.
    ntfy_url: str | None = None
    ntfy_token: SecretStr | None = None

    # --- Chat channels: talk to the agent in a messaging app (docs/chat.md) ------------
    # WhatsApp, through a WAHA gateway (compose/waha.yml) linked to the user's number: the
    # conversation is their "Message yourself" chat. Off without WAHA_URL, WAHA_API_KEY
    # and WHATSAPP_CHAT_ID.
    waha_url: str | None = None
    waha_api_key: SecretStr | None = None
    waha_session: str = "default"
    # Optional: a number of the agent's own, linked to this session, so that its messages
    # ring on the user's phone. URL and key default to WAHA_URL and WAHA_API_KEY; the
    # WAHA_* session then only reads WHATSAPP_READABLE_CHATS.
    agent_waha_url: str | None = None
    agent_waha_api_key: SecretStr | None = None
    agent_waha_session: str | None = None
    # The chat with the user, the only one polled: their own number as <digits>@c.us
    # (their own chat, or their side of the agent's chat when it has its own number).
    whatsapp_chat_id: str | None = None
    # What the agent's messages start with, which tells them from the user's in their own
    # chat.
    whatsapp_marker: str = "🤖"
    whatsapp_poll_seconds: float = 5
    # Groups and communities of the user's account the agent may read on request, by id
    # (...@g.us); a community's id brings its groups. Empty: it reads no other chat.
    whatsapp_readable_chats: CsvList = []
    # Telegram, through a bot of the user's own (@BotFather gives its token). Only the
    # private chats listed here reach the agent, by their numeric id; each is a
    # conversation of its own. Off without both.
    telegram_bot_token: SecretStr | None = None
    telegram_chat_ids: Annotated[list[int], NoDecode] = []
    # Another server speaking the Bot API (a self-hosted telegram-bot-api).
    telegram_api_url: str = "https://api.telegram.org"
    # A one-tap answer waits this long, so a wrong tap can be changed or taken back.
    chat_vote_grace_seconds: float = 5
    # Where what the agent says by itself (task reports, alerts) and the code's own
    # questions go (main_channels.py): channel ids among lineup, whatsapp and telegram,
    # comma-separated, or both (whatsapp,lineup) or all. A question asked in several is
    # answered once, in whichever comes first. Empty: the first chat set up. The app's
    # choice (HUB_DIR/main-channels.json) wins over it.
    main_channels: str = ""
    # Voice messages, transcribed on this machine by a faster-whisper model (tiny, base,
    # small, medium...), downloaded once to DATA_DIR/whisper. Needs the "voice" extra.
    # Empty: a voice message gets a line asking to write instead.
    whisper_model: str = ""
    # Languages the user speaks in them; the likeliest is picked for each message. Empty:
    # LANGUAGE alone.
    whisper_languages: CsvList = []
    # A voice message is answered by a voice note, spoken by ElevenLabs (text-to-speech
    # REST API, elevenlabs.io): the short spoken part aloud, the rest in writing. Empty:
    # answered in writing. Needs WHISPER_MODEL, to understand the voice message first.
    elevenlabs_api_key: SecretStr | None = None
    # A premade voice by default ("Sarah", English); a voice of your own made with Voice
    # Design sounds native in your language.
    elevenlabs_voice_id: str = DEFAULT_VOICE_ID
    # eleven_flash_v2_5: multilingual, half the credits; eleven_multilingual_v2 sounds
    # more natural.
    elevenlabs_model: str = DEFAULT_MODEL
    # A spoken part longer than this goes in writing, sparing the plan's characters.
    elevenlabs_max_chars: int = 400

    @property
    def whatsapp_own_number(self) -> bool:
        return bool(self.agent_waha_session)

    @property
    def chat_waha(self) -> tuple[str, str, str] | None:
        """The WAHA session the chat with the user goes through: URL, key, session."""
        if self.whatsapp_own_number:
            url = self.agent_waha_url or self.waha_url
            key = self.agent_waha_api_key or self.waha_api_key
            session = self.agent_waha_session
        else:
            url, key, session = self.waha_url, self.waha_api_key, self.waha_session
        if not (url and key and session):
            return None
        return url, key.get_secret_value(), session

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.chat_waha and self.whatsapp_chat_id)

    @property
    def whatsapp_reading_enabled(self) -> bool:
        """Other chats are read on the user's own account, never the agent's."""
        return bool(self.waha_url and self.waha_api_key and self.whatsapp_readable_chats)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_ids)

    @property
    def app_chat_enabled(self) -> bool:
        """The chat inside the Lineup app (hub_chat.py)."""
        return self.hub_enabled and self.hub_chat

    @property
    def chat_enabled(self) -> bool:
        return self.whatsapp_enabled or self.telegram_enabled or self.app_chat_enabled

    @field_validator(
        "ha_exposed_domains",
        "ha_sensitive_domains",
        "ha_entity_denylist",
        "caldav_calendars",
        "icloud_reminder_lists",
        "brief_sections",
        "outdoor_activities",
        "live_wind_sources",
        "activity_alerts",
        "web_trusted_domains",
        "whatsapp_readable_chats",
        "telegram_chat_ids",
        "whisper_languages",
        "subscription_displays",
        "hub_pro_kinds",
        "hub_pro_groups",
        "hub_kb_pro_topics",
        "hub_kb_perso_topics",
        "hub_kb_pro_roots",
        "hub_pro_hosts",
        "hub_pro_repos",
        "hub_pro_machines",
        "wanted_features",
        "meals_protein_target_g",
        "meals_kcal_target",
        "router_presence_devices",
        "dreams_leave_out",
        "startup_review_sites",
        "browser_vpn_sites",
        "browser_home_sites",
        "plugins",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("main_channels")
    @classmethod
    def _known_main_channels(cls, value: str) -> str:
        parse_main_channels(value)
        return value.strip()

    @field_validator("meals_protein_target_g", "meals_kcal_target")
    @classmethod
    def _a_band(cls, value: list[int]) -> list[int]:
        if len(value) != 2 or not 0 <= value[0] <= value[1]:
            raise ValueError("two numbers, low then high, such as 60,100")
        return value

    @property
    def hub_path(self) -> str:
        """Where the hub keeps its files: HUB_DIR, else DATA_DIR/hub."""
        return self.hub_dir or str(Path(self.data_dir) / "hub")

    @property
    def guides_path(self) -> str:
        """Where the guides are kept: GUIDES_DIR, else DATA_DIR/guides."""
        return self.guides_dir or str(Path(self.data_dir) / "guides")

    @property
    def goals_path(self) -> str:
        """Where the goals are kept: GOALS_DIR, else DATA_DIR/goals."""
        return self.goals_dir or str(Path(self.data_dir) / "goals")

    @property
    def projects_path(self) -> str:
        """Where the plans are kept: PROJECTS_DIR, else DATA_DIR/projects."""
        return self.projects_dir or str(Path(self.data_dir) / "projects")

    @property
    def meals_path(self) -> str:
        """Where the food journal is kept: MEALS_DIR, else DATA_DIR/meals."""
        return self.meals_dir or str(Path(self.data_dir) / "meals")

    @field_validator("brief_sections")
    @classmethod
    def _known_sections(cls, value: list[str]) -> list[str]:
        unknown = [s for s in value if s not in BRIEF_SECTIONS]
        if unknown:
            raise ValueError(f"unknown sections {unknown}; known: {', '.join(BRIEF_SECTIONS)}")
        return value

    @field_validator("live_wind_sources")
    @classmethod
    def _known_live_sources(cls, value: list[str]) -> list[str]:
        value = [v.lower() for v in value]
        unknown = [v for v in value if v not in LIVE_WIND_SOURCES]
        if unknown:
            raise ValueError(f"unknown sources {unknown}; known: {', '.join(LIVE_WIND_SOURCES)}")
        return value

    @field_validator("outdoor_activities", "activity_alerts")
    @classmethod
    def _known_activities(cls, value: list[str]) -> list[str]:
        return [activity.key for activity in resolve(value)]

    @field_validator("agent_api_token")
    @classmethod
    def _not_the_placeholder(cls, value: SecretStr) -> SecretStr:
        if value.get_secret_value() in {"", "change-me"}:
            raise ValueError("set AGENT_API_TOKEN to a random value (see .env.example)")
        return value

    @field_validator("ha_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("mcp_servers")
    @classmethod
    def _distinct_connectors(cls, value: list[McpServer]) -> list[McpServer]:
        names = [server.name for server in value]
        if len(set(names)) != len(names):
            raise ValueError("two MCP_SERVERS entries share a name")
        return value

    @field_validator("wake_devices")
    @classmethod
    def _distinct_wake_devices(cls, value: list[WakeDevice]) -> list[WakeDevice]:
        for key in ("name", "machine_name"):
            names = [getattr(device, key) for device in value]
            if len(set(names)) != len(names):
                raise ValueError(f"two WAKE_DEVICES entries share a {key.replace('_', ' ')}")
        return value

    @field_validator("drives")
    @classmethod
    def _distinct_drives(cls, value: list[Drive]) -> list[Drive]:
        names = [drive.name for drive in value]
        if len(set(names)) != len(names):
            raise ValueError("two DRIVES entries share a name")
        return value

    @property
    def jobs_enabled(self) -> bool:
        """Whether a runner of coding jobs is set up (main also wants a way to report)."""
        if self.jobs_runner == "claude_code":
            return bool(self.coder_url and self.coder_token)
        if self.jobs_runner == "managed":
            # Managed Agents is Anthropic's API: no other provider can run it.
            return bool(
                self.llm_provider == ANTHROPIC
                and self.llm_api_key
                and self.jobs_agent_id
                and self.jobs_environment_id
                and self.jobs_github_token
            )
        return False

    @field_validator("review_repo", "review_lessons_repo", "dreams_notes_repo")
    @classmethod
    def _owner_and_name(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value is not None and (value.count("/") != 1 or value.startswith(("http", "/"))):
            raise ValueError('a repository is written "owner/repo"')
        return value

    @property
    def drives_enabled(self) -> bool:
        return bool(self.drives and self.drive_url and self.drive_password)

    @property
    def subscription_enabled(self) -> bool:
        return self.engine == "subscription" and self.claude_code_oauth_token is not None

    @property
    def chatgpt_enabled(self) -> bool:
        return self.engine == CHATGPT_ENGINE

    @property
    def plan_enabled(self) -> bool:
        """A plan answers instead of the API: Claude's or ChatGPT's."""
        return self.subscription_enabled or self.chatgpt_enabled

    @property
    def drive_ocr_enabled(self) -> bool:
        """Scans are only read where the provider takes a PDF as a document; elsewhere
        DRIVE_OCR=model falls back to the text layers alone (main logs it)."""
        return self.drive_ocr == "model" and self.llm_provider in DOCUMENT_PROVIDERS

    @field_validator("llm_provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        value = value.strip().casefold()
        if value not in PROVIDERS:
            raise ValueError(f"unknown provider; available: {', '.join(PROVIDERS)}")
        return value

    @model_validator(mode="after")
    def _model_is_usable(self) -> "Settings":
        if self.engine == "subscription":
            # Checked first: with it, Claude needs no API key.
            if self.llm_provider != ANTHROPIC:
                raise ValueError(
                    "ENGINE=subscription is Claude on a Claude plan: it needs "
                    f"LLM_PROVIDER=anthropic, not {self.llm_provider}"
                )
            if self.claude_code_oauth_token is None:
                raise ValueError(
                    "ENGINE=subscription needs CLAUDE_CODE_OAUTH_TOKEN (run `claude setup-token`)"
                )
        elif self.engine == CHATGPT_ENGINE:
            # Checked first too: with it, OpenAI needs no API key.
            if self.llm_provider != "openai":
                raise ValueError(
                    "ENGINE=chatgpt-subscription is Codex on a ChatGPT plan: it needs "
                    f"LLM_PROVIDER=openai, not {self.llm_provider}"
                )
        elif needs_key(self.llm_provider) and self.llm_api_key is None:
            raise ValueError(f"LLM_PROVIDER={self.llm_provider} needs LLM_API_KEY")
        if self.engine != "api":
            unknown = set(self.subscription_displays) - {"voice", "notification", "chat"}
            if unknown:
                raise ValueError(
                    f"SUBSCRIPTION_DISPLAYS: unknown {sorted(unknown)}; known: voice, "
                    "notification, chat"
                )
        if self.llm_provider == CUSTOM and not self.llm_base_url:
            raise ValueError("LLM_PROVIDER=openai-compatible needs LLM_BASE_URL")
        # On a ChatGPT plan alone, no model is needed: Codex picks the plan's own default.
        plan_alone = self.engine == CHATGPT_ENGINE and self.llm_api_key is None
        if not self.llm_model and not plan_alone:
            if self.llm_provider != ANTHROPIC:
                raise ValueError(f"set LLM_MODEL to a model of {self.llm_provider}")
            self.llm_model = DEFAULT_ANTHROPIC_MODEL
        if not self.android_tv_navigator_model:
            self.android_tv_navigator_model = (
                DEFAULT_ANTHROPIC_SEARCH_MODEL if self.llm_provider == ANTHROPIC else self.llm_model
            )
        if not self.drive_ocr_model:
            self.drive_ocr_model = (
                DEFAULT_ANTHROPIC_SEARCH_MODEL if self.llm_provider == ANTHROPIC else self.llm_model
            )
        if not self.sentinel_describe_model:
            self.sentinel_describe_model = self.drive_ocr_model
        return self

    @field_validator("morning_briefing_at", "evening_recap_at")
    @classmethod
    def _a_time_of_day(cls, value: str | None) -> str | None:
        if value is None:
            return None
        hours, sep, minutes = value.strip().partition(":")
        if not (sep and hours.isdigit() and minutes.isdigit() and len(minutes) == 2):
            raise ValueError('a time of day is "HH:MM", e.g. 07:30')
        if int(hours) > 23 or int(minutes) > 59:
            raise ValueError('a time of day is "HH:MM", e.g. 07:30')
        return f"{int(hours):02d}:{minutes}"

    @property
    def car_enabled(self) -> bool:
        return bool(self.car_provider and self.car_vin and self.car_refresh_token)

    @property
    def router_enabled(self) -> bool:
        return bool(self.router_provider and self.router_password)

    @model_validator(mode="after")
    def _hosting_is_usable(self) -> "Settings":
        if self.hosting_provider and self.hosting_api_token is None:
            raise ValueError(f"HOSTING_PROVIDER={self.hosting_provider} needs HOSTING_API_TOKEN")
        return self

    @model_validator(mode="after")
    def _tasks_are_usable(self) -> "Settings":
        if self.tasks_store == "github" and not self.notes_on:
            raise ValueError("TASKS_STORE=github needs NOTES_DIR, or GITHUB_TOKEN and NOTES_REPO")
        return self

    @property
    def notes_on(self) -> bool:
        """The notes can be read: from NOTES_DIR, or from NOTES_REPO through GitHub."""
        return bool(self.notes_dir or (self.github_token and self.notes_repo))

    @property
    def push_relay_url(self) -> str | None:
        """HUB_PUSH_RELAY_URL, or None when it is turned off."""
        url = (self.hub_push_relay_url or "").strip()
        return None if url.lower() in {"", "off", "none", "false"} else url

    @property
    def push_mode(self) -> Literal["off", "direct", "relay"]:
        """How pushes leave: HUB_PUSH when set; unset, your own APNs key when HUB_APNS_KEY
        is there, else the relay unless HUB_PUSH_RELAY_URL is off."""
        if self.hub_push is not None:
            return self.hub_push
        if self.hub_apns_key is not None:
            return "direct"
        return "relay" if self.push_relay_url else "off"

    @model_validator(mode="after")
    def _hub_push_is_usable(self) -> "Settings":
        mode = self.push_mode
        if mode == "direct":
            missing = [
                name.upper()
                for name in ("hub_apns_key", "hub_apns_key_id", "hub_apns_team_id")
                + ("hub_apns_bundle_id",)
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(f"HUB_PUSH=direct needs {', '.join(missing)}")
        if mode == "relay" and not (self.push_relay_url or "").startswith("https://"):
            raise ValueError("HUB_PUSH=relay needs HUB_PUSH_RELAY_URL, an https address")
        return self

    @model_validator(mode="after")
    def _jobs_models_fit_the_engine(self) -> "Settings":
        """Codex can't run a Claude model: one left from the defaults means Codex's own."""
        if self.jobs_engine == "codex":
            for name in ("jobs_model_simple", "jobs_model_normal", "jobs_model_complex"):
                if getattr(self, name).startswith("claude-"):
                    setattr(self, name, "")
        return self

    @model_validator(mode="after")
    def _memory_is_usable(self) -> "Settings":
        # The notes folder (NOTES_DIR) stands for the notes repository, the memory's too.
        in_folder = self.notes_dir and self.memory_repo in (None, "", self.notes_repo)
        if (
            self.memory_store == "github"
            and not in_folder
            and not (self.github_token and self.memory_repo)
        ):
            raise ValueError("MEMORY_STORE=github needs GITHUB_TOKEN and MEMORY_REPO, or NOTES_DIR")
        return self

    @model_validator(mode="after")
    def _search_is_usable(self) -> "Settings":
        # A ChatGPT plan searches with Codex's own hosted search (tools/web.py).
        native = self.llm_provider in WEB_SEARCH_PROVIDERS or self.chatgpt_enabled
        if self.web_search_backend == "auto":
            self.web_search_backend = "native" if native else "duckduckgo"
        if not self.web_search_enabled:
            return self
        if self.web_search_backend == "native" and not native:
            raise ValueError(
                f"WEB_SEARCH_BACKEND=native needs a provider with its own search tool "
                f"({', '.join(sorted(WEB_SEARCH_PROVIDERS))}) or ENGINE={CHATGPT_ENGINE}, "
                f"not {self.llm_provider}"
            )
        if self.web_search_backend == "searxng" and not self.web_search_url:
            raise ValueError("WEB_SEARCH_BACKEND=searxng needs WEB_SEARCH_URL")
        if self.web_search_backend in {"brave", "tavily"} and self.web_search_api_key is None:
            raise ValueError(
                f"WEB_SEARCH_BACKEND={self.web_search_backend} needs WEB_SEARCH_API_KEY"
            )
        if not self.web_search_model:
            self.web_search_model = (
                DEFAULT_ANTHROPIC_SEARCH_MODEL
                if self.web_search_backend == "native" and self.llm_provider == ANTHROPIC
                else self.llm_model
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
