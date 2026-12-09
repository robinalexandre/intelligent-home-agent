"""The knowledge map (docs/hub-api.md §14): the graph of the knowledge base's fiches with
their places in 3D, one fiche with its neighbours, and search.

The ``kb`` container computes everything (index, embeddings, layout, groups); the hub is a
thin authenticated proxy to it over the internal network (``KB_URL``, ``KB_TOKEN``). It
keeps kb's last graph in memory and in ``<HUB_DIR>/kb-graph.json``, revalidated with kb at
most once a minute, so the map still opens while kb is down. kb's absolute paths never
reach an answer or the stored copy, and a fiche's body never reaches the graph, the stored
copy or a log line.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    bad_request,
    folded,
    not_found,
    respond,
)
from lineup_agent.hub_cache import write_atomically
from lineup_agent.hub_space import (
    SPACES,
    Scope,
    SpaceScope,
    SpaceSettings,
    in_scope,
    space_of,
    space_settings,
)
from lineup_agent.hub_store import iso

log = logging.getLogger(__name__)

GRAPH_FILE = "kb-graph.json"
# 2: nodes no longer keep kb's ``expired``, worked out from ``valid_until`` when served.
STORE_VERSION = 2
# kb's roots in the order a duplicate name is settled: the first one keeps the name.
ROOTS = ("knowledge", "memory", "assistant", "memory-repos", "memory-folders")
# kb names a root after its folder: the assistant's own notes, kept in a folder "facts",
# are the root "facts" there, served as "assistant".
KB_ROOT_NAMES = {"facts": "assistant"}
# kb's own name pattern, checked before a name is put in an upstream URL.
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,199}")
TYPE = re.compile(r"[a-z][a-z0-9_-]{0,39}")
TRUSTS = ("user", "agent", "third-party")
MODES = ("auto", "text", "hybrid")
REVALIDATE_AFTER = timedelta(seconds=60)
STALE_AFTER = timedelta(hours=2)
GRAPH_TIMEOUT = 5.0
NOTE_TIMEOUT = 5.0
SEARCH_TIMEOUT = 8.0
BODY_LIMIT = 200 * 1024
SIMILAR_MIN = 0.55
SIMILAR_LIMIT = 5
SAME_TOPICS = 3
SAME_TOPIC_NOTES = 8
QUERY_LIMIT = 200
SEARCH_DEFAULT = 12
SEARCH_MAX = 30
SEARCH_TYPES_MAX = 20
SNIPPET_CHARS = 300
TITLE_CHARS = 300
TOPIC_CHARS = 60
TOPICS_PER_NOTE = 30
TOPIC_FACETS = 100
MAX_ERRORS = 5
ERROR_CHARS = 300
VIEWS_KEPT = 8
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_REV = re.compile(r"[A-Za-z0-9._-]{1,64}")
_CLUSTER = re.compile(r"[A-Za-z0-9._-]{1,40}")
_LIMIT = re.compile(r"[0-9]{1,2}")
_READS_LIKE = re.compile(r"reads like ([01](?:\.[0-9]{1,6})?)")
MARKS_KEPT = 40


def note_space(
    node: Mapping[str, Any],
    pro_topics: Iterable[str],
    perso_topics: Iterable[str],
    pro_kinds: Iterable[str] = (),
    pro_roots: Iterable[str] = (),
) -> str:
    """A fiche's space (API §3): its own ``space:``, then ``pro_kinds``, then
    ``pro_roots``, then the topics."""
    return space_of(
        "note",
        node,
        pro_kinds=pro_kinds,
        pro_topics=pro_topics,
        perso_topics=perso_topics,
        pro_roots=pro_roots,
    )


def kb_rules(settings: SpaceSettings) -> tuple[list[str], list[str], list[str], list[str]]:
    """The Pro topics, the Perso topics, the kinds always Pro and the roots always Pro, as
    ``note_space`` takes them."""
    pro, perso = settings.kb_topics()
    return pro, perso, settings.pro_kinds(), list(settings.kb_pro_roots)


class KbUnavailable(Exception):
    """kb did not answer, or answered something the hub cannot use."""


def utcnow() -> datetime:
    return datetime.now(UTC)


# --- Cleaning kb's answers ---------------------------------------------------------------


def _text(value: Any, limit: int = TITLE_CHARS) -> str:
    return folded(value)[:limit] if isinstance(value, str) else ""


def _day(value: Any) -> str | None:
    if isinstance(value, str) and _DAY.match(value.strip()):
        return value.strip()[:10]
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _count(value: Any) -> int:
    number = _number(value)
    return max(0, int(number)) if number is not None else 0


def _point(value: Any) -> list[float] | None:
    if not isinstance(value, list | tuple) or len(value) != 3:
        return None
    numbers = [_number(v) for v in value]
    if any(n is None for n in numbers):
        return None
    return [round(n, 4) for n in numbers if n is not None]


def _topics(value: Any) -> list[str]:
    topics: list[str] = []
    for item in value if isinstance(value, list) else []:
        topic = _text(item, TOPIC_CHARS).lower()
        if topic and topic not in topics:
            topics.append(topic)
    return topics[:TOPICS_PER_NOTE]


def _folder(rel_path: Any) -> str:
    """The folder of a note inside its root (``github.com/acme/widgets``), from kb's
    relative path; nothing for a path that is not plainly relative."""
    if not isinstance(rel_path, str) or "\\" in rel_path or not rel_path.strip():
        return ""
    path = PurePosixPath(rel_path.strip())
    if path.is_absolute() or ".." in path.parts:
        return ""
    parent = path.parent.as_posix()
    return "" if parent == "." else parent


def expired_on(valid_until: str | None, today: date) -> bool:
    return bool(valid_until) and str(valid_until) < today.isoformat()


def _rev(value: Any, fallback: Any) -> str:
    if isinstance(value, str) and _REV.fullmatch(value):
        return value[:12]
    blob = json.dumps(fallback, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode(errors="replace")).hexdigest()[:12]


def _root_rank(root: str) -> int:
    return ROOTS.index(root) if root in ROOTS else len(ROOTS)


def _root(value: Any) -> str:
    root = _text(value, 40)
    return KB_ROOT_NAMES.get(root, root)


def _extra(value: Any) -> dict[str, str]:
    """Of kb's ``extra`` (the front-matter keys it does not know), the one the space rule
    reads."""
    space = _text(value.get("space"), 20) if isinstance(value, Mapping) else ""
    return {"space": space} if space else {}


def _type(value: Any) -> str:
    return value if isinstance(value, str) and TYPE.fullmatch(value) else "fact"


def _project(project: Any, folder: str, root: str) -> str:
    """kb's project, else the folder's last part, else the root. At the top of a renamed
    root, kb's project is the root's kb name: the hub's name is served instead."""
    if not folder and root in KB_ROOT_NAMES.values():
        return root
    return _text(project, 120) or (folder.rsplit("/", 1)[-1] if folder else root)


