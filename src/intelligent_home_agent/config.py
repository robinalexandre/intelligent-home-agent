"""Runtime configuration, loaded from environment variables (or a .env file).

Run ``python scripts/setup.py`` to write a .env interactively; .env.example lists every
setting with a comment.
"""

from collections.abc import Callable
from datetime import date, time
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from intelligent_home_agent.activities import resolve
from intelligent_home_agent.llm import (
    ANTHROPIC,
    CUSTOM,
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_ANTHROPIC_SEARCH_MODEL,
    DOCUMENT_PROVIDERS,
    PROVIDERS,
    WEB_SEARCH_PROVIDERS,
    needs_key,
)

CsvList = Annotated[list[str], NoDecode]

# Where measured wind can come from (tools/live_wind.py), each with its own coverage.
LIVE_WIND_SOURCES = ("openwindmap", "metar", "meteofrance")

# Public open-data platforms with an official MCP server (tools/open_data.py, SOURCES).
OPEN_DATA_SOURCES = ("data.gouv.fr",)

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


class HomeMove(BaseModel):
    """Where the user lives from a given day (a move, a season elsewhere), instead of
    HOME_LATITUDE/HOME_LONGITUDE."""

    active_from: date
    latitude: float
    longitude: float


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
    password: SecretStr
    port: int = 993
    mailbox: str = "INBOX"
    # Let the agent save drafts, flag emails and file them into the user's own folders in
    # this account. It never sends and never deletes. Off: the account is only read.
    write: bool = False
    # The From address of the drafts, when the login isn't the address (some providers
    # log in with a user name).
    address: str | None = None
    # The special folders, when the server neither marks them (SPECIAL-USE) nor gives them
    # a usual name: their exact names, e.g. "INBOX.Drafts". Empty: found by itself.
    drafts: str | None = None
    sent: str | None = None
    trash: str | None = None


class McpServer(BaseModel):
    """A remote MCP server the agent may use (docs/connectors.md)."""

    # Short name in the agent's tool names: "bank" gives bank_help, bank_read, bank_write.
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,19}$")
    # What the user calls it, e.g. the bank's name; the name when empty.
    label: str = ""
    url: str
    # How to log in: a fixed token; OAuth client credentials (client_id, client_secret,
    # token_url); or an OAuth refresh token from scripts/mcp_login.py (client_id,
    # refresh_token, token_url). Nothing set: no login.
    token: SecretStr | None = None
    token_url: str | None = None
    client_id: str | None = None
    client_secret: SecretStr | None = None
    refresh_token: SecretStr | None = None
    resource: str | None = None
    scope: str | None = None
    # off: the agent only reads. confirm: a write waits for the user's yes, shown whole.
    writes: Literal["off", "confirm"] = "off"
    # Server tools that only read, though the server doesn't flag them read-only.
    read_tools: list[str] = []

    @model_validator(mode="after")
    def _login_is_whole(self) -> "McpServer":
        if not self.url.startswith(("https://", "http://")):
            raise ValueError(f"{self.name}: url must start with https:// or http://")
        if self.token is None and (self.client_id or self.refresh_token or self.client_secret):
            if not (self.client_id and self.token_url):
                raise ValueError(f"{self.name}: an OAuth login needs client_id and token_url")
            if self.refresh_token is None and self.client_secret is None:
                raise ValueError(f"{self.name}: set client_secret or refresh_token")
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


