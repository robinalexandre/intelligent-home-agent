"""The exits of the remote browser and which sites use which (docs/browser.md): direct by
default, a VPN in a chosen country, the user's home connection through a Tailscale exit node,
and a rule per site. Stored on the server, set from the app; the filtering proxy's site lists
are rendered from them on every change.

``BROWSER_VPN_SITES``, ``BROWSER_HOME_SITES``, ``BROWSER_VPN_COUNTRY`` and
``BROWSER_HOME_EXIT_NODE`` seed the settings: until the user saves a change here, the
environment is what rules, so an install that never opens this screen behaves as before.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)

KINDS = ("direct", "vpn", "home")
# The bot check's own domains ride with every non-empty list, as in
# compose/browser/browser-proxy-sites.sh.
BOT_CHECK_SITES = "captcha-delivery.com,datadome.co"
MANAGED = "managed"
HOSTNAME = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")
NODE = re.compile(r"^[A-Za-z0-9.:_-]{1,253}$")


class ExitsError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


def domain_of(raw: Any, field: str) -> str:
    domain = str(raw or "").strip().lower().strip(".")
    if not HOSTNAME.match(domain):
        raise ExitsError(field, f"{str(raw)[:80]!r} is not a domain name.")
    return domain


def seed(
    *,
    vpn: bool,
    home: bool,
    vpn_sites: list[str],
    home_sites: list[str],
    vpn_country: str,
    home_node: str,
) -> dict[str, Any]:
    """What the environment says, as settings."""
    exits: list[dict[str, Any]] = [{"id": "direct", "kind": "direct"}]
    rules: list[dict[str, str]] = []
    # A site the environment names for an exit this server doesn't have keeps its rule, and
    # the exit stays listed: the rule is then marked unavailable and the site is refused, not
    # sent direct (annotate, ExitsStore.render).
    if vpn or vpn_sites:
        exits.append({"id": "vpn", "kind": "vpn", "country": vpn_country})
    if home or home_sites:
        exits.append({"id": "home", "kind": "home", "node": home_node})
    for exit_id, sites in (("vpn", vpn_sites), ("home", home_sites)):
        for site in sites:
            site = site.strip().lower().strip(".")
            if site and HOSTNAME.match(site):
                rules.append({"domain": site, "exit": exit_id})
    # A site named for both goes home, as the proxy always sent it.
    seen: dict[str, dict[str, str]] = {}
    for rule in rules:
        if rule["domain"] not in seen or rule["exit"] == "home":
            seen[rule["domain"]] = rule
    return {"exits": exits, "rules": list(seen.values())}


def validate(raw: Any) -> dict[str, Any]:
    """The settings a client sent or the file holds, checked and normalised: at most one
    exit of each kind (the stack has one VPN and one home connection) and a rule for each
    site at most, pointing at an exit that is in the list. An exit this server doesn't have
    is kept, and marked unavailable on reading (annotate), so its sites stay refused."""
    if not isinstance(raw, dict):
        raise ExitsError("body", "Send an object with exits and rules.")
    exits_in, rules_in = raw.get("exits", []), raw.get("rules", [])
    if not isinstance(exits_in, list) or not isinstance(rules_in, list):
        raise ExitsError("body", "exits and rules must be lists.")
    exits: list[dict[str, Any]] = []
    for item in exits_in:
        if not isinstance(item, dict) or item.get("kind") not in KINDS:
            raise ExitsError("exits", f"An exit's kind is one of {', '.join(KINDS)}.")
        kind = item["kind"]
        if any(e["kind"] == kind for e in exits):
            raise ExitsError("exits", f"One {kind} exit at most.")
        entry: dict[str, Any] = {"id": kind, "kind": kind}
        if kind == "vpn":
            country = str(item.get("country") or "").strip()
            if len(country) > 60:
                raise ExitsError("exits", "The country's name is too long.")
            entry["country"] = country
        if kind == "home":
            node = str(item.get("node") or "").strip()
            if node and not NODE.match(node):
                raise ExitsError("exits", "The exit node is its Tailscale address or name.")
            entry["node"] = node
        exits.append(entry)
    if not any(e["kind"] == "direct" for e in exits):
        exits.insert(0, {"id": "direct", "kind": "direct"})
    ids = {e["id"] for e in exits}
    rules: dict[str, dict[str, str]] = {}
    for item in rules_in:
        if not isinstance(item, dict):
            raise ExitsError("rules", "A rule is an object with a domain and an exit.")
        domain = domain_of(item.get("domain"), "rules")
        exit_id = item.get("exit")
        if exit_id not in ids:
            raise ExitsError("rules", f"{domain} points at an exit that is not in the list.")
        if domain in rules:
            raise ExitsError("rules", f"{domain} has two rules.")
        rules[domain] = {"domain": domain, "exit": exit_id}
    if len(rules) > 500:
        raise ExitsError("rules", "At most 500 rules.")
    return {"exits": exits, "rules": list(rules.values())}


def annotate(config: dict[str, Any], available: set[str]) -> dict[str, Any]:
    """The settings with ``"unavailable": true`` on each exit this server doesn't have and
    on each rule that points at one."""
    missing = {
        e["id"] for e in config["exits"] if e["kind"] != "direct" and e["kind"] not in available
    }
    return {
        "exits": [
            {**e, **({"unavailable": True} if e["id"] in missing else {})} for e in config["exits"]
        ],
        "rules": [
            {**r, **({"unavailable": True} if r["exit"] in missing else {})}
            for r in config["rules"]
        ],
    }


def sites_of(config: dict[str, Any]) -> tuple[list[str], list[str], str]:
    """The VPN's sites, the home connection's, and the VPN's country, as the proxy and the
    agent use them; a rule marked unavailable is in neither (see blocked_of)."""
    kinds = {e["id"]: e["kind"] for e in config["exits"]}
    live = [r for r in config["rules"] if not r.get("unavailable")]
    vpn = [r["domain"] for r in live if kinds.get(r["exit"]) == "vpn"]
    home = [r["domain"] for r in live if kinds.get(r["exit"]) == "home"]
    country = next((e.get("country", "") for e in config["exits"] if e["kind"] == "vpn"), "")
    return vpn, home, country


def blocked_of(config: dict[str, Any]) -> list[str]:
    """The sites whose rule points at an exit this server doesn't have: Squid refuses them."""
    return [r["domain"] for r in config["rules"] if r.get("unavailable")]


