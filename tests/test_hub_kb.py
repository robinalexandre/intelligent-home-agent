"""The knowledge map routes (docs/hub-api.md §14) against a fake kb. Every note here is
invented."""

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lineup_agent import hub_kb, main
from lineup_agent.config import Settings, get_settings
from lineup_agent.hub import install
from lineup_agent.hub_cache import router as cache_router
from lineup_agent.hub_kb import (
    BODY_LIMIT,
    GRAPH_FILE,
    KnowledgeMap,
    build_view,
    check_stored,
    clean_graph,
    snippet,
    truncated_body,
)
from lineup_agent.hub_space import SpaceSettings
from lineup_agent.hub_store import HubStore
from tests.test_hub import AGENT_TOKEN, BASE, assert_error, bearer, pair

KB_TOKEN = "kb-token-of-the-tests"
PRO_TOPICS = ["acme", "release", "pr-watch"]
PERSO_TOPICS = ["wingfoil", "home"]
START = datetime(2026, 11, 26, 14, 30, tzinfo=UTC)
TODAY = START.date()
SECRET_ROOT = "/home/someone/.claude-sync"


def kb_node(name: str, root: str, rel: str, **extra: Any) -> dict[str, Any]:
    node = {
        "name": name,
        "title": name.replace("-", " ").capitalize(),
        "type": "fact",
        "trust": "user",
        "source": "user",
        "topics": [],
        "created": "2026-03-02",
        "valid_from": None,
        "valid_until": None,
        "expired": False,
        "root": root,
        "rel_path": rel,
        "path": f"{SECRET_ROOT}/{root}/{rel}",
        "project": "",
        "extra": {},
        "hash": hashlib.sha256(f"{root}/{rel}".encode()).hexdigest(),
        "chars": 400,
        "degree": 1,
        "weight": 0.5,
        "cluster": None,
        "pos": [0.1, 0.2, 0.3],
    }
    node.update(extra)
    return node


def kb_graph() -> dict[str, Any]:
    nodes = [
        kb_node(
            "acme-deploy-window",
            "knowledge",
            "acme-deploy-window.md",
            title="Acme deploys only on Tuesdays",
            type="decision",
            topics=["acme", "release"],
            valid_until="2027-01-01",
            degree=3,
            weight=1.0,
            cluster="c1",
            pos=[0.12345678, -0.5, 0.33],
            hash="9f2c1ab04d11" + "0" * 52,
        ),
        kb_node(
            "acme-rollback",
            "memory-repos",
            "github.com/acme/widgets/acme-rollback.md",
            type="howto",
            project="widgets",
            cluster="c1",
        ),
        kb_node(
            "wing-session-notes",
            "knowledge",
            "wing-session-notes.md",
            topics=["wingfoil"],
            cluster="c2",
        ),
        kb_node(
            "router-wifi",
            "knowledge",
            "router-wifi.md",
            topics=["home"],
            extra={"space": "pro", "owner": "nobody"},
        ),
        kb_node("pr-watch-cadence", "memory", "pr-watch-cadence.md", cluster="c1"),
        kb_node(
            "gear-list",
            "knowledge",
            "gear-list.md",
            topics=["wingfoil", "gear"],
            valid_until="2026-01-01",
            expired=True,
            cluster="c2",
        ),
        kb_node("shared-name", "memory-folders", "Portal/shared-name.md", title="Folder copy"),
        kb_node("shared-name", "knowledge", "shared-name.md", title="Knowledge copy"),
        kb_node("acme-rollback", "memory-folders", "Portal/acme-rollback.md", title="Dupe"),
    ]
    return {
        "rev": "b3f1c2a9d0e4",
        "layout": {
            "method": "knn-force-3d",
            "version": 1,
            "status": "ready",
            "computed_at": "2026-11-26T14:30:00Z",
            "full_at": "2026-11-20T05:30:00Z",
            "embedder": "test:384",
        },
        "nodes": nodes,
        "links": [[0, 1], [1, 0], [0, 99], [4, 1], [6, 0], [0, 0], [2, 5], [7, 0], [0, 1]],
        "similar": [[0, 4, 0.72], [0, 3, 0.6], [2, 5, 0.81], [0, 2, 0.5], [8, 0, 0.9]],
        "clusters": [
            {
                "id": "c1",
                "label": "acme · release",
                "topics": ["acme", "release"],
                "size": 3,
                "centroid": [0.11, -0.44, 0.29],
                "radius": 0.21,
            },
            {
                "id": "c2",
                "label": "wingfoil",
                "topics": ["wingfoil"],
                "size": 2,
                "centroid": [-0.5, 0.1, 0.0],
                "radius": 0.1,
            },
        ],
        "dangling": 4,
    }


def kb_note(name: str, **extra: Any) -> dict[str, Any]:
    note = {
        "path": f"{SECRET_ROOT}/knowledge/{name}.md",
        "name": name,
        "title": "Acme deploys only on Tuesdays",
        "type": "decision",
        "trust": "user",
        "source": "session:abc123",
        "topics": ["acme", "release"],
        "created": "2026-03-02",
        "valid_from": None,
        "valid_until": "2027-01-01",
        "body": "Deploys go out on Tuesdays. See [[acme-rollback]] and [[old-runbook]].",
    }
    note.update(extra)
    return note


def kb_related() -> dict[str, Any]:
    nodes = [
        {"name": "acme-deploy-window", "depth": 0, "title": "", "type": "decision", "via": "link"},
        {"name": "acme-rollback", "depth": 1, "title": "Acme rollback", "type": "howto"},
        {"name": "old-runbook", "depth": 1, "title": "", "type": "missing", "via": "link"},
        {"name": "shared-name", "depth": 1, "title": "Knowledge copy", "type": "fact"},
        {"name": "fresh-note", "depth": 1, "title": "Not in the graph yet", "type": "event"},
        {"name": "release-train", "depth": 1, "title": "Release train", "via": "topic release"},
        {"name": "acme-contacts", "depth": 1, "title": "Acme contacts", "via": "topic acme"},
    ]
    for node in nodes:
        node.setdefault("via", "link")
        node["path"] = f"{SECRET_ROOT}/knowledge/{node['name']}.md"
    edges = [
        ["acme-deploy-window", "acme-rollback"],
        ["acme-rollback", "acme-deploy-window"],
        ["acme-deploy-window", "old-runbook"],
        ["shared-name", "acme-deploy-window"],
        ["fresh-note", "acme-deploy-window"],
        ["acme-rollback", "shared-name"],
    ]
    return {"nodes": nodes, "edges": edges}


@dataclass
class FakeKb:
    graph: dict[str, Any] = field(default_factory=kb_graph)
    notes: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {"acme-deploy-window": kb_note("acme-deploy-window")}
    )
    related: dict[str, Any] = field(default_factory=kb_related)
    hits: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(
        default_factory=lambda: {
            "notes": 9,
            "refreshed_at": (START - timedelta(minutes=1)).timestamp(),
            "last_error": "",
        }
    )
    down: bool = False
    graph_status: int | None = None
    gate: asyncio.Event | None = None
    calls: list[tuple[str, dict[str, list[str]], dict[str, str]]] = field(default_factory=list)
    raw: dict[str, bytes] = field(default_factory=dict)

    def count(self, path: str) -> int:
        return sum(1 for p, _, _ in self.calls if p == path)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        params: dict[str, list[str]] = {}
        for key, value in request.url.params.multi_items():
            params.setdefault(key, []).append(value)
        self.calls.append((request.url.path, params, dict(request.headers)))
        if self.gate is not None:
            await self.gate.wait()
        if self.down:
            raise httpx.ConnectError("connection refused")
        if request.headers.get("authorization") != f"Bearer {KB_TOKEN}":
            return httpx.Response(401, json={"error": "bearer token required"})
        path = request.url.path
        if path in self.raw:
            return httpx.Response(
                200, content=self.raw[path], headers={"Content-Type": "application/json"}
            )
        if path == "/graph":
            if self.graph_status is not None:
                return httpx.Response(self.graph_status, json={"error": "no such route"})
            etag = f'"{self.graph["rev"]}"'
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304, headers={"ETag": etag})
            return httpx.Response(200, json=self.graph, headers={"ETag": etag})
        if path == "/stats":
            return httpx.Response(200, json=self.stats)
        if path.startswith("/notes/"):
            note = self.notes.get(path[len("/notes/") :])
            if note is None:
                return httpx.Response(404, json={"error": "unknown note"})
            return httpx.Response(200, json=note)
        if path == "/related":
            return httpx.Response(200, json=self.related)
        if path == "/search":
            return httpx.Response(200, json={"hits": self.hits})
        return httpx.Response(404, json={"error": "no such route"})


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Routes:
    app: FastAPI
    token: str
    uploader: str
    fake: FakeKb
    kb: KnowledgeMap
    clock: Clock
    settings: SpaceSettings
    hub_dir: Path
    http: httpx.AsyncClient