def _clean_node(raw: Mapping[str, Any]) -> dict[str, Any]:
    name = raw["name"]
    root = _root(raw.get("root"))
    folder = _folder(raw.get("rel_path"))
    trust = raw.get("trust")
    cluster = raw.get("cluster")
    if isinstance(cluster, int) and not isinstance(cluster, bool):
        cluster = f"c{cluster}"
    weight = _number(raw.get("weight"))
    return {
        "name": name,
        "title": _text(raw.get("title")) or name,
        "type": _type(raw.get("type")),
        "trust": trust if trust in TRUSTS else "agent",
        "topics": _topics(raw.get("topics")),
        "created": _day(raw.get("created")),
        "valid_from": _day(raw.get("valid_from")),
        "valid_until": _day(raw.get("valid_until")),
        "root": root,
        "folder": folder,
        "project": _project(raw.get("project"), folder, root),
        "extra": _extra(raw.get("extra")),
        "rev": _rev(raw.get("hash"), [name, raw.get("title"), raw.get("chars")]),
        "chars": _count(raw.get("chars")),
        "degree": _count(raw.get("degree")),
        "weight": round(min(1.0, max(0.0, weight)), 4) if weight is not None else 0.0,
        "cluster": cluster if isinstance(cluster, str) and _CLUSTER.fullmatch(cluster) else None,
        "pos": _point(raw.get("pos")),
    }


def _pairs(raw: Any, index: Mapping[int, int], scored: bool) -> list[list[Any]]:
    """kb's index pairs mapped onto the kept nodes; a pair naming a node left out, or the
    same node twice, is dropped, and so is a repeat."""
    out: list[list[Any]] = []
    seen: set[tuple[int, int]] = set()
    for pair in raw if isinstance(raw, list) else []:
        if not isinstance(pair, list | tuple) or len(pair) < (3 if scored else 2):
            continue
        a, b = pair[0], pair[1]
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (a, b)):
            continue
        if a not in index or b not in index or a == b:
            continue
        key = (index[a], index[b])
        if scored:
            score = _number(pair[2])
            key = (min(key), max(key))
            if score is None or key in seen:
                continue
            seen.add(key)
            out.append([index[a], index[b], round(score, 4)])
        elif key not in seen:
            seen.add(key)
            out.append(list(key))
    return out


def _clean_clusters(raw: Any) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    ids: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, Mapping):
            continue
        cluster_id = item.get("id")
        if isinstance(cluster_id, int) and not isinstance(cluster_id, bool):
            cluster_id = f"c{cluster_id}"
        if (
            not isinstance(cluster_id, str)
            or not _CLUSTER.fullmatch(cluster_id)
            or cluster_id in ids
        ):
            continue
        centroid, radius = _point(item.get("centroid")), _number(item.get("radius"))
        if centroid is None or radius is None:
            continue
        ids.add(cluster_id)
        clusters.append(
            {
                "id": cluster_id,
                "label": _text(item.get("label"), 120),
                "topics": _topics(item.get("topics"))[:8],
                "centroid": centroid,
                "radius": round(max(0.0, radius), 4),
            }
        )
    return clusters


def _clean_layout(raw: Any, nodes: list[dict[str, Any]]) -> dict[str, Any]:
    layout = raw if isinstance(raw, Mapping) else {}
    status = layout.get("status")
    if status not in ("ready", "building"):
        status = "ready" if nodes and all(n["pos"] is not None for n in nodes) else "building"
    version = layout.get("version")
    return {
        "method": _text(layout.get("method"), 40) or None,
        "version": version if isinstance(version, int) and not isinstance(version, bool) else None,
        "status": status,
        "computed_at": _text(layout.get("computed_at"), 40) or None,
    }


def _is_day(value: Any) -> bool:
    return value is None or (isinstance(value, str) and _DAY.fullmatch(value) is not None)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_point(value: Any) -> bool:
    return (
        isinstance(value, list) and len(value) == 3 and all(_number(v) is not None for v in value)
    )


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _is_texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


