#!/usr/bin/env python3
"""The API a release serves, written down for the next releases to keep (docs/compat.md).

    python scripts/api_snapshot.py --version 1.4.0      # writes tests/compat/api-1.4.0.json

It starts the agent as tests do (a throwaway data folder, the hub and its optional features
on, no network), lists every route under /hub/v1 and /v1 (method and path), pairs an app,
reads every GET route that takes no parameter and keeps the fields of each answer.
tests/test_api_compat.py replays every snapshot in tests/compat/ against the code as it is
now: a route or a field a release served is still served, unless docs/compat.md lists it as
deprecated for two releases at least.

To snapshot an older release, run this file with that release's code first on the path:
``PYTHONPATH=<a checkout of the tag>/src python scripts/api_snapshot.py --version 1.3.0``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
COMPAT = ROOT / "tests" / "compat"
PREFIXES = ("/hub/v1/", "/v1/")
AGENT_TOKEN = "snapshot-token"  # noqa: S105 (a throwaway server's, in a temporary folder)
# What the snapshot turns on: the hub and the optional features that need no account.
ENV = {
    "AGENT_API_TOKEN": AGENT_TOKEN,
    "LLM_API_KEY": "sk-snapshot",
    "HUB_ENABLED": "true",
    "ASSISTANT_NAME": "Nova",
    "PUBLIC_URL": "https://agent.example.com",
    "GUIDES_ENABLED": "true",
    "MEALS_ENABLED": "true",
    "LOCATION_ENABLED": "true",
    "HUB_SESSIONS": "true",
    "STANDING_APPROVALS": "true",
    # A throwaway server: it never talks to the published app's push relay.
    "HUB_PUSH": "off",
}
# Settings from the caller's shell that would reach a real service.
CLEARED = ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN", "NOTES_REPO", "KB_URL")
# GET routes not read: an event stream never ends.
UNREAD = re.compile(r"/events$|/stream$")


@contextmanager
def snapshot_app(folder: Path) -> Iterator[Any]:
    """A test client of the agent as ENV sets it up, its data in ``folder``."""
    saved = {name: os.environ.get(name) for name in (*ENV, *CLEARED, "DATA_DIR", "HUB_DIR")}
    try:
        for name in CLEARED:
            os.environ.pop(name, None)
        os.environ.update(ENV)
        os.environ["DATA_DIR"] = str(folder / "data")
        os.environ["HUB_DIR"] = str(folder / "hub")
        from fastapi.testclient import TestClient

        from lineup_agent import main
        from lineup_agent.config import get_settings

        get_settings.cache_clear()
        with TestClient(main.app) as client:
            yield client
        get_settings.cache_clear()
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _flat(routes: list[Any], prefix: str = "") -> Iterator[tuple[str, Any]]:
    """Each route with its full path. A recent FastAPI keeps an included router whole (its
    ``original_router``) instead of copying its routes into the app's list."""
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            more = getattr(getattr(route, "include_context", None), "prefix", "") or ""
            yield from _flat(inner.routes, prefix + more)
        else:
            yield prefix + getattr(route, "path", ""), route


def routes(client: Any) -> list[tuple[str, str]]:
    """Every (method, path) the API serves, as its routers declare them."""
    found = set()
    for path, route in _flat(client.app.routes):
        if not path.startswith(PREFIXES):
            continue
        for method in getattr(route, "methods", None) or ():
            if method not in ("HEAD", "OPTIONS"):
                found.add((method, path))
    return sorted(found, key=lambda r: (r[1], r[0]))


def pair_app(client: Any) -> str:
    minted = client.post(
        "/hub/v1/pairing-codes",
        json={"kind": "app"},
        headers={"Authorization": f"Bearer {AGENT_TOKEN}"},
    )
    minted.raise_for_status()
    paired = client.post(
        "/hub/v1/devices/pair",
        json={"code": minted.json()["code"], "name": "Snapshot", "platform": "ios"},
    )
    paired.raise_for_status()
    return paired.json()["token"]


def fields(client: Any, served: list[tuple[str, str]]) -> dict[str, list[str]]:
    """The top-level fields of every GET answer that needs no parameter and answers 200."""
    headers = {"Authorization": f"Bearer {pair_app(client)}"}
    found: dict[str, list[str]] = {}
    for method, path in served:
        if method != "GET" or "{" in path or UNREAD.search(path):
            continue
        answer = client.get(path, headers=headers)
        if answer.status_code != 200 or "json" not in answer.headers.get("content-type", ""):
            continue
        body = answer.json()
        if isinstance(body, dict):
            found[f"GET {path}"] = sorted(body)
    return found


def take(client: Any, version: str) -> dict[str, Any]:
    served = routes(client)
    return {
        "version": version,
        "routes": [f"{method} {path}" for method, path in served],
        "fields": fields(client, served),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True, help="the release, e.g. 1.4.0")
    parser.add_argument("--out", type=Path, help="default: tests/compat/api-<version>.json")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        parser.error("--version is MAJOR.MINOR.PATCH")
    out = args.out or COMPAT / f"api-{args.version}.json"
    with tempfile.TemporaryDirectory() as folder, snapshot_app(Path(folder)) as client:
        snapshot = take(client, args.version)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(f"{out}: {len(snapshot['routes'])} routes, {len(snapshot['fields'])} answers read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