def make_map(http: httpx.AsyncClient, hub_dir: Path, clock: Clock) -> KnowledgeMap:
    return KnowledgeMap(http, "http://kb:8800/", KB_TOKEN, hub_dir / GRAPH_FILE, clock)


@pytest.fixture
async def routes(tmp_path):
    fake = FakeKb()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handle))
    hub_dir = tmp_path / "hub"
    app = FastAPI()
    install(app)
    app.include_router(hub_kb.router)
    app.include_router(cache_router)
    store = HubStore(hub_dir / "hub.sqlite")
    app.state.hub = store
    settings = SpaceSettings(
        hub_dir / "settings.json",
        "Europe/Paris",
        pro_groups=["work"],
        kb_pro_topics=PRO_TOPICS,
        kb_perso_topics=PERSO_TOPICS,
    )
    app.state.hub_space = settings
    app.state.hub_cache = None
    clock = Clock()
    kb = make_map(http, hub_dir, clock)
    app.state.hub_kb = kb
    app.state.hub_refreshers = {"kb": kb}
    tokens = []
    for kind in ("app", "uploader"):
        minted = store.mint_code(kind, None, "agent")
        _, token = store.pair(minted.code, None, "ios", None, None, "iPhone")
        tokens.append(token)
    yield Routes(app, tokens[0], tokens[1], fake, kb, clock, settings, hub_dir, http)
    await http.aclose()


async def get(app: FastAPI, path: str, token: str | None, headers=None) -> httpx.Response:
    sent = {**(bearer(token) if token else {}), **(headers or {})}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.get(f"{BASE}{path}", headers=sent)


async def post(app: FastAPI, path: str, token: str, body: Any) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://hub") as client:
        return await client.post(f"{BASE}{path}", json=body, headers=bearer(token))