_NODE_SHAPE: dict[str, Callable[[Any], bool]] = {
    "name": lambda v: isinstance(v, str) and NAME.fullmatch(v) is not None,
    "title": _is_text,
    "type": lambda v: isinstance(v, str) and TYPE.fullmatch(v) is not None,
    "trust": lambda v: v in TRUSTS,
    "topics": _is_texts,
    "created": _is_day,
    "valid_from": _is_day,
    "valid_until": _is_day,
    "root": _is_text,
    "folder": _is_text,
    "project": _is_text,
    "extra": lambda v: isinstance(v, dict) and v == _extra(v),
    "rev": lambda v: isinstance(v, str) and _REV.fullmatch(v) is not None,
    "chars": _is_count,
    "degree": _is_count,
    "weight": lambda v: _number(v) is not None,
    "cluster": lambda v: v is None or (isinstance(v, str) and _CLUSTER.fullmatch(v) is not None),
    "pos": lambda v: v is None or _is_point(v),
}
_CLUSTER_SHAPE: dict[str, Callable[[Any], bool]] = {
    "id": lambda v: isinstance(v, str) and _CLUSTER.fullmatch(v) is not None,
    "label": _is_text,
    "topics": _is_texts,
    "centroid": _is_point,
    "radius": lambda v: _number(v) is not None,
}


def _shaped(item: Any, shape: Mapping[str, Callable[[Any], bool]]) -> bool:
    return (
        isinstance(item, dict)
        and set(item) == set(shape)
        and all(check(item[key]) for key, check in shape.items())
    )


def _index_pairs(pairs: Any, size: int, scored: bool) -> bool:
    width = 3 if scored else 2
    return isinstance(pairs, list) and all(
        isinstance(p, list)
        and len(p) == width
        and all(_is_count(v) and v < size for v in p[:2])
        and (not scored or _number(p[2]) is not None)
        for p in pairs
    )


def check_stored(graph: Any) -> dict[str, Any]:
    """The hub's own stored copy, checked to the last field before it is trusted: a
    damaged file, or one of an older shape, raises ValueError and the hub starts empty."""
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        raise ValueError("no graph")
    expected = {"rev", "layout", "nodes", "links", "similar", "clusters", "dangling", "skipped"}
    if set(graph) != expected:
        raise ValueError("not the graph's fields")
    if not isinstance(graph["rev"], str) or not _REV.fullmatch(graph["rev"]):
        raise ValueError("no rev")
    layout = graph["layout"]
    if (
        not isinstance(layout, dict)
        or set(layout) != {"method", "version", "status", "computed_at"}
        or layout["status"] not in ("ready", "building")
        or not (layout["method"] is None or isinstance(layout["method"], str))
        or not (layout["version"] is None or _is_count(layout["version"]))
        or not (layout["computed_at"] is None or isinstance(layout["computed_at"], str))
    ):
        raise ValueError("no layout")
    nodes = graph["nodes"]
    for i, node in enumerate(nodes):
        if not _shaped(node, _NODE_SHAPE):
            raise ValueError(f"node {i}")
    if len({node["name"] for node in nodes}) != len(nodes):
        raise ValueError("a name twice")
    if not _index_pairs(graph["links"], len(nodes), scored=False):
        raise ValueError("links")
    if not _index_pairs(graph["similar"], len(nodes), scored=True):
        raise ValueError("similar")
    clusters = graph["clusters"]
    if not isinstance(clusters, list) or not all(_shaped(c, _CLUSTER_SHAPE) for c in clusters):
        raise ValueError("clusters")
    if not _is_count(graph["dangling"]) or not _is_count(graph["skipped"]):
        raise ValueError("counts")
    return graph


def clean_graph(raw: Any) -> dict[str, Any]:
    """kb's graph (API §14.2) as the hub keeps it: the fields the app uses, every absolute
    path dropped, one node per name (the first by root order; the others counted in
    ``skipped``), the index pairs mapped onto the nodes kept. Raises ValueError when it is
    not a graph."""
    if not isinstance(raw, Mapping) or not isinstance(raw.get("nodes"), list):
        raise ValueError("not a graph")
    raw_nodes = raw["nodes"]
    valid = [
        i
        for i, node in enumerate(raw_nodes)
        if isinstance(node, Mapping)
        and isinstance(node.get("name"), str)
        and NAME.fullmatch(node["name"])
    ]
    winners: dict[str, int] = {}
    for i in sorted(valid, key=lambda i: (_root_rank(_root(raw_nodes[i].get("root"))), i)):
        winners.setdefault(raw_nodes[i]["name"], i)
    kept = sorted(winners.values())
    index = {old: new for new, old in enumerate(kept)}
    nodes = [_clean_node(raw_nodes[i]) for i in kept]
    layout = _clean_layout(raw.get("layout"), nodes)
    if layout["status"] == "building":
        for node in nodes:
            node["pos"] = None
    graph = {
        "layout": layout,
        "nodes": nodes,
        "links": _pairs(raw.get("links"), index, scored=False),
        "similar": _pairs(raw.get("similar"), index, scored=True),
        "clusters": [] if layout["status"] == "building" else _clean_clusters(raw.get("clusters")),
        "dangling": _count(raw.get("dangling")),
        "skipped": len(raw_nodes) - len(kept) + _count(raw.get("skipped")),
    }
    graph["rev"] = _rev(raw.get("rev"), graph)
    return graph


# --- What the app is served --------------------------------------------------------------


def note_ref(node: Mapping[str, Any], space: str, today: date) -> dict[str, Any]:
    return {
        "id": node["name"],
        "title": node["title"],
        "type": node["type"],
        "space": space,
        "expired": expired_on(node["valid_until"], today),
    }


def _node_json(node: Mapping[str, Any], space: str, today: date) -> dict[str, Any]:
    return {
        "id": node["name"],
        "title": node["title"],
        "type": node["type"],
        "space": space,
        "trust": node["trust"],
        "root": node["root"],
        "folder": node["folder"],
        "project": node["project"],
        "topics": node["topics"],
        "created": node["created"],
        "valid_until": node["valid_until"],
        "expired": expired_on(node["valid_until"], today),
        "chars": node["chars"],
        "rev": node["rev"],
        "degree": node["degree"],
        "weight": node["weight"],
        "cluster": node["cluster"],
        "pos": node["pos"],
    }