class Settings(BaseSettings):
    # Empty values (HOME_LATITUDE=) mean "not set", as in .env.example.
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", populate_by_name=True, env_ignore_empty=True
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
    engine: Literal["api", "subscription"] = "api"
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
    # Where each Netatmo camera stands, by its name ("Camera=Entrance"), over the room it
    # has in the Netatmo app: how the user calls it when asking for a picture.
    netatmo_camera_rooms: CsvList = []
    # Cameras with an RTSP stream on the home network, for a picture now (the video
    # extra): "Living room=rtsp://user:password@192.168.1.60:554/stream", several
    # separated by ";". Secret: the addresses hold the cameras' logins.
    rtsp_cameras: SecretStr | None = None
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
    # Leaving the car (POST /v1/car-left, the phone's CarPlay or Bluetooth automations):
    # how long to wait for the car to report its parked state before reading it.
    car_left_wait_seconds: int = Field(180, ge=0, le=900)

    # --- Assistant persona -------------------------------------------------------------
    assistant_name: str = "Assistant"
    # What the assistant calls the user; empty: no name.
    user_name: str | None = None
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
    # Investigating a photo, a document, a link or a site from public registries and
    # archives (RDAP, the Wayback Machine, crt.sh, OpenStreetMap, DNS): no key needed.
    investigations_enabled: bool = False
    # The agent's own public address (https://agent.example.com), when it has one: lets
    # it put a photo the user sent online for a few minutes, for a reverse image search.
    public_url: str | None = None

    # --- Public open data (docs/open-data.md) -------------------------------------------
    # Open-data platforms read through their official, public, read-only MCP server (no
    # key), comma-separated: data.gouv.fr (France). Empty (the default): none.
    open_data_sources: CsvList = []

    # --- Remote browser the user logs into (compose/browser.yml, docs/browser.md) ------
    # Chrome's control port, on an internal network only (the browser-cdp relay); set by
    # compose/browser.yml. Empty: no remote browser tools.
    browser_cdp_host: str | None = None
    browser_cdp_port: int = 9223
    # The page, behind a login, where the user logs into sites: sent to them as a link.
    browser_public_url: str | None = None
    # Chrome's downloads, shared read-only with the agent (set by compose/browser.yml).
    browser_downloads_dir: str = "browser-downloads"
    # Pages seen from another country (compose/vpn.yml sets the three): the filtering
    # proxy's port that leaves through the VPN container, and that container's control
    # server with its key. Without a key: no country on browser_open.
    browser_abroad_proxy: str | None = None
    vpn_control_url: str = "http://vpn:8000"
    vpn_control_key: SecretStr | None = None
    # Sites that refuse the server's address (a shop blocking data centers): the filtering
    # proxy hands their pages to the VPN from the shared window too (compose/browser.yml
    # gives it the same list), coming out in BROWSER_VPN_COUNTRY (gluetun's English name),
    # so the user's login and robot check there are kept for the agent's visits. Each
    # with its subdomains. Empty: none.
    browser_vpn_sites: CsvList = []
    browser_vpn_country: str | None = None
    # Sites that refuse even the VPN's address: the filtering proxy hands their pages to
    # an exit node at the user's home, on their tailnet (compose/browser-home.yml), whose
    # proxy the agent asks whether the exit node answers (set by that file). Empty: none.
    browser_home_sites: CsvList = []
    browser_home_proxy: str | None = None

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

    # --- Contacts' birthdays (CardDAV, read-only) --------------------------------------
    # Shown as all-day events in the calendar. Username and password default to CalDAV's.
    carddav_url: str | None = None
    carddav_username: str | None = None
    carddav_password: SecretStr | None = None

    # --- Apple Reminders, Notes and Find My (iCloud's web services, docs/apple.md) -----
    # The Apple ID logged in by hand with `python -m intelligent_home_agent.icloud_web`;
    # only the session that login leaves is kept, in DATA_DIR/icloud-web. Empty: none
    # of these tools, and reminders are made by the client app on the phone.
    icloud_apple_id: str | None = None
    # Only these Reminders lists (by name); empty means all of them.
    icloud_reminder_lists: CsvList = []
    # Where a new reminder goes without a list; empty: the list with the most open ones.
    icloud_reminders_default_list: str | None = None
    icloud_notes: bool = True
    icloud_find_my: bool = True
    # Find My's credential on the session lapses by itself and is renewed only against the
    # password: a light request (no locating) every N minutes keeps it in use. 0: none.
    icloud_find_my_keep_alive_minutes: int = Field(5, ge=0)

    # --- Email (IMAP; each account is read-only unless it says "write": true) ----------
    mail_accounts: list[MailAccount] = []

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

    # --- Health: Withings (weigh-ins, workouts, activity, sleep, read-only; docs/health.md)
    # With PUBLIC_URL too, withings_login gives a link to connect it again from a phone.
    withings_client_id: str | None = None
    withings_client_secret: SecretStr | None = None
    withings_refresh_token: SecretStr | None = None
    # Waterspeed sessions for get_workouts, read-only: the user's own Firebase refresh
    # token (docs/health.md); the web API key is read from the web app when empty.
    waterspeed_refresh_token: SecretStr | None = None
    waterspeed_api_key: SecretStr | None = None

    # --- Parcels the agent notes when it reads a shipping email (needs MAIL_ACCOUNTS) ---
    deliveries_enabled: bool = True

    # --- Connectors: remote MCP servers (a bank, a hosting provider...), JSON list ------
    mcp_servers: list[McpServer] = []

    # --- The user's servers at a hosting provider (docs/hosting.md) --------------------
    # The provider and an API token made in its console. Empty: no tool. For a provider
    # that is not listed but has an MCP server, see MCP_SERVERS above.
    hosting_provider: Literal["", "hostinger", "hetzner"] = ""
    hosting_api_token: SecretStr | None = None

    # --- Investments at a broker, read-only (docs/investments.md) ----------------------
    # INVESTMENTS_PROVIDER names the broker: "trade_republic" (through pytr, the
    # "trade-republic" extra) is the only one so far. The login's identifier (Trade
    # Republic: the phone number, +49...) and PIN only go to the broker's login.
    # INVESTMENTS_SESSION_KEY (a Fernet key) keeps the session across restarts, encrypted
    # in DATA_DIR/investments.session; empty: in memory only. INVESTMENTS_WAF=awswaf
    # (Trade Republic only) solves its firewall's challenge when the login gets HTTP 405.
    investments_provider: Literal["", "trade_republic"] = ""
    investments_login: SecretStr | None = None
    investments_pin: SecretStr | None = None
    investments_session_key: SecretStr | None = None
    investments_waf: Literal["off", "awswaf"] = "off"

    # --- A grocery drive: the cart filled for you to check out (docs/groceries.md) ----
    # GROCERY_PROVIDER names the shop: "leclerc_drive" (France) is the only one so far,
    # reached through an MCP server on your own computer (scripts/mcp_bridge.py): its
    # address on the tailnet and the bridge's token. HOME_PROXY_URL (or HA_PROXY_URL) is
    # the way there.
    grocery_provider: Literal["", "leclerc_drive"] = ""
    grocery_mcp_url: str | None = None
    grocery_mcp_token: SecretStr | None = None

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

    # --- The guides app: workouts, recipes, a food journal on the phone (docs/guides.md)
    # A web app the agent serves at <GUIDES_URL>/guides/<token>/: the guides it writes,
    # followed with their timers, and the sessions logged there.
    guides_enabled: bool = False
    # The agent's address as the user's phone opens it (https://agent.example.com, or the
    # tailnet's https://home-agent.<tailnet>.ts.net), for the links it sends. Empty:
    # PUBLIC_URL; neither: the links are paths only.
    guides_url: str | None = None
    # The secret in the app's address (24+ letters, digits, - or _). Empty: one is made
    # once and kept in DATA_DIR/guides/token. Changing it closes the old address.
    guides_token: SecretStr | None = None
    # The food journal in the app: meals noted with a photo or a few words.
    meals_enabled: bool = False
    # Daily targets, low and high, as JSON lists: protein in grams ([100, 125]) and
    # energy in kcal ([2000, 2400]). Empty: no target, the day's totals only.
    meals_protein_target_g: list[int] = []
    meals_kcal_target: list[int] = []
    # The user's goal in their words ("build muscle", "eat more vegetables"), told to the
    # model that estimates the meals. Empty: none.
    meals_goal: str = ""
    # Each meal noted or changed in the app is estimated at once by one model call (on the
    # Claude subscription first when it is set up). Off: only when asked in a chat.
    meals_auto_estimate: bool = True
    # The model for that estimate; it must read pictures. Empty: LLM_MODEL.
    meals_estimate_model: str = ""
    # The reminders and handoff notes of NOTES_REPO in the app too, to see, change, close
    # and add from the phone. Needs NOTES_WRITE; the app's token then opens them too.
    guides_notes_enabled: bool = False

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

    # --- Knowledge base (the kb container of compose/kb.yml, docs/knowledge.md) --------
    kb_url: str | None = None
    kb_token: SecretStr | None = None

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
    # complexity. managed: the model in agents/coder.md applies.
    jobs_model_simple: str = "claude-sonnet-5-5"
    jobs_model_normal: str = "claude-opus-5-5"
    jobs_model_complex: str = "claude-fable-5-1"
    # A job's progress lines while it runs (about each quarter of its estimate); off, the
    # user hears of it only when it ends or waits for them.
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
    # Voice messages, transcribed on this machine by a faster-whisper model (tiny, base,
    # small, medium...), downloaded once to DATA_DIR/whisper. Needs the "voice" extra.
    # Empty: a voice message gets a line asking to write instead.
    whisper_model: str = ""
    # Languages the user speaks in them; the likeliest is picked for each message. Empty:
    # LANGUAGE alone.
    whisper_languages: CsvList = []
    # A voice message is answered by a voice note, spoken by a text-to-speech provider
    # (docs/chat.md, "Voice replies"); what reads better follows in writing. Off without
    # all three of provider, key and voice. elevenlabs: TTS_VOICE is a voice id (a premade
    # one, or one you made with Voice Design in your language); TTS_MODEL empty is
    # eleven_flash_v2_5. A spoken part longer than TTS_MAX_CHARS goes in writing instead.
    tts_provider: Literal["", "elevenlabs"] = ""
    tts_api_key: SecretStr | None = None
    tts_voice: str = ""
    tts_model: str = ""
    tts_max_chars: int = Field(400, ge=50)

    @property
    def tts_enabled(self) -> bool:
        return bool(self.tts_provider and self.tts_api_key and self.tts_voice.strip())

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
    def chat_enabled(self) -> bool:
        return self.whatsapp_enabled or self.telegram_enabled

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
        "browser_vpn_sites",
        "browser_home_sites",
        "whatsapp_readable_chats",
        "telegram_chat_ids",
        "whisper_languages",
        "subscription_displays",
        "netatmo_camera_rooms",
        "open_data_sources",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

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

    @field_validator("open_data_sources")
    @classmethod
    def _known_open_data(cls, value: list[str]) -> list[str]:
        value = [v.lower() for v in value]
        unknown = [v for v in value if v not in OPEN_DATA_SOURCES]
        if unknown:
            raise ValueError(f"unknown sources {unknown}; known: {', '.join(OPEN_DATA_SOURCES)}")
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

    @field_validator("review_repo", "review_lessons_repo")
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
            unknown = set(self.subscription_displays) - {"voice", "notification", "chat"}
            if unknown:
                raise ValueError(
                    f"SUBSCRIPTION_DISPLAYS: unknown {sorted(unknown)}; known: voice, "
                    "notification, chat"
                )
        elif needs_key(self.llm_provider) and self.llm_api_key is None:
            raise ValueError(f"LLM_PROVIDER={self.llm_provider} needs LLM_API_KEY")
        if self.llm_provider == CUSTOM and not self.llm_base_url:
            raise ValueError("LLM_PROVIDER=openai-compatible needs LLM_BASE_URL")
        if not self.llm_model:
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
    def investments_enabled(self) -> bool:
        return bool(self.investments_provider and self.investments_login and self.investments_pin)

    @model_validator(mode="after")
    def _investments_are_usable(self) -> "Settings":
        if self.investments_provider and not (self.investments_login and self.investments_pin):
            raise ValueError(
                f"INVESTMENTS_PROVIDER={self.investments_provider} needs INVESTMENTS_LOGIN "
                "and INVESTMENTS_PIN"
            )
        return self

    @model_validator(mode="after")
    def _grocery_is_usable(self) -> "Settings":
        if self.grocery_provider and not (self.grocery_mcp_url and self.grocery_mcp_token):
            raise ValueError(
                f"GROCERY_PROVIDER={self.grocery_provider} needs GROCERY_MCP_URL and "
                "GROCERY_MCP_TOKEN"
            )
        return self

    @model_validator(mode="after")
    def _hosting_is_usable(self) -> "Settings":
        if self.hosting_provider and self.hosting_api_token is None:
            raise ValueError(f"HOSTING_PROVIDER={self.hosting_provider} needs HOSTING_API_TOKEN")
        return self

    @model_validator(mode="after")
    def _tasks_are_usable(self) -> "Settings":
        if self.tasks_store == "github" and not (self.github_token and self.notes_repo):
            raise ValueError("TASKS_STORE=github needs GITHUB_TOKEN and NOTES_REPO")
        return self

    @model_validator(mode="after")
    def _memory_is_usable(self) -> "Settings":
        if self.memory_store == "github" and not (self.github_token and self.memory_repo):
            raise ValueError("MEMORY_STORE=github needs GITHUB_TOKEN and MEMORY_REPO")
        return self

    @model_validator(mode="after")
    def _search_is_usable(self) -> "Settings":
        native = self.llm_provider in WEB_SEARCH_PROVIDERS
        if self.web_search_backend == "auto":
            self.web_search_backend = "native" if native else "duckduckgo"
        if not self.web_search_enabled:
            return self
        if self.web_search_backend == "native" and not native:
            raise ValueError(
                f"WEB_SEARCH_BACKEND=native needs a provider with its own search tool "
                f"({', '.join(sorted(WEB_SEARCH_PROVIDERS))}), not {self.llm_provider}"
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
                if self.web_search_backend == "native"
                else self.llm_model
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