def by_id(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {node["id"]: node for node in graph["nodes"]}


# --- Cleaning kb's graph -------------------------------------------------------------------


def test_clean_graph_keeps_one_node_per_name_by_root_order_and_drops_paths():
    graph = clean_graph(kb_graph())
    names = [node["name"] for node in graph["nodes"]]
    assert names == [
        "acme-deploy-window",
        "acme-rollback",
        "wing-session-notes",
        "router-wifi",
        "pr-watch-cadence",
        "gear-list",
        "shared-name",
    ]
    # The knowledge copy wins over the memory-folders one, though it comes later.
    assert graph["nodes"][6]["title"] == "Knowledge copy"
    assert graph["nodes"][1]["root"] == "memory-repos"
    assert graph["skipped"] == 2
    text = json.dumps(graph)
    assert SECRET_ROOT not in text and "rel_path" not in text and '"path"' not in text
    assert "owner" not in text  # only `space` is kept of kb's extra keys


def test_clean_graph_maps_the_pairs_onto_the_kept_nodes():
    graph = clean_graph(kb_graph())
    # Out of range, a self link, a repeat and a link from a dropped duplicate are left out.
    assert graph["links"] == [[0, 1], [1, 0], [4, 1], [2, 5], [6, 0]]
    # The similar pair of the dropped duplicate goes; a pair is kept once whatever its order.
    assert graph["similar"] == [[0, 4, 0.72], [0, 3, 0.6], [2, 5, 0.81], [0, 2, 0.5]]


def test_clean_graph_reads_the_fields_the_app_uses():
    node = clean_graph(kb_graph())["nodes"][0]
    assert node["rev"] == "9f2c1ab04d11"
    assert node["pos"] == [0.1235, -0.5, 0.33]
    assert node["folder"] == "" and node["project"] == "knowledge"
    rollback = clean_graph(kb_graph())["nodes"][1]
    assert rollback["folder"] == "github.com/acme/widgets"
    assert rollback["project"] == "widgets"


def assistant_graph() -> dict[str, Any]:
    fact = "assistant-sam-likes-tea-1a2b3c4d"
    howto = "assistant-howto-file-the-payslip-5e6f7a8b"
    return {
        "rev": "r-assistant",
        "nodes": [
            kb_node(fact, "facts", f"{fact}.md", type="user", project="facts", topics=["food"]),
            kb_node(
                howto,
                "facts",
                f"procedures/{howto}.md",
                type="howto",
                trust="agent",
                project="procedures",
                topics=["paperwork"],
            ),
            kb_node("assistant-acme-release-day-0f0f0f0f", "facts", "x.md", topics=["acme"]),
            # A namesake in the assistant's root gives way to the knowledge base's own note.
            kb_node("gear-list", "facts", "gear-list.md", title="Assistant copy"),
            kb_node("gear-list", "memory-repos", "a/gear-list.md", title="Repo copy"),
            kb_node("gear-list", "knowledge", "gear-list.md", title="Knowledge copy"),
        ],
    }


def test_the_assistants_notes_are_one_root_and_perso_unless_their_topics_say_pro():
    graph = clean_graph(assistant_graph())
    nodes = {node["name"]: node for node in graph["nodes"]}
    fact = nodes["assistant-sam-likes-tea-1a2b3c4d"]
    howto = nodes["assistant-howto-file-the-payslip-5e6f7a8b"]
    assert (fact["root"], fact["folder"], fact["project"]) == ("assistant", "", "assistant")
    assert (howto["root"], howto["folder"], howto["project"]) == (
        "assistant",
        "procedures",
        "procedures",
    )
    assert nodes["gear-list"]["title"] == "Knowledge copy" and graph["skipped"] == 2
    assert check_stored(graph) is graph

    view = build_view(graph, "all", PRO_TOPICS, PERSO_TOPICS, TODAY)
    spaces = {node["id"]: node["space"] for node in view["nodes"]}
    assert spaces[fact["name"]] == spaces[howto["name"]] == "perso"
    assert spaces["assistant-acme-release-day-0f0f0f0f"] == "pro"
    roots = [(f["root"], f["folder"]) for f in view["facets"]["folders"]]
    assert roots == [("knowledge", ""), ("assistant", ""), ("assistant", "procedures")]


def test_a_root_always_pro_makes_its_fiches_pro_but_one_saying_otherwise():
    graph = clean_graph(kb_graph())
    view = build_view(graph, "all", [], [], TODAY, [], ["knowledge"])
    own = {n["name"]: n["extra"].get("space") for n in graph["nodes"] if n.get("extra")}
    roots = {n["name"]: n["root"] for n in graph["nodes"]}
    for node in view["nodes"]:
        if roots[node["id"]] == "knowledge":
            assert node["space"] == (own.get(node["id"]) or "pro")


def test_the_kinds_always_pro_make_every_fiche_pro_but_one_saying_otherwise():
    graph = clean_graph(kb_graph())
    view = build_view(graph, "all", [], [], TODAY, ["note"])
    spaces = {node["id"]: node["space"] for node in view["nodes"]}
    assert set(spaces.values()) <= {"pro", "perso"}
    own = {n["name"]: n["extra"].get("space") for n in graph["nodes"] if n.get("extra")}
    for name, space in spaces.items():
        assert space == (own.get(name) or "pro")


@pytest.mark.parametrize(
    ("hub_root", "kb_root"), [("assistant", "facts"), ("knowledge", "knowledge"), ("", None)]
)
def test_a_roots_kb_name_is_served_as_the_hubs(hub_root, kb_root):
    assert hub_kb._root(kb_root) == hub_root


@pytest.mark.parametrize(
    ("change", "check"),
    [
        ({"pos": [1, 2]}, lambda n: n["pos"] is None),
        ({"pos": [1, float("nan"), 2]}, lambda n: n["pos"] is None),
        ({"pos": [True, 1, 2]}, lambda n: n["pos"] is None),
        ({"weight": 7}, lambda n: n["weight"] == 1.0),
        ({"weight": "x"}, lambda n: n["weight"] == 0.0),
        ({"type": "Not A Type"}, lambda n: n["type"] == "fact"),
        ({"trust": "root"}, lambda n: n["trust"] == "agent"),
        ({"rel_path": "/abs/x.md"}, lambda n: n["folder"] == ""),
        ({"rel_path": "../x/y.md"}, lambda n: n["folder"] == ""),
        ({"rel_path": "a\\b.md"}, lambda n: n["folder"] == ""),
        ({"cluster": 3}, lambda n: n["cluster"] == "c3"),
        ({"cluster": "bad id!"}, lambda n: n["cluster"] is None),
        ({"created": "yesterday"}, lambda n: n["created"] is None),
        ({"created": "２０２６-01-01"}, lambda n: n["created"] is None),
        ({"valid_until": "٢٠٢٦-٠١-٠١"}, lambda n: n["valid_until"] is None),
        ({"title": ""}, lambda n: n["title"] == "solo"),
        ({"topics": ["A ", "a", 3, ""]}, lambda n: n["topics"] == ["a"]),
        ({"hash": None}, lambda n: len(n["rev"]) == 12),
        ({"chars": 10**400, "degree": -3}, lambda n: n["chars"] == 0 and n["degree"] == 0),
        ({"weight": 10**400}, lambda n: n["weight"] == 0.0),
        ({"pos": [10**400, 0, 0]}, lambda n: n["pos"] is None),
        ({"extra": {"space": ["pro"]}}, lambda n: n["extra"] == {}),
        ({"expired": True, "valid_until": None}, lambda n: "expired" not in n),
    ],
)
def test_clean_graph_never_trusts_a_field(change, check):
    raw = {"rev": "r1", "nodes": [kb_node("solo", "knowledge", "solo.md", **change)]}
    graph = clean_graph(raw)
    assert check(graph["nodes"][0])
    assert check_stored(graph) is graph


@pytest.mark.parametrize(
    ("valid_until", "today", "expired"),
    [
        ("2026-11-25", date(2026, 11, 26), True),
        ("2026-11-26", date(2026, 11, 26), False),
        ("2026-11-27", date(2026, 12, 27), True),
        (None, date(2099, 1, 1), False),
    ],
)
def test_expired_is_worked_out_on_the_day_the_view_is_built(valid_until, today, expired):
    # kb's own boolean is stale as soon as the day turns: only valid_until counts.
    node = kb_node("solo", "knowledge", "solo.md", valid_until=valid_until, expired=not expired)
    view = build_view(clean_graph({"nodes": [node]}), "all", [], [], today)
    assert view["nodes"][0]["expired"] is expired


@pytest.mark.parametrize("raw", [None, [], {"nodes": None}, {"nodes": {}}, "graph"])
def test_clean_graph_refuses_what_is_not_a_graph(raw):
    with pytest.raises(ValueError, match="not a graph"):
        clean_graph(raw)


def test_clean_graph_skips_nodes_without_a_valid_name():
    raw = {
        "nodes": [{"name": "Bad Name"}, {"title": "no name"}, "x", kb_node("ok", "memory", "ok.md")]
    }
    graph = clean_graph(raw)
    assert [n["name"] for n in graph["nodes"]] == ["ok"]
    assert graph["skipped"] == 3
    # Without a rev, kb's graph gets one from its content, the same each time.
    assert graph["rev"] == clean_graph(raw)["rev"]


def test_a_layout_still_building_has_no_places_and_no_groups():
    raw = kb_graph()
    raw["layout"]["status"] = "building"
    graph = clean_graph(raw)
    assert all(node["pos"] is None for node in graph["nodes"])
    assert graph["clusters"] == []
    raw["layout"] = {}
    for node in raw["nodes"]:
        node["pos"] = None
    assert clean_graph(raw)["layout"]["status"] == "building"


def test_the_view_filters_by_space_and_reindexes():
    graph = clean_graph(kb_graph())
    view = build_view(graph, "pro", PRO_TOPICS, PERSO_TOPICS, TODAY)
    assert [n["id"] for n in view["nodes"]] == [
        "acme-deploy-window",
        "acme-rollback",
        "router-wifi",
        "pr-watch-cadence",
    ]
    assert view["links"] == [[0, 1], [1, 0], [3, 1]]
    assert view["similar"] == [[0, 3, 0.72], [0, 2, 0.6]]
    assert [c["id"] for c in view["clusters"]] == ["c1"]
    assert view["clusters"][0]["size"] == 3
    assert view["clusters"][0]["spaces"] == {"pro": 3, "perso": 0}
    assert view["counts"] == {"notes": 4, "links": 3, "similar": 2, "dangling": 4, "skipped": 2}
    perso = build_view(graph, "perso", PRO_TOPICS, PERSO_TOPICS, TODAY)
    assert [n["id"] for n in perso["nodes"]] == ["wing-session-notes", "gear-list", "shared-name"]
    assert perso["links"] == [[0, 1]]


# --- GET /kb/graph -----------------------------------------------------------------------


async def test_the_graph_has_the_nodes_their_space_the_groups_and_the_facets(routes):
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == "no-store"
    body = answer.json()
    graph = body["graph"]
    assert graph["rev"] == "b3f1c2a9d0e4"
    assert graph["layout"] == {
        "method": "knn-force-3d",
        "version": 1,
        "status": "ready",
        "computed_at": "2026-11-26T14:30:00Z",
    }
    nodes = by_id(graph)
    assert nodes["acme-deploy-window"] == {
        "id": "acme-deploy-window",
        "title": "Acme deploys only on Tuesdays",
        "type": "decision",
        "space": "pro",
        "trust": "user",
        "root": "knowledge",
        "folder": "",
        "project": "knowledge",
        "topics": ["acme", "release"],
        "created": "2026-03-02",
        "valid_until": "2027-01-01",
        "expired": False,
        "chars": 400,
        "rev": "9f2c1ab04d11",
        "degree": 3,
        "weight": 1.0,
        "cluster": "c1",
        "pos": [0.1235, -0.5, 0.33],
    }
    assert {n["id"]: n["space"] for n in graph["nodes"]} == {
        "acme-deploy-window": "pro",  # topics in the Pro list
        "acme-rollback": "pro",  # memory of a repo
        "wing-session-notes": "perso",  # a Perso topic
        "router-wifi": "pro",  # its own space: wins over its Perso topic
        "pr-watch-cadence": "pro",  # a Pro term in its name
        "gear-list": "perso",
        "shared-name": "perso",  # nothing matches
    }
    assert graph["clusters"][1] == {
        "id": "c2",
        "label": "wingfoil",
        "topics": ["wingfoil"],
        "centroid": [-0.5, 0.1, 0.0],
        "radius": 0.1,
        "size": 2,
        "spaces": {"pro": 0, "perso": 2},
    }
    facets = graph["facets"]
    assert facets["types"] == {"fact": 5, "decision": 1, "howto": 1}
    assert facets["spaces"] == {"pro": 4, "perso": 3}
    assert facets["folders"][0] == {
        "root": "knowledge",
        "folder": "",
        "project": "knowledge",
        "notes": 5,
    }
    assert facets["folders"][-1] == {
        "root": "memory-repos",
        "folder": "github.com/acme/widgets",
        "project": "widgets",
        "notes": 1,
    }
    assert facets["topics"][0] == {"topic": "wingfoil", "notes": 2}
    assert graph["counts"] == {"notes": 7, "links": 5, "similar": 4, "dangling": 4, "skipped": 2}
    assert body["sources"] == {
        "kb": {
            "refreshed_at": "2026-11-26T14:29:00Z",
            "refreshed_by": "kb",
            "stale": False,
            "notes": 7,
            "errors": [],
        }
    }
    assert SECRET_ROOT not in answer.text and "rel_path" not in answer.text
    assert "body" not in answer.text


async def test_the_graph_is_asked_with_the_kb_token_only_on_the_internal_url(routes):
    await get(routes.app, "/kb/graph", routes.token)
    paths = sorted(path for path, _, _ in routes.fake.calls)
    assert paths == ["/graph", "/stats"]
    for _, _, headers in routes.fake.calls:
        assert headers["authorization"] == f"Bearer {KB_TOKEN}"
        assert headers["host"] == "kb:8800"


async def test_the_space_scope_filters_the_graph(routes):
    pro = (await get(routes.app, "/kb/graph?space=pro", routes.token)).json()["graph"]
    assert {n["space"] for n in pro["nodes"]} == {"pro"}
    assert pro["facets"]["spaces"] == {"pro": 4, "perso": 0}
    assert all(max(pair[:2]) < len(pro["nodes"]) for pair in pro["links"] + pro["similar"])
    perso = (await get(routes.app, "/kb/graph?space=perso", routes.token)).json()["graph"]
    assert {n["space"] for n in perso["nodes"]} == {"perso"}
    assert_error(await get(routes.app, "/kb/graph?space=work", routes.token), 400, "bad_request")


async def test_the_etag_covers_the_graph_its_scope_and_the_topic_lists(routes):
    first = await get(routes.app, "/kb/graph", routes.token)
    etag = first.headers["ETag"]
    assert etag == f'W/"b3f1c2a9d0e4-all-{routes.settings.rev()}-2026-11-26"'
    # Only the freshness moves: same tag, so the 80 KiB body is not sent again.
    routes.fake.stats["refreshed_at"] = START.timestamp()
    routes.clock.now += timedelta(minutes=2)
    again = await get(routes.app, "/kb/graph", routes.token, {"If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["ETag"] == etag
    pro = await get(routes.app, "/kb/graph?space=pro", routes.token, {"If-None-Match": etag})
    assert pro.status_code == 200
    # A change of the topic lists changes spaces, so it changes the tag.
    routes.settings.update({"kb_pro_topics": ["acme"]}, "d_test")
    moved = await get(routes.app, "/kb/graph", routes.token, {"If-None-Match": etag})
    assert moved.status_code == 200
    assert by_id(moved.json()["graph"])["pr-watch-cadence"]["space"] == "perso"


async def test_the_etag_moves_with_the_day_so_expired_is_never_stale(routes):
    routes.fake.graph["nodes"][0]["valid_until"] = "2026-11-27"
    first = await get(routes.app, "/kb/graph", routes.token)
    assert by_id(first.json()["graph"])["acme-deploy-window"]["expired"] is False
    routes.clock.now += timedelta(days=30)
    routes.fake.stats["refreshed_at"] = routes.clock.now.timestamp()
    later = await get(
        routes.app, "/kb/graph", routes.token, {"If-None-Match": first.headers["ETag"]}
    )
    assert later.status_code == 200 and later.headers["ETag"].endswith('-2026-12-26"')
    assert by_id(later.json()["graph"])["acme-deploy-window"]["expired"] is True


async def test_a_stale_copy_is_sent_again_to_an_app_that_holds_the_fresh_one(routes):
    fresh = await get(routes.app, "/kb/graph", routes.token)
    routes.fake.down = True
    routes.clock.now += timedelta(hours=3)
    stale = await get(
        routes.app, "/kb/graph", routes.token, {"If-None-Match": fresh.headers["ETag"]}
    )
    assert stale.status_code == 200 and stale.json()["sources"]["kb"]["stale"] is True
    assert stale.headers["ETag"] == fresh.headers["ETag"][:-1] + '-stale"'
    again = await get(
        routes.app, "/kb/graph", routes.token, {"If-None-Match": stale.headers["ETag"]}
    )
    assert again.status_code == 304
    routes.fake.down = False
    routes.fake.stats["refreshed_at"] = routes.clock.now.timestamp()
    routes.clock.now += timedelta(minutes=1)
    back = await get(
        routes.app, "/kb/graph", routes.token, {"If-None-Match": stale.headers["ETag"]}
    )
    assert back.status_code == 200 and back.headers["ETag"] == fresh.headers["ETag"]


async def test_the_graph_is_checked_with_kb_at_most_once_a_minute(routes):
    await get(routes.app, "/kb/graph", routes.token)
    routes.clock.now += timedelta(seconds=59)
    await get(routes.app, "/kb/graph", routes.token)
    assert routes.fake.count("/graph") == 1
    routes.clock.now += timedelta(seconds=1)
    await get(routes.app, "/kb/graph", routes.token)
    assert routes.fake.count("/graph") == 2
    last = [headers for path, _, headers in routes.fake.calls if path == "/graph"][-1]
    assert last["if-none-match"] == '"b3f1c2a9d0e4"'


async def test_a_new_graph_replaces_the_copy(routes):
    await get(routes.app, "/kb/graph", routes.token)
    routes.fake.graph["rev"] = "c0ffee000001"
    routes.fake.graph["nodes"][0]["title"] = "Acme deploys on Wednesdays now"
    routes.clock.now += timedelta(minutes=1)
    answer = await get(routes.app, "/kb/graph", routes.token)
    graph = answer.json()["graph"]
    assert graph["rev"] == "c0ffee000001"
    assert by_id(graph)["acme-deploy-window"]["title"] == "Acme deploys on Wednesdays now"
    assert answer.headers["ETag"].startswith('W/"c0ffee000001-all-')


async def test_requests_made_during_a_check_wait_for_it(routes):
    routes.fake.gate = asyncio.Event()
    calls = [asyncio.create_task(get(routes.app, "/kb/graph", routes.token)) for _ in range(3)]
    await asyncio.sleep(0.05)
    routes.fake.gate.set()
    answers = await asyncio.gather(*calls)
    assert [a.status_code for a in answers] == [200, 200, 200]
    assert routes.fake.count("/graph") == 1


async def test_kb_down_serves_the_stored_copy_as_stale(routes, caplog):
    await get(routes.app, "/kb/graph", routes.token)
    routes.fake.down = True
    routes.clock.now += timedelta(minutes=1)
    with caplog.at_level(logging.WARNING, logger="lineup_agent.hub_kb"):
        answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200
    kb = answer.json()["sources"]["kb"]
    assert kb["stale"] is True
    assert kb["refreshed_at"] == "2026-11-26T14:29:00Z"
    assert kb["errors"][0] == "kb did not answer (ConnectError)."
    assert any(e.startswith("kb stats:") for e in kb["errors"])
    assert "kb did not answer" in caplog.text
    # A failed check is not tried again at each request: the next one waits a minute.
    calls = routes.fake.count("/graph")
    await get(routes.app, "/kb/graph", routes.token)
    assert routes.fake.count("/graph") == calls
    # kb is back: the next check clears the errors.
    routes.fake.down = False
    routes.clock.now += timedelta(minutes=1)
    kb = (await get(routes.app, "/kb/graph", routes.token)).json()["sources"]["kb"]
    assert kb["stale"] is False and kb["errors"] == []


async def test_kb_down_with_nothing_stored_is_502(routes):
    routes.fake.down = True
    assert_error(await get(routes.app, "/kb/graph", routes.token), 502, "upstream")


@pytest.mark.parametrize(
    ("status", "message"),
    [(404, "no /graph route"), (500, "HTTP 500"), (503, "HTTP 503"), (401, "HTTP 401")],
)
async def test_kb_answering_no_graph_is_502(routes, status, message):
    routes.fake.graph_status = status
    body = assert_error(await get(routes.app, "/kb/graph", routes.token), 502, "upstream")
    assert message in body["detail"]


async def test_a_graph_the_hub_cannot_read_is_502(routes):
    routes.fake.graph = {"rev": "x", "nodes": "everything"}
    assert_error(await get(routes.app, "/kb/graph", routes.token), 502, "upstream")


async def test_numbers_too_large_for_a_float_are_dropped_not_a_500(routes):
    routes.fake.graph = {
        "rev": "x",
        "nodes": [{"name": "a", "chars": 10**400, "weight": 10**400, "pos": [10**400, 0, 0]}],
        "dangling": 10**400,
        "clusters": [{"id": "c1", "centroid": [0, 0, 0], "radius": 10**400}],
    }
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200, answer.text
    node = answer.json()["graph"]["nodes"][0]
    assert node["chars"] == 0 and node["weight"] == 0.0 and node["pos"] is None
    assert answer.json()["graph"]["counts"]["dangling"] == 0


async def test_a_graph_the_hub_cannot_read_keeps_the_stored_copy(routes, monkeypatch):
    await get(routes.app, "/kb/graph", routes.token)

    def broken(raw):
        raise OverflowError("int too large to convert to float")

    monkeypatch.setattr(hub_kb, "clean_graph", broken)
    routes.fake.graph = {**kb_graph(), "rev": "c0ffee000002"}
    routes.clock.now += timedelta(minutes=1)
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200 and answer.json()["graph"]["rev"] == "b3f1c2a9d0e4"
    assert answer.json()["sources"]["kb"]["errors"][0] == "kb answered a graph the hub cannot read."


async def test_the_freshness_says_stale_over_two_hours_and_carries_kbs_error(routes):
    routes.fake.stats = {
        "refreshed_at": (START - timedelta(hours=2, seconds=1)).timestamp(),
        "last_error": "git pull:\n fatal: unable to access the repo",
    }
    kb = (await get(routes.app, "/kb/graph", routes.token)).json()["sources"]["kb"]
    assert kb["stale"] is True
    assert kb["errors"] == ["kb: git pull: fatal: unable to access the repo"]


async def test_kb_never_refreshed_is_stale_with_no_time(routes):
    routes.fake.stats = {"refreshed_at": None, "last_error": ""}
    kb = (await get(routes.app, "/kb/graph", routes.token)).json()["sources"]["kb"]
    assert kb == {
        "refreshed_at": None,
        "refreshed_by": None,
        "stale": True,
        "notes": 7,
        "errors": [],
    }


@pytest.mark.parametrize(
    "refreshed_at", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00", "9999-12-31"]
)
async def test_a_refresh_time_at_the_datetime_bounds_is_not_a_500(routes, refreshed_at):
    routes.fake.stats = {"refreshed_at": refreshed_at, "last_error": ""}
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200, answer.text
    kb = answer.json()["sources"]["kb"]
    if refreshed_at == "9999-12-31":
        assert kb["refreshed_at"] == "9999-12-31T00:00:00Z"
    else:
        assert kb["refreshed_at"] is None and kb["stale"] is True


async def test_a_layout_still_building_is_served_without_places(routes):
    routes.fake.graph["layout"]["status"] = "building"
    graph = (await get(routes.app, "/kb/graph", routes.token)).json()["graph"]
    assert graph["layout"]["status"] == "building"
    assert all(node["pos"] is None for node in graph["nodes"])
    assert graph["clusters"] == []
    assert all(node["cluster"] is None for node in graph["nodes"])


async def test_the_stored_copy_outlives_a_restart_and_holds_no_path_nor_body(routes):
    await get(routes.app, "/kb/graph", routes.token)
    file = routes.hub_dir / GRAPH_FILE
    assert oct(file.stat().st_mode & 0o777) == "0o600"
    text = file.read_text()
    assert SECRET_ROOT not in text and "Deploys go out" not in text
    routes.fake.down = True
    restarted = make_map(routes.http, routes.hub_dir, routes.clock)
    restarted.load()
    routes.app.state.hub_kb = restarted
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200
    assert answer.json()["graph"]["rev"] == "b3f1c2a9d0e4"
    assert answer.json()["sources"]["kb"]["refreshed_at"] == "2026-11-26T14:29:00Z"
    assert answer.json()["sources"]["kb"]["stale"] is True


def stored_copy() -> dict[str, Any]:
    return {"version": hub_kb.STORE_VERSION, "graph": clean_graph(kb_graph()), "kb": {}}


def damaged(change: Callable[[dict[str, Any]], None]) -> str:
    saved = stored_copy()
    change(saved)
    return json.dumps(saved)


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '{"version": 9}',
        '{"version": 2}',
        '{"version": 2, "graph": {"nodes": [{"title": "x"}]}}',
        '{"version": 2, "graph": {"nodes": []}}',
        damaged(lambda s: s.update(version=1)),
        damaged(lambda s: s["graph"].pop("rev")),
        damaged(lambda s: s["graph"]["nodes"][0].pop("valid_until")),
        damaged(lambda s: s["graph"]["nodes"][0].update(expired=False)),
        damaged(lambda s: s["graph"]["nodes"][0].update(pos=[1, 2])),
        damaged(lambda s: s["graph"]["nodes"][1].update(name="acme-deploy-window")),
        damaged(lambda s: s["graph"]["links"].append([0, 99])),
        damaged(lambda s: s["graph"]["similar"].append([0, 1])),
        damaged(lambda s: s["graph"]["clusters"].append({"id": "c9"})),
        damaged(lambda s: s["graph"].update(skipped=-1)),
        damaged(lambda s: s["graph"]["layout"].update(status="done")),
        damaged(lambda s: s.update(kb=None, graph=[])),
    ],
)
async def test_an_unreadable_stored_copy_starts_empty(routes, caplog, content):
    routes.hub_dir.mkdir(parents=True, exist_ok=True)
    (routes.hub_dir / GRAPH_FILE).write_text(content)
    kb = make_map(routes.http, routes.hub_dir, routes.clock)
    with caplog.at_level(logging.WARNING, logger="lineup_agent.hub_kb"):
        kb.load()
    assert "unreadable" in caplog.text
    assert kb.freshness()["notes"] is None
    # The agent starts, and the next request reads kb's graph as if nothing was stored.
    routes.app.state.hub_kb = kb
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200 and answer.json()["graph"]["rev"] == "b3f1c2a9d0e4"


async def test_a_sound_stored_copy_loads(routes):
    routes.hub_dir.mkdir(parents=True, exist_ok=True)
    (routes.hub_dir / GRAPH_FILE).write_text(json.dumps(stored_copy()))
    kb = make_map(routes.http, routes.hub_dir, routes.clock)
    kb.load()
    assert kb.freshness()["notes"] == 7


async def test_a_stored_copy_is_rewritten_only_when_something_changed(routes, monkeypatch):
    writes = []
    real = hub_kb.write_atomically
    monkeypatch.setattr(hub_kb, "write_atomically", lambda f, p: (writes.append(f), real(f, p)))
    await get(routes.app, "/kb/graph", routes.token)
    routes.clock.now += timedelta(minutes=1)
    await get(routes.app, "/kb/graph", routes.token)
    assert len(writes) == 1
    routes.fake.stats["refreshed_at"] = START.timestamp()
    routes.clock.now += timedelta(minutes=1)
    await get(routes.app, "/kb/graph", routes.token)
    assert len(writes) == 2


# --- Who may call --------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/kb/graph", "/kb/notes/acme-deploy-window", "/kb/search?q=x"])
async def test_kb_routes_are_for_paired_apps_only(routes, path):
    assert_error(await get(routes.app, path, None), 401, "unauthorized")
    assert_error(await get(routes.app, path, "hub_" + "x" * 43), 401, "unauthorized")
    assert_error(await get(routes.app, path, routes.uploader), 403, "forbidden")
    assert routes.fake.calls == []


@pytest.mark.parametrize("path", ["/kb/graph", "/kb/notes/acme-deploy-window", "/kb/search?q=x"])
async def test_kb_routes_answer_404_without_kb(routes, path):
    routes.app.state.hub_kb = None
    body = assert_error(await get(routes.app, path, routes.token), 404, "not_found")
    assert "knowledge base" in body["detail"]


# --- GET /kb/notes/{id} -------------------------------------------------------------------


async def test_a_note_with_its_links_neighbours_and_topics(routes):
    answer = await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["note"] == {
        "id": "acme-deploy-window",
        "title": "Acme deploys only on Tuesdays",
        "type": "decision",
        "space": "pro",
        "trust": "user",
        "source": "session:abc123",
        "root": "knowledge",
        "folder": "",
        "project": "knowledge",
        "topics": ["acme", "release"],
        "created": "2026-03-02",
        "valid_from": None,
        "valid_until": "2027-01-01",
        "expired": False,
        "rev": "9f2c1ab04d11",
        "body": "Deploys go out on Tuesdays. See [[acme-rollback]] and [[old-runbook]].",
        "truncated": False,
    }
    rollback = {
        "id": "acme-rollback",
        "title": "Acme rollback",
        "type": "howto",
        "space": "pro",
        "expired": False,
    }
    assert body["links"]["out"] == [rollback]
    # Sorted by title; a note kb knows but the graph does not yet still shows.
    assert body["links"]["in"] == [
        rollback,
        {
            "id": "shared-name",
            "title": "Knowledge copy",
            "type": "fact",
            "space": "perso",
            "expired": False,
        },
        {
            "id": "fresh-note",
            "title": "Not in the graph yet",
            "type": "event",
            "space": "perso",
            "expired": False,
        },
    ]
    assert body["links"]["missing"] == ["old-runbook"]
    # Best first, 0.55 and over only.
    assert [(s["note"]["id"], s["score"]) for s in body["similar"]] == [
        ("pr-watch-cadence", 0.72),
        ("router-wifi", 0.6),
    ]
    assert body["same_topic"] == [
        {
            "topic": "acme",
            "notes": [
                {
                    "id": "acme-contacts",
                    "title": "Acme contacts",
                    "type": "fact",
                    "space": "pro",
                    "expired": False,
                }
            ],
        },
        {
            "topic": "release",
            "notes": [
                {
                    "id": "release-train",
                    "title": "Release train",
                    "type": "fact",
                    "space": "pro",
                    "expired": False,
                }
            ],
        },
    ]
    assert SECRET_ROOT not in answer.text
    kb_calls = {path: params for path, params, _ in routes.fake.calls}
    assert kb_calls["/related"] == {"name": ["acme-deploy-window"], "depth": ["1"]}


async def test_a_notes_etag_follows_its_rev_the_graph_and_the_topic_lists(routes):
    first = await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)
    etag = first.headers["ETag"]
    assert etag == f'W/"9f2c1ab04d11-b3f1c2a9d0e4-{routes.settings.rev()}-2026-11-26"'
    again = await get(
        routes.app, "/kb/notes/acme-deploy-window", routes.token, {"If-None-Match": etag}
    )
    assert again.status_code == 304


