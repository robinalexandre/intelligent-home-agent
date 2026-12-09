"""The shared link host: one fixed domain whose universal links open the published Lineup
app for anyone's own hub. A store build can only be associated with domains its publisher
controls, so a hub on its own domain cannot hand its links to that build; this host can.

``https://<shared host>/h/<hub host>/<kind>/<rest>?<query>`` stands for the hub's own
``https://<hub host>/lineup/<kind>/<rest>?<query>`` (lineup_links.py). Where the app is
installed and paired with ``<hub host>``, it opens the screen. Anywhere else the shared
host's page (site/) shows the hub's host and a button to that address, and never moves on
by itself. A pairing link never takes this form.

Standard library only: site/build.py loads this file without the package's dependencies,
and site/src/assets/h.js mirrors ``hub_url`` (site/tests/hub-links.json holds the cases
both must agree on).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

SHARED_LINK_HOST = "lineup-agent.tech"
SHARED_PREFIX = "/h"
LINEUP_ROUTE = "/lineup"
MAX_PATH = 2048

_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_TLD = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$")
_KIND = re.compile(r"^[A-Za-z]+$")
# What quote(segment, safe="") leaves: the unreserved characters and %XX.
_SEGMENT = re.compile(r"^(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})+$")
# The only query parameters a Lineup link carries: hub://session/<id>?m=, hub://meals?new=.
QUERY = {"m": re.compile(r"^[0-9]{1,9}$"), "new": re.compile(r"^[a-z]{1,16}$")}
_APP_ID = re.compile(r"^[A-Z0-9]{10}\.[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def hostname(text: str | None) -> str | None:
    """A DNS name, lower-cased: ASCII letters, digits and hyphens in two labels or more, a
    top-level label that is not a number (so no IP address), no port, no user, no dot at
    the end. None for anything else."""
    host = (text or "").strip().lower()
    if not host or len(host) > 253 or not host.isascii():
        return None
    labels = host.split(".")
    if len(labels) < 2 or not all(_LABEL.match(label) for label in labels):
        return None
    return host if _TLD.match(labels[-1]) else None


def hub_host(text: str | None, shared_host: str = SHARED_LINK_HOST) -> str | None:
    """The hub's host of a shared link: a ``hostname`` that is not the shared host itself
    nor one of its subdomains."""
    host = hostname(text)
    shared = hostname(shared_host) or ""
    if host is None or host == shared or host.endswith(f".{shared}"):
        return None
    return host


def hub_url(path: str, query: str = "", shared_host: str = SHARED_LINK_HOST) -> str | None:
    """``/h/<hub host>/<kind>/<rest>`` and its query as the hub's own Lineup address,
    ``https://<hub host>/lineup/<kind>/<rest>?<query>``, or None when anything is off: a
    host that is not a plain DNS name, a kind that is not plain letters, ``pair``, a
    segment with other characters than those the hub's link builders write, ``.`` or
    ``..``. Only the query parameters of ``QUERY`` with a matching value are kept."""
    if len(path) > MAX_PATH or not path.startswith(f"{SHARED_PREFIX}/"):
        return None
    host_part, _, rest = path[len(SHARED_PREFIX) + 1 :].partition("/")
    host = hub_host(host_part, shared_host)
    if host is None:
        return None
    rest = rest.removesuffix("/")
    segments = rest.split("/") if rest else []
    if segments:
        kind = segments[0]
        if not _KIND.match(kind) or kind.lower() == "pair":
            return None
        segments[0] = kind.lower()
        for segment in segments[1:]:
            if not _SEGMENT.match(segment) or unquote(segment) in (".", ".."):
                return None
    return f"https://{host}{LINEUP_ROUTE}/{'/'.join(segments)}{_kept_query(query)}"


def _kept_query(query: str) -> str:
    kept: dict[str, str] = {}
    for name, value in parse_qsl(query.removeprefix("?"), keep_blank_values=False):
        rule = QUERY.get(name)
        if rule and name not in kept and rule.match(value):
            kept[name] = value
    return f"?{urlencode(kept)}" if kept else ""


def link_host(text: str | None) -> str | None:
    """The ``LINEUP_LINK_HOST`` setting as a host (a leading ``https://`` and a trailing
    slash are forgiven), or None."""
    value = (text or "").strip().removeprefix("https://").rstrip("/")
    return hostname(value)


def on_link_host(url: str, host: str | None) -> str:
    """A hub's own Lineup link (``https://<hub>/lineup/…``) on the shared link host
    ``host``: ``https://<host>/h/<hub>/…``. Unchanged when ``host`` is empty or the hub's
    own host, and when the link has no shared form (not https, a port, a path before
    /lineup, a query the shared form drops)."""
    shared = link_host(host)
    parts = urlsplit(url)
    hub = hub_host(parts.hostname, shared or "")
    if not shared or hub is None or hub == shared:
        return url
    if parts.scheme != "https" or parts.port or parts.username or parts.fragment:
        return url
    if parts.path != LINEUP_ROUTE and not parts.path.startswith(f"{LINEUP_ROUTE}/"):
        return url
    rest = parts.path[len(LINEUP_ROUTE) :].lstrip("/")
    path = f"{SHARED_PREFIX}/{hub}/{rest}"
    if hub_url(path, parts.query, shared) != _canonical(hub, rest, parts.query):
        return url
    return f"https://{shared}{path}" + (f"?{parts.query}" if parts.query else "")


def _canonical(hub: str, rest: str, query: str) -> str:
    return f"https://{hub}{LINEUP_ROUTE}/{rest.removesuffix('/')}" + (f"?{query}" if query else "")


def applinks(app_ids: list[str], components: list[dict[str, Any]]) -> dict[str, Any]:
    """An apple-app-site-association that hands ``components`` to ``app_ids``."""
    return {"applinks": {"details": [{"appIDs": list(app_ids), "components": components}]}}


def shared_site_association(app_ids: list[str]) -> dict[str, Any]:
    """The shared host's apple-app-site-association: every ``/h/`` link but a pairing one.
    Apple reads the components in order, so the exclusions come first.

    ``webcredentials`` too, here only: ``ASWebAuthenticationSession`` delivers an https
    callback (a connector's sign-in, ``/h/<hub>/connectors/callback``) only to an app the
    domain names so. The shared host keeps no passwords or passkeys; a hub's own domain,
    whose web app has passkeys, never names the native app this way (lineup_links.py)."""
    pair = "A pairing link never opens the app from a link: it stays hub://pair."
    screen = "A screen of a hub: /h/<hub host>/<kind>/<rest>."
    association = applinks(
        app_ids,
        [
            {"/": f"{SHARED_PREFIX}/*/pair", "exclude": True, "comment": pair},
            {"/": f"{SHARED_PREFIX}/*/pair/*", "exclude": True, "comment": pair},
            {"/": f"{SHARED_PREFIX}/*", "comment": screen},
        ],
    )
    return {**association, "webcredentials": {"apps": list(app_ids)}}


def app_id_list(text: str | None) -> list[str]:
    """``<team id>.<bundle id>`` entries from a comma-separated list; malformed ones are
    dropped."""
    entries = (entry.strip() for entry in (text or "").split(","))
    return [entry for entry in entries if _APP_ID.match(entry)]
