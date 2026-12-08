"""Backward compatibility, both ways (docs/compat.md): the API every past release served is
still served, so an app built for an older server keeps working with this one.

Each release leaves its snapshot in tests/compat/api-<version>.json (scripts/api_snapshot.py:
its routes, and the fields of the answers it read). This replays every snapshot against the
code as it is now. A route or field may only go once it was listed in
tests/compat/deprecated.json and two releases served it deprecated.
"""

from __future__ import annotations

import importlib.util
import json
import re
import tomllib
from pathlib import Path

import pytest

from lineup_agent import __version__
from lineup_agent.hub import API_LEVEL

ROOT = Path(__file__).resolve().parent.parent
COMPAT = ROOT / "tests" / "compat"


def _script():
    spec = importlib.util.spec_from_file_location("api_snapshot", ROOT / "scripts/api_snapshot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def snapshots() -> list[dict]:
    found = [json.loads(p.read_text()) for p in sorted(COMPAT.glob("api-*.json"))]
    return sorted(found, key=lambda s: _version(s["version"]))


DEPRECATED: dict[str, str] = json.loads((COMPAT / "deprecated.json").read_text())["deprecated"]


@pytest.fixture(scope="module")
def now(tmp_path_factory) -> dict:
    script = _script()
    with script.snapshot_app(tmp_path_factory.mktemp("compat")) as client:
        return script.take(client, __version__)


def may_go(key: str) -> bool:
    """Deprecated, and served deprecated by two releases at least."""
    since = DEPRECATED.get(key)
    if since is None:
        return False
    method, path, *rest = key.split(" ")
    route, field = f"{method} {path}", " ".join(rest)
    served = 0
    for snapshot in snapshots():
        if _version(snapshot["version"]) < _version(since):
            continue
        if field:
            served += field in snapshot["fields"].get(route, [])
        else:
            served += route in snapshot["routes"]
    return served >= 2


def test_there_is_a_snapshot_of_the_last_release_at_least():
    assert snapshots(), "tests/compat/ holds no api-<version>.json"
    assert _version(snapshots()[-1]["version"]) <= _version(__version__)


def gone_routes(snapshot: dict, now: dict) -> list[str]:
    return [r for r in snapshot["routes"] if r not in now["routes"] and not may_go(r)]


def gone_fields(snapshot: dict, now: dict) -> list[str]:
    return [
        f"{route} {field}"
        for route, fields in snapshot["fields"].items()
        for field in fields
        if field not in now["fields"].get(route, []) and not may_go(f"{route} {field}")
    ]


def test_the_replay_sees_a_route_or_a_field_gone():
    before = {"routes": ["GET /hub/v1/a", "PUT /hub/v1/a"], "fields": {"GET /hub/v1/a": ["x", "y"]}}
    after = {"routes": ["GET /hub/v1/a"], "fields": {"GET /hub/v1/a": ["x", "z"]}}
    assert gone_routes(before, after) == ["PUT /hub/v1/a"]
    assert gone_fields(before, after) == ["GET /hub/v1/a y"]
    assert gone_routes(after, before) == [] and gone_fields(after, after) == []


@pytest.mark.parametrize("snapshot", snapshots(), ids=lambda s: s["version"])
def test_every_route_a_release_served_is_still_served(snapshot, now):
    gone = gone_routes(snapshot, now)
    assert not gone, (
        f"served by {snapshot['version']}, gone now: {gone}. Deprecate first "
        "(tests/compat/deprecated.json, docs/compat.md)"
    )


@pytest.mark.parametrize("snapshot", snapshots(), ids=lambda s: s["version"])
def test_every_field_a_release_answered_is_still_answered(snapshot, now):
    gone = gone_fields(snapshot, now)
    assert not gone, (
        f"answered by {snapshot['version']}, gone now: {gone}. Deprecate first "
        "(tests/compat/deprecated.json, docs/compat.md)"
    )


def test_a_deprecation_names_a_release_and_something_a_release_served():
    every = {
        *(r for s in snapshots() for r in s["routes"]),
        *(f"{route} {f}" for s in snapshots() for route, fs in s["fields"].items() for f in fs),
    }
    for key, since in DEPRECATED.items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", since), key
        assert key in every, f"{key}: no release served it"


def test_about_says_the_api_level_and_tells_the_release_to_a_paired_app_only(now):
    assert "api_level" in now["fields"]["GET /hub/v1/about"]
    assert "version" in now["fields"]["GET /hub/v1/about"]
    assert isinstance(API_LEVEL, int) and API_LEVEL >= 1


def test_the_version_is_one_in_the_package_and_the_code():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["version"] == __version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def _release_check():
    spec = importlib.util.spec_from_file_location(
        "release_check", ROOT / "scripts/release_check.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_tag_is_refused_unless_the_code_names_it_and_its_api_is_written_down():
    check = _release_check()
    assert check.problems(f"v{__version__}") == []
    assert check.code_version() == __version__
    wrong = check.problems("v99.0.0")
    assert any("__init__.py" in line for line in wrong)
    assert any("api-99.0.0.json" in line for line in wrong)
    assert check.problems("1.3.0") and check.problems("v1.3")
    assert check.main(["v99.0.0"]) == 1 and check.main([f"v{__version__}"]) == 0