async def test_a_note_is_limited_to_200_kib(routes):
    routes.fake.notes["acme-deploy-window"]["body"] = "é" * BODY_LIMIT
    note = (await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)).json()["note"]
    assert note["truncated"] is True
    assert len(note["body"].encode()) <= BODY_LIMIT
    assert note["body"] == "é" * (BODY_LIMIT // 2)


def test_truncated_body_never_cuts_a_character():
    assert truncated_body("abc") == ("abc", False)
    body, cut = truncated_body("a" + "é" * BODY_LIMIT)
    assert cut and len(body.encode()) <= BODY_LIMIT and body.endswith("é")
    assert truncated_body("a\ud800b") == ("a?b", False)


@pytest.mark.parametrize("graph_status", [None, 500])
async def test_a_body_with_a_lone_surrogate_is_not_a_500(routes, graph_status):
    routes.fake.graph_status = graph_status
    note = kb_note("fresh-note", body="Half a pair: \ud800 here.")
    routes.fake.raw["/notes/fresh-note"] = json.dumps(note).encode()
    answer = await get(routes.app, "/kb/notes/fresh-note", routes.token)
    assert answer.status_code == 200, answer.text
    assert answer.json()["note"]["body"] == "Half a pair: ? here."
    assert len(answer.json()["note"]["rev"]) == 12


async def test_a_graph_with_a_lone_surrogate_is_served_and_stored(routes):
    graph = kb_graph()
    graph["nodes"][0]["title"] = "Half \ud800 a pair"
    graph["nodes"][0]["topics"] = ["acme", "pa\udfffir"]
    graph["clusters"][0]["label"] = "acme \ud800"
    graph["nodes"][1]["extra"] = {"space": "pro\ud800"}
    routes.fake.raw["/graph"] = json.dumps(graph).encode()
    answer = await get(routes.app, "/kb/graph", routes.token)
    assert answer.status_code == 200, answer.text
    assert "\ud800" not in answer.text and "\udfff" not in answer.text
    stored = json.loads((routes.hub_dir / "kb-graph.json").read_text(encoding="utf-8"))
    assert stored["version"] == 2


async def test_an_unknown_note_is_404(routes):
    body = assert_error(
        await get(routes.app, "/kb/notes/nobody-wrote-this", routes.token), 404, "not_found"
    )
    assert body["detail"] == "Unknown note."


@pytest.mark.parametrize(
    "name", ["Acme", "-acme", "acme%20deploy", "acme%2F..%2Fstats", "a" * 201, "%2E%2E", "acme$"]
)
async def test_a_name_kb_would_refuse_is_404_without_asking_kb(routes, name):
    answer = await get(routes.app, f"/kb/notes/{name}", routes.token)
    assert answer.status_code == 404
    assert not any(path.startswith("/notes") for path, _, _ in routes.fake.calls)


async def test_a_note_while_kb_is_down_is_502(routes):
    await get(routes.app, "/kb/graph", routes.token)
    routes.fake.down = True
    answer = await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)
    assert_error(answer, 502, "upstream")