def home_node_of(config: dict[str, Any]) -> str:
    return next((e.get("node", "") for e in config["exits"] if e["kind"] == "home"), "")


def _atomic(path: Path, text: str, mode: int) -> None:
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def list_text(sites: list[str], *, bot_check: bool = True) -> str:
    """One site per line with its subdomains (a leading dot), the bot check's domains
    added to a list that is not empty: what Squid's dstdomain reads."""
    if not sites:
        return ""
    bot = (
        [d for d in os.environ.get("BOT_CHECK_SITES", BOT_CHECK_SITES).split(",") if d.strip()]
        if bot_check
        else []
    )
    return "".join(f".{d}\n" for d in [*sites, *(b.strip().strip(".") for b in bot)])


class ExitsStore:
    def __init__(
        self,
        path: Path,
        sites_dir: Path | None,
        seeded: dict[str, Any],
        available: set[str] | None = None,
    ) -> None:
        self._path = path
        self._sites_dir = sites_dir
        self._seeded = seeded
        self._available = available if available is not None else {"vpn", "home"}
        self.on_changed: list[Callable[[dict[str, Any]], None]] = []

    def load(self) -> tuple[dict[str, Any], bool]:
        """The settings, and whether the stored ones are unusable: no file means the
        environment's seed; a file that fails validation is not replaced by the seed for the
        proxy (render), which keeps the lists it has."""
        try:
            text = self._path.read_text()
        except FileNotFoundError:
            return annotate(self._seeded, self._available), False
        except OSError:
            return annotate(self._seeded, self._available), True
        try:
            return annotate(validate(json.loads(text)), self._available), False
        except ValueError:
            return annotate(self._seeded, self._available), True

    def get(self) -> dict[str, Any]:
        return self.load()[0]

    def render(self, config: dict[str, Any] | None = None, *, managed: bool = False) -> None:
        """Write the proxy's lists from the settings: the VPN's sites, the home
        connection's, and the sites whose exit this server doesn't have (Squid refuses
        those). Stored settings that fail validation leave the lists as they are. The marker
        that tells browser-proxy-sites.sh to leave the lists to the agent comes with the
        user's saves (managed) and whenever the lists come from valid stored settings."""
        if self._sites_dir is None:
            return
        if config is None:
            config, invalid = self.load()
            if invalid:
                log.error(
                    "The stored browser exits (%s) can't be read: the proxy's lists are left as "
                    "they are until they are saved again.",
                    self._path,
                )
                return
            managed = managed or self._path.exists()
        vpn, home, _country = sites_of(config)
        try:
            _atomic(self._sites_dir / "vpn-sites.txt", list_text(vpn), 0o644)
            _atomic(self._sites_dir / "home-sites.txt", list_text(home), 0o644)
            _atomic(
                self._sites_dir / "blocked-sites.txt",
                list_text(blocked_of(config), bot_check=False),
                0o644,
            )
            if managed:
                _atomic(self._sites_dir / MANAGED, "", 0o644)
        except OSError as exc:
            log.warning("The proxy's site lists can't be written (%s): %s", self._sites_dir, exc)

    def save(self, config: dict[str, Any]) -> None:
        _atomic(self._path, json.dumps(config, indent=2), 0o600)
        annotated = annotate(config, self._available)
        self.render(annotated, managed=True)
        for callback in self.on_changed:
            callback(annotated)


class Exits:
    """What the hub serves: the stored settings, which kinds of exit this server has, the
    home connection's control when there is one, and the browser the changes are applied to."""

    def __init__(
        self,
        store: ExitsStore,
        available: set[str],
        home: HomeControl | None = None,
        browser: Any = None,
    ) -> None:
        self.store = store
        self.available = available
        self.home = home
        self.browser = browser
        store.on_changed.append(self.apply)

    def apply(self, config: dict[str, Any] | None = None) -> None:
        """Hand the settings to the browser tools: which exit a site takes, the VPN's country."""
        if self.browser is None:
            return
        vpn, home, country = sites_of(config or self.store.get())
        self.browser.set_sites(vpn, home, country)


class HomeControl:
    """The small server beside browser-home (compose/browser/home-control): the exit nodes
    the tailnet offers, and the choice of the one the home connection leaves through. It
    answers only the agent's address, with a shared key."""

    def __init__(self, http: httpx.AsyncClient, url: str, key: str) -> None:
        self._http = http
        self._url = url.rstrip("/")
        self._headers = {"X-Control-Key": key}

    async def nodes(self) -> list[dict[str, Any]]:
        response = await self._http.get(f"{self._url}/nodes", headers=self._headers, timeout=10)
        response.raise_for_status()
        nodes = response.json().get("nodes", [])
        return nodes if isinstance(nodes, list) else []

    async def select(self, node: str) -> None:
        response = await self._http.post(
            f"{self._url}/exit-node", json={"node": node}, headers=self._headers, timeout=20
        )
        response.raise_for_status()