def _ranked(counter: Counter[str]) -> list[tuple[str, int]]:
    return sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))


def _facets(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    folders: dict[tuple[str, str], dict[str, Any]] = {}
    for node in nodes:
        key = (node["root"], node["folder"])
        entry = folders.setdefault(
            key,
            {
                "root": node["root"],
                "folder": node["folder"],
                "project": node["project"],
                "notes": 0,
            },
        )
        entry["notes"] += 1
    topics = Counter(topic for node in nodes for topic in node["topics"])
    return {
        "types": dict(_ranked(Counter(node["type"] for node in nodes))),
        "spaces": {space: sum(1 for n in nodes if n["space"] == space) for space in SPACES},
        "folders": [folders[key] for key in sorted(folders, key=lambda k: (_root_rank(k[0]), k))],
        "topics": [{"topic": t, "notes": n} for t, n in _ranked(topics)[:TOPIC_FACETS]],
    }


def build_view(
    graph: Mapping[str, Any],
    scope: Scope,
    pro_topics: Iterable[str],
    perso_topics: Iterable[str],
    today: date,
    pro_kinds: Iterable[str] = (),
    pro_roots: Iterable[str] = (),
) -> dict[str, Any]:
    """The ``graph`` object of ``GET /kb/graph``: the nodes in ``scope`` with their space
    and whether they are expired ``today``, the pairs re-indexed onto them, the groups that
    keep a member, the facets."""
    pro, perso, kinds = list(pro_topics), list(perso_topics), list(pro_kinds)
    roots = list(pro_roots)
    spaces = [note_space(node, pro, perso, kinds, roots) for node in graph["nodes"]]
    kept = [i for i, space in enumerate(spaces) if in_scope(space, scope)]
    index = {old: new for new, old in enumerate(kept)}
    nodes = [_node_json(graph["nodes"][i], spaces[i], today) for i in kept]
    members: dict[str, Counter[str]] = {}
    for node in nodes:
        if node["cluster"] is not None:
            members.setdefault(node["cluster"], Counter())[node["space"]] += 1
    clusters = []
    for cluster in graph["clusters"]:
        counts = members.get(cluster["id"])
        if counts:
            spaces_count = {space: counts.get(space, 0) for space in SPACES}
            clusters.append({**cluster, "size": sum(counts.values()), "spaces": spaces_count})
    known = {cluster["id"] for cluster in clusters}
    for node in nodes:
        if node["cluster"] not in known:
            node["cluster"] = None
    links = [[index[a], index[b]] for a, b in graph["links"] if a in index and b in index]
    similar = [[index[a], index[b], s] for a, b, s in graph["similar"] if a in index and b in index]
    return {
        "rev": graph["rev"],
        "layout": graph["layout"],
        "nodes": nodes,
        "links": links,
        "similar": similar,
        "clusters": clusters,
        "facets": _facets(nodes),
        "counts": {
            "notes": len(nodes),
            "links": len(links),
            "similar": len(similar),
            "dangling": graph["dangling"],
            "skipped": graph["skipped"],
        },
    }


def _marks(raw: Any, text: str) -> list[tuple[int, int]]:
    """kb's ``marks``: where each full-text match sits in the snippet, its brackets
    included. Only spans that hold a bracketed word, in order and apart, are kept."""
    spans: list[tuple[int, int]] = []
    for mark in raw[:MARKS_KEPT] if isinstance(raw, list) else []:
        if not (isinstance(mark, list) and len(mark) == 2 and all(_is_count(v) for v in mark)):
            return []
        start, end = mark
        if end - start < 3 or end > len(text) or (spans and start < spans[-1][1]):
            return []
        if text[start] != "[" or text[end - 1] != "]":
            return []
        spans.append((start, end))
    return spans


def snippet(raw: Any, marks: Any = None) -> str:
    """One line with kb's hit marks as « and »; the text's own guillemets become quotes so
    the only ones left are marks, as in the session search. Only the spans kb's ``marks``
    names are marks: the note's own brackets (a checkbox, ``array[0]``, a wikilink) stay as
    they are, and a snippet without marks (a semantic hit, or an older kb) is plain text."""
    if not isinstance(raw, str):
        return ""
    text = raw.replace("«", "“").replace("»", "”")
    spans = _marks(marks, text)
    for start, end in reversed(spans):
        text = f"{text[:start]}«{text[start + 1 : end - 1]}»{text[end:]}"
    text = folded(text)
    if len(text) > SNIPPET_CHARS:
        text = text[: SNIPPET_CHARS - 2].rstrip()
        text += "»…" if text.count("«") > text.count("»") else "…"
    return text


def truncated_body(body: str) -> tuple[str, bool]:
    data = body.encode(errors="replace")
    if len(data) <= BODY_LIMIT:
        return data.decode(), False
    return data[:BODY_LIMIT].decode(errors="ignore"), True


def _stamp(value: Any) -> datetime | None:
    """kb's ``refreshed_at``: seconds since the epoch, or an ISO instant."""
    number = _number(value)
    if number is not None:
        try:
            return datetime.fromtimestamp(number, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)
        except (OverflowError, ValueError):
            return None
    return None


def _line(text: str) -> str:
    return folded(text)[:ERROR_CHARS]


# --- The service -------------------------------------------------------------------------


class KnowledgeMap:
    """kb's graph as last read, and the calls the three routes make to kb."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        url: str,
        token: str,
        file: Path,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._http = http
        self._base = url.rstrip("/")
        self._auth = {"Authorization": f"Bearer {token}"}
        self._file = file
        self._clock = clock
        self._graph: dict[str, Any] | None = None
        self._by_name: dict[str, int] = {}
        self._tried_at: datetime | None = None
        self._failed = False
        self._errors: list[str] = []
        self._kb_refreshed_at: datetime | None = None
        self._kb_error = ""
        self._lock = asyncio.Lock()
        self._views: dict[tuple[Any, ...], dict[str, Any]] = {}

    # --- The stored copy ---------------------------------------------------------------

    def load(self) -> None:
        """The copy kept by the last run, checked with kb at the first request."""
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or saved.get("version") != STORE_VERSION:
                version = saved.get("version") if isinstance(saved, dict) else None
                raise ValueError(f"version {version!r}")
            graph = check_stored(saved.get("graph"))
            kb = saved.get("kb") if isinstance(saved.get("kb"), dict) else {}
            refreshed_at = _stamp(kb.get("refreshed_at"))
            last_error = kb.get("last_error")
            self._set_graph(graph)
        except FileNotFoundError:
            return
        except Exception as exc:  # noqa: BLE001 - a damaged copy must never stop the agent
            self._graph, self._by_name = None, {}
            reason = f"{type(exc).__name__}: {exc}"[:ERROR_CHARS]
            log.warning("the hub's %s is unreadable (%s): starting empty", GRAPH_FILE, reason)
            return
        self._kb_refreshed_at = refreshed_at
        self._kb_error = _line(last_error) if isinstance(last_error, str) else ""

    async def _save(self) -> None:
        payload = {
            "version": STORE_VERSION,
            "graph": self._graph,
            "kb": {
                "refreshed_at": iso(self._kb_refreshed_at) if self._kb_refreshed_at else None,
                "last_error": self._kb_error,
            },
        }
        try:
            await asyncio.to_thread(write_atomically, self._file, payload)
        except (OSError, ValueError) as exc:
            log.warning("the hub's %s could not be written: %s", GRAPH_FILE, exc)

    def _set_graph(self, graph: dict[str, Any]) -> None:
        self._graph = graph
        self._by_name = {node["name"]: i for i, node in enumerate(graph["nodes"])}
        self._views.clear()

    # --- Calls to kb -------------------------------------------------------------------

    async def _get(
        self,
        path: str,
        seconds: float,
        params: list[tuple[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            return await self._http.get(
                f"{self._base}{path}",
                params=params,
                headers={**self._auth, **(headers or {})},
                timeout=seconds,
            )
        except httpx.HTTPError as exc:
            raise KbUnavailable(f"kb did not answer ({type(exc).__name__}).") from exc

    async def _json(
        self, path: str, seconds: float, params: list[tuple[str, str]] | None = None
    ) -> dict[str, Any] | None:
        """kb's answer; None on its 404."""
        resp = await self._get(path, seconds, params)
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise KbUnavailable(f"kb answered HTTP {resp.status_code} on {path.split('?')[0]}.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise KbUnavailable(f"kb answered {path} with something that is not JSON.") from exc
        if not isinstance(data, dict):
            raise KbUnavailable(f"kb answered {path} with something that is not an object.")
        return data

    async def note(self, name: str) -> dict[str, Any] | None:
        return await self._json(f"/notes/{quote(name, safe='')}", NOTE_TIMEOUT)

    async def related(self, name: str) -> dict[str, Any]:
        data = await self._json("/related", NOTE_TIMEOUT, [("name", name), ("depth", "1")])
        return data or {"nodes": [], "edges": []}

    async def search(self, params: list[tuple[str, str]]) -> list[Any]:
        data = await self._json("/search", SEARCH_TIMEOUT, params)
        hits = data.get("hits") if data else None
        if not isinstance(hits, list):
            raise KbUnavailable("kb answered a search without hits.")
        return hits

    # --- The graph ---------------------------------------------------------------------

    async def current(self, force: bool = False) -> dict[str, Any]:
        """The graph, checked with kb when the last check is a minute old (or ``force``);
        the stored copy when kb fails. Raises KbUnavailable when there is none. Calls made
        while a check runs wait for it."""
        async with self._lock:
            tried = self._tried_at
            if force or tried is None or self._clock() - tried >= REVALIDATE_AFTER:
                await self._revalidate()
        if self._graph is None:
            raise KbUnavailable(self._errors[0] if self._errors else "No graph from kb yet.")
        return self._graph

    async def stored(self) -> dict[str, Any] | None:
        """The graph as ``current`` gives it, or None when there is none."""
        try:
            return await self.current()
        except KbUnavailable:
            return None

    async def refresh(self, reason: str = "manual") -> None:
        """``POST /refresh`` with the source ``kb``: reads kb's graph now (kb pulls the
        notes repo by itself). A failure is in ``freshness()``, never raised."""
        try:
            await self.current(force=True)
        except KbUnavailable:
            pass

    async def _revalidate(self) -> None:
        self._tried_at = self._clock()
        headers = {"If-None-Match": f'"{self._graph["rev"]}"'} if self._graph else {}
        graph_call = self._get("/graph", GRAPH_TIMEOUT, headers=headers)
        stats_call = self._json("/stats", GRAPH_TIMEOUT)
        answer, stats = await asyncio.gather(graph_call, stats_call, return_exceptions=True)
        errors: list[str] = []
        changed = False
        if isinstance(stats, dict):
            before = (self._kb_refreshed_at, self._kb_error)
            self._kb_refreshed_at = _stamp(stats.get("refreshed_at")) or self._kb_refreshed_at
            last_error = stats.get("last_error")
            self._kb_error = _line(last_error) if isinstance(last_error, str) else ""
            changed = (self._kb_refreshed_at, self._kb_error) != before
        elif isinstance(stats, KbUnavailable):
            errors.append(f"kb stats: {stats}")
        elif isinstance(stats, BaseException):
            raise stats
        failure = self._graph_failure(answer)
        if failure is None and isinstance(answer, httpx.Response) and answer.status_code == 200:
            try:
                graph = check_stored(clean_graph(answer.json()))
            except Exception:  # noqa: BLE001 - whatever kb sent, the copy stays as it was
                failure = "kb answered a graph the hub cannot read."
            else:
                if self._graph is None or graph != self._graph:
                    self._set_graph(graph)
                    changed = True
        if failure is not None:
            errors.insert(0, failure)
            log.warning("kb graph: %s", failure)
        self._failed = failure is not None
        self._errors = [_line(e) for e in errors][:MAX_ERRORS]
        if changed and self._graph is not None:
            await self._save()

    def _graph_failure(self, answer: Any) -> str | None:
        if isinstance(answer, KbUnavailable):
            return str(answer)
        if isinstance(answer, BaseException):
            raise answer
        assert isinstance(answer, httpx.Response)
        if answer.status_code == 304:
            return None if self._graph is not None else "kb answered 304 to a first read."
        if answer.status_code == 404:
            return "kb has no /graph route: its pinned version predates the knowledge map."
        if answer.status_code != 200:
            return f"kb answered HTTP {answer.status_code} on /graph."
        return None

    def freshness(self) -> dict[str, Any]:
        """``sources.kb`` (API §4): when kb last refreshed its index, whether the hub is
        serving an old copy, and what went wrong."""
        at = self._kb_refreshed_at
        stale = (
            self._graph is None or self._failed or at is None or self._clock() - at > STALE_AFTER
        )
        errors = ([f"kb: {self._kb_error}"] if self._kb_error else []) + self._errors
        return {
            "refreshed_at": iso(at) if at else None,
            "refreshed_by": "kb" if at else None,
            "stale": stale,
            "notes": len(self._graph["nodes"]) if self._graph else None,
            "errors": errors[:MAX_ERRORS],
        }

    def today(self, timezone: str) -> date:
        """The day in the server's time zone, by the map's clock: a fiche valid until
        today is still valid."""
        try:
            zone: tzinfo = ZoneInfo(timezone)
        except (ValueError, ZoneInfoNotFoundError):
            zone = UTC
        return self._clock().astimezone(zone).date()

    def view(
        self,
        graph: dict[str, Any],
        scope: Scope,
        pro: list[str],
        perso: list[str],
        today: date,
        kinds: list[str] | None = None,
        roots: list[str] | None = None,
    ) -> dict[str, Any]:
        kinds, roots = kinds or [], roots or []
        key = (graph["rev"], scope, tuple(pro), tuple(perso), today, tuple(kinds), tuple(roots))
        view = self._views.get(key)
        if view is None:
            if len(self._views) >= VIEWS_KEPT:
                self._views.pop(next(iter(self._views)))
            view = self._views[key] = build_view(graph, scope, pro, perso, today, kinds, roots)
        return view

    def node(self, graph: dict[str, Any] | None, name: str) -> tuple[int, dict[str, Any]] | None:
        """The node named ``name`` in ``graph`` and its index; a graph replaced since it
        was read is searched by hand."""
        if graph is None:
            return None
        if graph is self._graph:
            i = self._by_name.get(name)
            return None if i is None else (i, graph["nodes"][i])
        return next(((i, n) for i, n in enumerate(graph["nodes"]) if n["name"] == name), None)


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def kb_of(request: Request) -> KnowledgeMap:
    """The knowledge map; 404 when ``KB_URL`` or ``KB_TOKEN`` is not set."""
    kb: KnowledgeMap | None = getattr(request.app.state, "hub_kb", None)
    if kb is None:
        raise not_found("The knowledge base is not set up on the server.")
    return kb


def upstream(exc: KbUnavailable) -> HubError:
    return HubError(502, "upstream", f"The knowledge base did not answer: {exc}")


def open_kb(
    app: FastAPI, http: httpx.AsyncClient, url: str | None, token: str | None, hub_dir: str
) -> KnowledgeMap | None:
    """On with ``KB_URL`` and ``KB_TOKEN`` (API §14.6); its stored graph loaded."""
    app.state.hub_kb = None
    if not url or not token:
        return None
    kb = KnowledgeMap(http, url, token, Path(hub_dir) / GRAPH_FILE)
    kb.load()
    app.state.hub_kb = kb
    # POST /refresh with "kb" forces a check (hub_cache.refreshers).
    refreshers = getattr(app.state, "hub_refreshers", None)
    app.state.hub_refreshers = {**(refreshers or {}), "kb": kb}
    return kb


@router.get("/kb/graph")
async def read_graph(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    kb = kb_of(request)
    try:
        graph = await kb.current()
    except KbUnavailable as exc:
        raise upstream(exc) from exc
    settings = space_settings(request)
    pro, perso, kinds, roots = kb_rules(settings)
    today = kb.today(settings.timezone)
    freshness = kb.freshness()
    view = kb.view(graph, scope, pro, perso, today, kinds, roots)
    content = {"graph": view, "sources": {"kb": freshness}}
    # The tag leaves the freshness time out, so the body is not resent each minute, but it
    # moves when the copy turns stale or fresh again: the app learns it serves an old copy.
    stale = "-stale" if freshness["stale"] else ""
    etag = f'W/"{graph["rev"]}-{scope}-{settings.rev()}-{today.isoformat()}{stale}"'
    return respond(request, content, etag=etag)


class _Refs:
    """NoteRefs of one answer, from the graph, else from what kb's related call said."""

    def __init__(
        self,
        kb: KnowledgeMap,
        graph: dict[str, Any] | None,
        related: Mapping[str, Mapping[str, Any]],
        topics: tuple[list[str], list[str], list[str]],
        today: date,
        scope: Scope = "all",
    ) -> None:
        self.kb, self.graph, self.related, self.topics = kb, graph, related, topics
        self.today, self.scope = today, scope

    def shown(self, ref: Mapping[str, Any]) -> bool:
        return in_scope(ref["space"], self.scope)

    def space(self, node: Mapping[str, Any]) -> str:
        return note_space(node, *self.topics)

    def exists(self, name: str) -> bool:
        if self.kb.node(self.graph, name) is not None:
            return True
        seen = self.related.get(name)
        return seen is not None and seen.get("type") != "missing"

    def ref(self, name: str) -> dict[str, Any]:
        found = self.kb.node(self.graph, name)
        if found is not None:
            return note_ref(found[1], self.space(found[1]), self.today)
        seen = self.related.get(name, {})
        rule_input = {
            "name": name,
            "root": _root(seen.get("root")),
            "extra": _extra(seen.get("extra")),
        }
        return {
            "id": name,
            "title": _text(seen.get("title")) or name,
            "type": _type(seen.get("type")),
            "space": self.space(rule_input),
            "expired": expired_on(_day(seen.get("valid_until")), self.today),
        }

    def visible(self, names: Iterable[str]) -> list[str]:
        return [name for name in names if self.shown(self.ref(name))]

    def refs(self, names: Iterable[str]) -> list[dict[str, Any]]:
        kept = (ref for ref in map(self.ref, names) if self.shown(ref))
        return sorted(kept, key=lambda r: (r["title"].casefold(), r["id"]))


def _names(values: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for value in values:
        if isinstance(value, str) and NAME.fullmatch(value) and value not in out:
            out.append(value)
    return out


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _links(name: str, related: Mapping[str, Any], refs: _Refs) -> dict[str, Any]:
    out, into = [], []
    for edge in _listed(related.get("edges")):
        if not isinstance(edge, list | tuple) or len(edge) != 2:
            continue
        src, dst = edge
        if src == name and dst != name:
            out.append(dst)
        elif dst == name and src != name:
            into.append(src)
    out, into = _names(out), _names(into)
    return {
        "out": refs.refs(n for n in out if refs.exists(n)),
        "in": refs.refs(n for n in into if refs.exists(n)),
        "missing": sorted(n for n in out if not refs.exists(n)),
    }


def _similar(
    graph: dict[str, Any] | None,
    me: int | None,
    name: str,
    related: Mapping[str, Mapping[str, Any]],
    refs: _Refs,
) -> list:
    """The fiche's look-alikes: the graph's pairs when the fiche is node ``me`` of it,
    else what kb's related call lists as ``reads like <score>``."""
    best: dict[str, float] = {}
    if graph is not None and me is not None:
        for a, b, score in graph["similar"]:
            if me in (a, b) and score >= SIMILAR_MIN:
                other = graph["nodes"][b if a == me else a]["name"]
                best[other] = max(score, best.get(other, score))
    else:
        for other, node in related.items():
            via = node.get("via")
            match = _READS_LIKE.fullmatch(via) if isinstance(via, str) else None
            if match and other != name and NAME.fullmatch(other):
                score = float(match.group(1))
                if score >= SIMILAR_MIN:
                    best[other] = max(score, best.get(other, score))
    ranked = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))
    shown = [(ref, score) for other, score in ranked if refs.shown(ref := refs.ref(other))]
    return [{"note": ref, "score": round(score, 2)} for ref, score in shown[:SIMILAR_LIMIT]]


def _same_topic(name: str, topics: list[str], related: Mapping[str, Any], refs: _Refs) -> list:
    groups: dict[str, list[str]] = {}
    for node in _listed(related.get("nodes")):
        if not isinstance(node, Mapping) or node.get("name") == name:
            continue
        via = node.get("via")
        other = node.get("name")
        if not (isinstance(via, str) and via.startswith("topic ") and isinstance(other, str)):
            continue
        if NAME.fullmatch(other):
            groups.setdefault(via[len("topic ") :].strip().lower(), []).append(other)
    order = [t for t in topics if t in groups] + sorted(t for t in groups if t not in topics)
    shown = [(topic, refs.visible(_names(groups[topic]))) for topic in order]
    return [
        {"topic": topic, "notes": refs.refs(names[:SAME_TOPIC_NOTES])}
        for topic, names in shown
        if names
    ][:SAME_TOPICS]


@router.get("/kb/notes/{note_id}")
async def read_note(note_id: str, request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    kb = kb_of(request)
    if not NAME.fullmatch(note_id):
        raise not_found("Unknown note.")
    settings = space_settings(request)
    topics_lists = kb_rules(settings)
    if scope == "all":
        graph, note, related = await asyncio.gather(
            kb.stored(), kb.note(note_id), kb.related(note_id), return_exceptions=True
        )
    else:
        # With a space asked, the body is fetched only for a fiche the graph places in it:
        # one the graph does not hold yet answers as unknown, like one of the other space.
        graph = await kb.stored()
        listed = kb.node(graph, note_id)
        if listed is None or not in_scope(note_space(listed[1], *topics_lists), scope):
            raise not_found("Unknown note.")
        note, related = await asyncio.gather(
            kb.note(note_id), kb.related(note_id), return_exceptions=True
        )
    for answer in (note, related):
        if isinstance(answer, KbUnavailable):
            raise upstream(answer)
        if isinstance(answer, BaseException):
            raise answer
    if isinstance(graph, BaseException):
        raise graph
    if note is None:
        raise not_found("Unknown note.")
    assert isinstance(note, dict) and isinstance(related, dict)
    today = kb.today(settings.timezone)
    related_nodes = {
        n["name"]: n
        for n in _listed(related.get("nodes"))
        if isinstance(n, Mapping) and isinstance(n.get("name"), str)
    }
    refs = _Refs(kb, graph, related_nodes, topics_lists, today, scope)
    found = kb.node(graph, note_id)
    note_rev = note.get("rev")
    note_rev = note_rev[:12] if isinstance(note_rev, str) and _REV.fullmatch(note_rev) else None
    # Two files may share a name: the graph's node is this fiche only if its rev agrees.
    if found is not None and note_rev is not None and found[1]["rev"] != note_rev:
        found = None
    node = found[1] if found else None
    topics = _topics(note.get("topics"))
    valid_until = _day(note.get("valid_until"))
    body, cut = truncated_body(note.get("body") if isinstance(note.get("body"), str) else "")
    trust = note.get("trust")
    if node is not None:
        root, folder, project = node["root"], node["folder"], node["project"]
        rule_input: Mapping[str, Any] = node
        rev = node["rev"]
    else:
        root = _root(note.get("root"))
        folder = _folder(note.get("rel_path"))
        project = _project(note.get("project"), folder, root)
        rule_input = {
            "name": note_id,
            "topics": topics,
            "root": root,
            "extra": _extra(note.get("extra")),
        }
        rev = note_rev or _rev(None, [note_id, note.get("title"), body])
    space = note_space(rule_input, *topics_lists)
    if not in_scope(space, scope):
        raise not_found("Unknown note.")
    content = {
        "note": {
            "id": note_id,
            "title": _text(note.get("title")) or note_id,
            "type": _type(note.get("type")),
            "space": space,
            "trust": trust if trust in TRUSTS else "agent",
            "source": _text(note.get("source"), 200) or None,
            "root": root,
            "folder": folder,
            "project": project,
            "topics": topics,
            "created": _day(note.get("created")),
            "valid_from": _day(note.get("valid_from")),
            "valid_until": valid_until,
            "expired": expired_on(valid_until, today),
            "rev": rev,
            "body": body,
            "truncated": cut,
        },
        "links": _links(note_id, related, refs),
        "similar": _similar(graph, found[0] if found else None, note_id, related_nodes, refs),
        "same_topic": _same_topic(note_id, topics, related, refs),
    }
    etag = None
    if graph is not None and node is not None:
        etag = f'W/"{rev}-{graph["rev"]}-{settings.rev()}-{today.isoformat()}"'
    return respond(request, content, etag=etag)


def _search_params(request: Request) -> tuple[str, int, list[str], bool, str]:
    query = request.query_params
    q = folded(query.get("q") or "")
    if not q:
        raise bad_request("q is required.")
    if len(q) > QUERY_LIMIT:
        raise bad_request(f"q has at most {QUERY_LIMIT} characters.")
    raw_limit = query.get("limit")
    limit = SEARCH_DEFAULT
    if raw_limit is not None:
        if not _LIMIT.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= SEARCH_MAX:
            raise bad_request(f"limit is a number from 1 to {SEARCH_MAX}.")
        limit = int(raw_limit)
    types = query.getlist("type")
    if len(types) > SEARCH_TYPES_MAX:
        raise bad_request(f"type is given at most {SEARCH_TYPES_MAX} times.")
    if any(not TYPE.fullmatch(t) for t in types):
        raise bad_request("type is a fiche type, such as decision.")
    expired = query.get("expired", "0")
    if expired not in ("0", "1"):
        raise bad_request("expired is 0 or 1.")
    mode = query.get("mode", "auto")
    if mode not in MODES:
        raise bad_request(f"mode must be one of: {', '.join(MODES)}.")
    return q, limit, list(dict.fromkeys(types)), expired == "1", mode


@router.get("/kb/search")
async def search(request: Request, me: AppDevice, scope: SpaceScope) -> Response:
    kb = kb_of(request)
    q, limit, types, expired, mode = _search_params(request)
    # Hits of the other space are dropped here: kb is asked for as many as it gives.
    params = [("q", q), ("n", str(limit if scope == "all" else SEARCH_MAX)), ("mode", mode)]
    params += [("type", t) for t in types]
    if expired:
        params.append(("all", "1"))
    graph, hits = await asyncio.gather(kb.stored(), kb.search(params), return_exceptions=True)
    if isinstance(hits, KbUnavailable):
        raise upstream(hits)
    for answer in (graph, hits):
        if isinstance(answer, BaseException):
            raise answer
    assert isinstance(hits, list)
    settings = space_settings(request)
    topics_lists = kb_rules(settings)
    today = kb.today(settings.timezone)
    out: list[dict[str, Any]] = []
    for hit in hits:
        if not isinstance(hit, Mapping) or not isinstance(hit.get("name"), str):
            continue
        name = hit["name"]
        if not NAME.fullmatch(name) or any(h["id"] == name for h in out):
            continue
        root = _root(hit.get("root"))
        found = kb.node(graph, name) if isinstance(graph, dict) else None
        # The id opens the graph's file only: a namesake from another root cannot be opened.
        if found is not None and root and found[1]["root"] != root:
            continue
        if found is not None:
            ref = note_ref(found[1], note_space(found[1], *topics_lists), today)
            trust = found[1]["trust"]
        else:
            trust = hit.get("trust") if hit.get("trust") in TRUSTS else None
            node = {
                "name": name,
                "topics": _topics(hit.get("topics")),
                "root": root,
                "extra": _extra(hit.get("extra")),
            }
            ref = {
                "id": name,
                "title": _text(hit.get("title")) or name,
                "type": _type(hit.get("type")),
                "space": note_space(node, *topics_lists),
                "expired": expired_on(_day(hit.get("valid_until")), today),
            }
        if not in_scope(ref["space"], scope):
            continue
        score = _number(hit.get("score"))
        out.append(
            {
                **ref,
                "trust": trust,
                "score": round(score, 4) if score is not None else 0.0,
                "snippet": snippet(hit.get("snippet"), hit.get("marks")),
            }
        )
        if len(out) >= limit:
            break
    return respond(request, {"q": q, "hits": out})