async def test_a_note_the_graph_does_not_have_yet(routes):
    routes.fake.notes["fresh-note"] = kb_note(
        "fresh-note",
        title="Fresh",
        topics=["wingfoil"],
        valid_until="2026-01-01",
        trust="third-party",
        source="",
    )
    answer = await get(routes.app, "/kb/notes/fresh-note", routes.token)
    note = answer.json()["note"]
    assert note["root"] == "" and note["folder"] == ""
    assert note["space"] == "perso"
    assert note["expired"] is True
    assert note["trust"] == "third-party" and note["source"] is None
    assert len(note["rev"]) == 12
    assert answer.json()["similar"] == []
    # Its neighbours come from kb: the tag is the body's hash, not a graph rev.
    assert not answer.headers["ETag"].startswith('W/"' + note["rev"])


async def test_a_note_still_answers_while_the_graph_is_unavailable(routes):
    routes.fake.graph_status = 500
    answer = await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)
    assert answer.status_code == 200
    assert answer.json()["note"]["space"] == "pro"
    assert answer.json()["similar"] == []


@pytest.mark.parametrize(
    ("root", "rel_path", "extra", "topics", "space"),
    [
        ("knowledge", "home-router.md", {"space": "pro"}, ["home"], "pro"),
        ("knowledge", "acme-notes.md", {"space": "perso"}, ["acme"], "perso"),
        ("memory-repos", "github.com/acme/widgets/x.md", {}, ["release"], "pro"),
        ("memory-folders", "Portal/x.md", {}, [], "perso"),
        ("memory", "x.md", {}, ["wingfoil"], "perso"),
    ],
)
async def test_a_note_outside_the_graph_follows_kbs_root_and_front_matter(
    routes, root, rel_path, extra, topics, space
):
    routes.fake.graph_status = 500
    routes.fake.notes["fresh-note"] = kb_note(
        "fresh-note", root=root, rel_path=rel_path, extra=extra, topics=topics, rev="0a1b2c3d4e5f"
    )
    note = (await get(routes.app, "/kb/notes/fresh-note", routes.token)).json()["note"]
    assert note["space"] == space and note["root"] == root
    assert note["folder"] == rel_path.rpartition("/")[0] and note["rev"] == "0a1b2c3d4e5f"


async def test_a_note_outside_the_graph_takes_its_look_alikes_from_kb(routes):
    routes.fake.notes["fresh-note"] = kb_note("fresh-note")
    related = kb_related()
    related["nodes"] += [
        {"name": "gear-list", "title": "Gear", "type": "fact", "via": "reads like 0.81"},
        {"name": "acme-rollback-2", "title": "Twin", "type": "fact", "via": "reads like 0.90"},
        {"name": "far-away", "title": "Far", "type": "fact", "via": "reads like 0.40"},
        {"name": "odd", "title": "Odd", "type": "fact", "via": "reads like a lot"},
        {"name": ["not", "a", "name"], "via": "link"},
        "not a node",
    ]
    routes.fake.related = related
    body = (await get(routes.app, "/kb/notes/fresh-note", routes.token)).json()
    assert [(s["note"]["id"], s["score"]) for s in body["similar"]] == [
        ("acme-rollback-2", 0.9),
        ("gear-list", 0.81),
    ]
    # gear-list is in the graph: its ref comes from there, expired by its valid_until.
    assert body["similar"][1]["note"]["expired"] is True


async def test_refs_outside_the_graph_take_their_space_and_expiry_from_kb(routes):
    related = kb_related()
    for node in related["nodes"]:
        if node["name"] == "fresh-note":
            node.update(valid_until="2020-01-01", root="memory-repos", extra={"space": "pro"})
        if node["name"] == "acme-contacts":
            node.update(extra={"space": "perso"})
    routes.fake.related = related
    body = (await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)).json()
    fresh = next(r for r in body["links"]["in"] if r["id"] == "fresh-note")
    assert fresh["expired"] is True and fresh["space"] == "pro"
    assert body["same_topic"][0]["notes"][0]["space"] == "perso"


async def test_a_namesake_of_a_graph_node_is_not_mixed_with_it(routes):
    # kb's file of that name is another one than the graph's node (another root).
    routes.fake.notes["acme-deploy-window"] = kb_note(
        "acme-deploy-window",
        title="Another file",
        root="memory-folders",
        rel_path="Portal/acme-deploy-window.md",
        rev="ffffffffffff",
    )
    answer = await get(routes.app, "/kb/notes/acme-deploy-window", routes.token)
    note = answer.json()["note"]
    assert note["title"] == "Another file" and note["root"] == "memory-folders"
    assert note["folder"] == "Portal" and note["project"] == "Portal"
    assert note["rev"] == "ffffffffffff"
    assert note["space"] == "pro"
    # The graph's look-alikes belong to the other file: none are shown.
    assert answer.json()["similar"] == []
    assert not answer.headers["ETag"].startswith('W/"ffffffffffff-')


async def test_a_note_of_another_space_is_404_and_its_body_never_fetched(routes):
    routes.fake.notes["wing-session-notes"] = kb_note("wing-session-notes", topics=["wingfoil"])
    answer = await get(routes.app, "/kb/notes/wing-session-notes?space=pro", routes.token)
    assert assert_error(answer, 404, "not_found")["detail"] == "Unknown note."
    assert routes.fake.count("/notes/wing-session-notes") == 0
    assert "wing" not in answer.text.lower()
    for space in ("all", "perso"):
        answer = await get(routes.app, f"/kb/notes/wing-session-notes?space={space}", routes.token)
        assert answer.status_code == 200 and answer.json()["note"]["space"] == "perso"


async def test_a_note_in_the_space_asked_shows_only_neighbours_of_that_space(routes):
    answer = await get(routes.app, "/kb/notes/acme-deploy-window?space=pro", routes.token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["note"]["space"] == "pro" and body["note"]["body"].startswith("Deploys")
    assert [r["id"] for r in body["links"]["in"]] == ["acme-rollback"]
    assert {r["note"]["space"] for r in body["similar"]} == {"pro"}
    assert {r["space"] for group in body["same_topic"] for r in group["notes"]} == {"pro"}
    perso = await get(routes.app, "/kb/notes/acme-deploy-window?space=perso", routes.token)
    assert_error(perso, 404, "not_found")
    assert routes.fake.count("/notes/acme-deploy-window") == 1


async def test_same_topic_drops_a_topic_left_with_no_fiche_of_the_space(routes):
    related = kb_related()
    for node in related["nodes"]:
        if node["name"] == "acme-contacts":
            node.update(extra={"space": "perso"})
    routes.fake.related = related
    body = (await get(routes.app, "/kb/notes/acme-deploy-window?space=pro", routes.token)).json()
    assert [group["topic"] for group in body["same_topic"]] == ["release"]


async def test_a_note_the_graph_does_not_hold_is_404_with_a_space(routes):
    routes.fake.notes["fresh-note"] = kb_note("fresh-note", extra={"space": "pro"})
    answer = await get(routes.app, "/kb/notes/fresh-note?space=pro", routes.token)
    assert_error(answer, 404, "not_found")
    assert routes.fake.count("/notes/fresh-note") == 0
    assert (await get(routes.app, "/kb/notes/fresh-note", routes.token)).status_code == 200


async def test_a_note_whose_fresh_file_left_the_space_is_404(routes):
    routes.fake.notes["acme-deploy-window"] = kb_note(
        "acme-deploy-window", extra={"space": "perso"}, rev="ffffffffffff"
    )
    answer = await get(routes.app, "/kb/notes/acme-deploy-window?space=pro", routes.token)
    assert_error(answer, 404, "not_found")
    assert "Deploys" not in answer.text


@pytest.mark.parametrize("space", ["work", "PRO", "pro,perso"])
async def test_a_note_with_an_unknown_space_is_400(routes, space):
    answer = await get(routes.app, f"/kb/notes/acme-deploy-window?space={space}", routes.token)
    assert_error(answer, 400, "bad_request")
    assert routes.fake.count("/notes/acme-deploy-window") == 0


# --- GET /kb/search ----------------------------------------------------------------------


def hit(name: str, **extra: Any) -> dict[str, Any]:
    out = {
        "path": f"{SECRET_ROOT}/knowledge/{name}.md",
        "name": name,
        "title": name,
        "type": "fact",
        "trust": "user",
        "score": 0.0327869,
        "snippet": "[Deploys] go out on [Tuesdays].",
        "marks": [[0, 9], [20, 30]],
        "topics": [],
        "valid_until": None,
        "source": "",
        "root": "knowledge",
        "extra": {},
    }
    out.update(extra)
    return out


async def test_search_proxies_kb_and_resolves_hits_in_the_graph(routes):
    routes.fake.hits = [
        hit("acme-deploy-window"),
        hit("wing-session-notes", snippet="plain semantic text, « cited » [x]", marks=[]),
        hit(
            "unknown-yet",
            topics=["acme"],
            valid_until="2026-01-01",
            type="event",
            trust="third-party",
        ),
        hit("acme-deploy-window"),
        hit("Bad Name"),
    ]
    answer = await get(routes.app, "/kb/search?q=deploy+tuesday", routes.token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["q"] == "deploy tuesday"
    assert body["hits"] == [
        {
            "id": "acme-deploy-window",
            "title": "Acme deploys only on Tuesdays",
            "type": "decision",
            "space": "pro",
            "expired": False,
            "trust": "user",
            "score": 0.0328,
            "snippet": "«Deploys» go out on «Tuesdays».",
        },
        {
            "id": "wing-session-notes",
            "title": "Wing session notes",
            "type": "fact",
            "space": "perso",
            "expired": False,
            "trust": "user",
            "score": 0.0328,
            "snippet": "plain semantic text, “ cited ” [x]",
        },
        {
            "id": "unknown-yet",
            "title": "unknown-yet",
            "type": "event",
            "space": "pro",
            "expired": True,
            "trust": "third-party",
            "score": 0.0328,
            "snippet": "«Deploys» go out on «Tuesdays».",
        },
    ]
    assert SECRET_ROOT not in answer.text
    params = next(params for path, params, _ in routes.fake.calls if path == "/search")
    assert params == {"q": ["deploy tuesday"], "n": ["12"], "mode": ["auto"]}


async def test_a_hit_carries_its_trust_from_the_graph_else_from_kb(routes):
    routes.fake.graph["nodes"][4]["trust"] = "agent"
    routes.fake.hits = [
        hit("pr-watch-cadence", root="memory", trust="third-party"),
        hit("mail-from-a-shop", trust="third-party"),
        hit("unknown-trust", trust="root"),
        hit("no-trust", trust=None),
    ]
    hits = (await get(routes.app, "/kb/search?q=x", routes.token)).json()["hits"]
    assert [(h["id"], h["trust"]) for h in hits] == [
        ("pr-watch-cadence", "agent"),
        ("mail-from-a-shop", "third-party"),
        ("unknown-trust", None),
        ("no-trust", None),
    ]


async def test_search_passes_the_filters_on(routes):
    path = "/kb/search?q=x&limit=3&type=decision&type=howto&type=decision&expired=1&mode=text"
    await get(routes.app, path, routes.token)
    params = next(params for p, params, _ in routes.fake.calls if p == "/search")
    assert params == {
        "q": ["x"],
        "n": ["3"],
        "mode": ["text"],
        "type": ["decision", "howto"],
        "all": ["1"],
    }


async def test_search_in_one_space_asks_kb_for_more_and_keeps_the_limit(routes):
    routes.fake.hits = [
        hit(n) for n in ("wing-session-notes", "acme-deploy-window", "gear-list", "acme-rollback")
    ]
    body = (await get(routes.app, "/kb/search?q=x&space=pro&limit=1", routes.token)).json()
    assert [h["id"] for h in body["hits"]] == ["acme-deploy-window"]
    params = next(params for p, params, _ in routes.fake.calls if p == "/search")
    assert params["n"] == ["30"]
    body = (await get(routes.app, "/kb/search?q=x&space=perso", routes.token)).json()
    assert [h["id"] for h in body["hits"]] == ["wing-session-notes", "gear-list"]


async def test_a_hit_outside_the_graph_follows_kbs_root_and_front_matter(routes):
    routes.fake.hits = [
        hit("widgets-deploy", root="memory-repos", topics=["release"]),
        hit("acme-at-home", topics=["acme"], extra={"space": "perso"}),
        hit("home-router", topics=["home"], extra={"space": "pro"}),
        hit("old-note", topics=["home"], valid_until="2026-11-25"),
    ]
    pro = (await get(routes.app, "/kb/search?q=x&space=pro", routes.token)).json()
    assert [h["id"] for h in pro["hits"]] == ["widgets-deploy", "home-router"]
    perso = (await get(routes.app, "/kb/search?q=x&space=perso", routes.token)).json()
    assert [(h["id"], h["expired"]) for h in perso["hits"]] == [
        ("acme-at-home", False),
        ("old-note", True),
    ]


async def test_a_hit_from_a_namesake_in_another_root_is_left_out(routes):
    # Its id would open the graph's file (memory-repos), not this one.
    routes.fake.hits = [
        hit("acme-rollback", root="memory-folders", title="Folder copy"),
        hit("acme-rollback", root="memory-repos"),
    ]
    body = (await get(routes.app, "/kb/search?q=x", routes.token)).json()
    assert [(h["id"], h["title"], h["type"]) for h in body["hits"]] == [
        ("acme-rollback", "Acme rollback", "howto")
    ]
    routes.fake.hits = [hit("acme-rollback", root="memory-folders", title="Folder copy")]
    assert (await get(routes.app, "/kb/search?q=y", routes.token)).json()["hits"] == []


async def test_search_takes_up_to_20_types(routes):
    many = "".join(f"&type=t{i}" for i in range(20))
    assert (await get(routes.app, f"/kb/search?q=x{many}", routes.token)).status_code == 200
    answer = await get(routes.app, f"/kb/search?q=x{many}&type=fact", routes.token)
    assert_error(answer, 400, "bad_request")
    assert routes.fake.count("/search") == 1


@pytest.mark.parametrize(
    "query",
    [
        "",
        "q=",
        "q=%20%20",
        "q=" + "x" * 201,
        "q=x&limit=0",
        "q=x&limit=31",
        "q=x&limit=ten",
        "q=x&limit=-1",
        "q=x&limit=%C2%B2",
        "q=x&limit=%D9%A3",
        "q=x&limit=010",
        "q=x&expired=2",
        "q=x&mode=fuzzy",
        "q=x&space=work",
        "q=x&type=Decision",
        "q=x&type=",
    ],
)
async def test_search_checks_its_query(routes, query):
    assert_error(await get(routes.app, f"/kb/search?{query}", routes.token), 400, "bad_request")
    assert routes.fake.count("/search") == 0


async def test_search_with_200_characters_is_fine(routes):
    answer = await get(routes.app, "/kb/search?q=" + "x" * 200, routes.token)
    assert answer.status_code == 200


async def test_search_while_kb_is_down_is_502(routes):
    routes.fake.down = True
    assert_error(await get(routes.app, "/kb/search?q=x", routes.token), 502, "upstream")


async def test_search_without_hits_from_kb_is_502(routes):
    routes.fake.hits = None  # type: ignore[assignment]
    assert_error(await get(routes.app, "/kb/search?q=x", routes.token), 502, "upstream")


@pytest.mark.parametrize(
    ("raw", "marks", "shown"),
    [
        ("[Deploys] go out", [[0, 9]], "«Deploys» go out"),
        ("« déjà » [vu]", [[9, 13]], "“ déjà ” «vu»"),
        # Only kb's marks are marks: the note's own brackets stay as written.
        ("- [ ] [checked] with the team", [[6, 15]], "- [ ] «checked» with the team"),
        ("array[0] and [1] and [ ]", [], "array[0] and [1] and [ ]"),
        ("see [[acme-[deploy]-window]]", [[11, 19]], "see [[acme-«deploy»-window]]"),
        ("a [link](https://example.org)", None, "a [link](https://example.org)"),
        # An older kb sends no marks: plain text, never a guess.
        ("[Deploys] go out", None, "[Deploys] go out"),
        # Marks that do not fit the text are all ignored.
        ("[Deploys] go out", [[1, 9]], "[Deploys] go out"),
        ("[Deploys] go out", [[0, 99]], "[Deploys] go out"),
        ("[a] [b]", [[4, 7], [0, 3]], "[a] [b]"),
        ("[a] [b]", [[0, True]], "[a] [b]"),
        ("[a] [b]", "0-3", "[a] [b]"),
        ("two\n lines", [], "two lines"),
        (None, [], ""),
    ],
)
def test_snippet_marks(raw, marks, shown):
    assert snippet(raw, marks) == shown


def test_a_long_snippet_is_cut_and_closes_its_mark():
    raw = "x" * 290 + " [deploy" + "y" * 40 + "]"
    text = snippet(raw, [[291, len(raw)]])
    assert len(text) <= 300 and text.endswith("»…")


# --- POST /refresh -------------------------------------------------------------------------


async def test_refresh_reads_kbs_graph_now(routes):
    await get(routes.app, "/kb/graph", routes.token)
    answer = await post(routes.app, "/refresh", routes.token, {"sources": ["kb"]})
    assert answer.status_code == 202, answer.text
    body = answer.json()
    assert body["refreshing"] == ["kb"] and body["pending"] == []
    assert body["sources"]["kb"]["refreshed_by"] == "kb"
    # Within the minute, yet asked again.
    assert routes.fake.count("/graph") == 2


async def test_refresh_with_kb_down_says_so_without_failing(routes):
    routes.fake.down = True
    body = (await post(routes.app, "/refresh", routes.token, {"sources": ["kb"]})).json()
    assert body["refreshing"] == ["kb"]
    assert body["sources"]["kb"]["stale"] is True
    assert body["sources"]["kb"]["errors"][0] == "kb did not answer (ConnectError)."


async def test_refresh_without_kb_skips_it(routes):
    routes.app.state.hub_kb = None
    routes.app.state.hub_refreshers = {}
    body = (await post(routes.app, "/refresh", routes.token, {"sources": ["kb"]})).json()
    assert body == {"refreshing": [], "skipped": {"kb": "not_configured"}, "pending": []}


# --- Wiring ----------------------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "NOTES_REPO", "HUB_KB_PRO_TOPICS", "HUB_KB_PERSO_TOPICS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", AGENT_TOKEN)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    monkeypatch.delenv("KB_URL", raising=False)
    monkeypatch.delenv("KB_TOKEN", raising=False)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_the_agent_serves_the_kb_routes_only_with_kb_set(env, monkeypatch):
    with TestClient(main.app) as client:
        _, token = pair(client)
        assert main.app.state.hub_kb is None
        assert_error(client.get(f"{BASE}/kb/graph", headers=bearer(token)), 404, "not_found")
        assert "kb" not in client.get(f"{BASE}/about").json()["features"]
    monkeypatch.setenv("KB_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("KB_TOKEN", KB_TOKEN)
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        assert isinstance(main.app.state.hub_kb, KnowledgeMap)
        features = client.get(f"{BASE}/about").json()["features"]
        assert {"kb", "knowledge"} <= set(features)
        assert main.app.state.hub_refreshers["kb"] is main.app.state.hub_kb
        # Nothing listens there: no stored graph, so the map is unavailable.
        assert_error(client.get(f"{BASE}/kb/graph", headers=bearer(token)), 502, "upstream")


@pytest.mark.parametrize(
    "content", ['{"version":2,"graph":{"nodes":[{"title":"x"}]}}', '{"version":2,"graph":{}}']
)
def test_a_damaged_stored_graph_never_stops_the_agent(env, monkeypatch, content):
    (env / "hub").mkdir(parents=True, exist_ok=True)
    (env / "hub" / GRAPH_FILE).write_text(content)
    monkeypatch.setenv("KB_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("KB_TOKEN", KB_TOKEN)
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        _, token = pair(client)
        assert_error(client.get(f"{BASE}/kb/graph", headers=bearer(token)), 502, "upstream")


def test_the_topic_seeds_come_from_the_environment(env, monkeypatch):
    monkeypatch.setenv("HUB_KB_PRO_TOPICS", "Acme, release ,acme")
    monkeypatch.setenv("HUB_KB_PERSO_TOPICS", "")
    get_settings.cache_clear()
    with TestClient(main.app) as client:
        _, token = pair(client)
        body = client.get(f"{BASE}/settings", headers=bearer(token)).json()
    assert body["kb_pro_topics"] == ["acme", "release"]
    assert body["kb_perso_topics"] == []


def test_the_topic_lists_start_empty():
    assert Settings.model_fields["hub_kb_pro_topics"].default == []
    assert Settings.model_fields["hub_kb_perso_topics"].default == []
