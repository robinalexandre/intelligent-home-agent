"""The server's updates, agent side (self_update.py, docs/updates.md): a release found once a
day, proposed once in the main chats, installed on the user's tap through the root side's
request file, and how it went told once. GitHub through respx, the chats and the root side
as fakes."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from lineup_agent import __version__, main
from lineup_agent.config import get_settings
from lineup_agent.i18n import strings
from lineup_agent.self_update import (
    NOTES_URL,
    RELEASES_URL,
    REPOSITORY,
    ReleaseFeed,
    RootSide,
    SelfUpdate,
    newer,
)

ROOT = Path(__file__).resolve().parent.parent
RELEASES = RELEASES_URL.format(repository=REPOSITORY)
NOTES = {
    "version": "1.4.0",
    "notes": {
        "en": ["Your server updates itself.", "Clearer settings.", "Faster answers."],
        "fr": [
            "Ton serveur se met à jour.",
            "Des réglages plus clairs.",
            "Des réponses plus rapides.",
        ],
        "es": ["Tu servidor se actualiza.", "Ajustes más claros.", "Respuestas más rápidas."],
        "zh-Hans": ["服务器会自动更新。", "设置更清晰。", "回答更快。"],
    },
}
# A Monday, 10:00 in Paris: daytime.
NOON = datetime(2026, 12, 7, 10, 0, tzinfo=ZoneInfo("Europe/Paris")).timestamp()


def releases(*tags: str, draft: str = "", pre: str = "") -> list[dict]:
    listed = [{"tag_name": t, "draft": False, "prerelease": False} for t in tags]
    if draft:
        listed.append({"tag_name": draft, "draft": True, "prerelease": False})
    if pre:
        listed.append({"tag_name": pre, "draft": False, "prerelease": True})
    for release in listed:
        release["published_at"] = "2026-12-07T08:00:00Z"
    return listed


def github(router: respx.Router, *tags: str, notes: dict | None = NOTES, **more) -> None:
    router.get(RELEASES).respond(json=releases(*tags, **more))
    url = NOTES_URL.format(repository=REPOSITORY, tag="v1.4.0", version="1.4.0")
    if notes is None:
        router.get(url).respond(404)
    else:
        router.get(url).respond(json=notes)


class Chats:
    def __init__(self, take: bool = True) -> None:
        self.asked: list[tuple[str, list[str]]] = []
        self.told: list[str] = []
        self.take = take

    async def ask(self, question: str, options: list[str]) -> str | None:
        self.asked.append((question, options))
        return f"q{len(self.asked)}" if self.take else None

    async def tell(self, text: str) -> None:
        self.told.append(text)


class Clock:
    def __init__(self, now: float = NOON) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def updates(
    tmp_path: Path,
    http: httpx.AsyncClient,
    chats: Chats,
    *,
    mode: str = "ask",
    installable: bool = True,
    language: str = "fr",
    clock: Clock | None = None,
) -> SelfUpdate:
    requests = tmp_path / "request"
    requests.mkdir(exist_ok=True)
    return SelfUpdate(
        current="1.3.0",
        default_mode=mode,
        feed=ReleaseFeed(http),
        root=RootSide(requests if installable else None, tmp_path / "status" / "update.json"),
        state_file=tmp_path / "data" / "self-update.json",
        timezone="Europe/Paris",
        language=language,
        ask=chats.ask,
        tell=chats.tell,
        clock=clock or Clock(),
    )


def say_status(tmp_path: Path, state: str, reason: str | None = None, at: str = "t1") -> None:
    (tmp_path / "status").mkdir(exist_ok=True)
    status = {"state": state, "version": "1.4.0", "from": "1.3.0", "reason": reason, "at": at}
    (tmp_path / "status" / "update.json").write_text(json.dumps(status))


def test_a_later_release_is_one_of_the_same_major_version():
    assert newer("1.4.0", "1.3.0") and newer("1.3.1", "1.3.0")
    assert not newer("1.3.0", "1.3.0") and not newer("1.2.9", "1.3.0")
    assert not newer("2.0.0", "1.3.0")  # a new major is installed by hand
    assert not newer("1.4", "1.3.0") and not newer("latest", "1.3.0")


@respx.mock
async def test_the_newest_published_release_is_found_with_its_notes(tmp_path):
    github(respx.mock, "v1.3.0", "v1.4.0", "v2.0.0", "nightly", draft="v1.9.0", pre="v1.8.0")
    async with httpx.AsyncClient() as http:
        found = await ReleaseFeed(http).newest("1.3.0")
    assert found is not None and found.version == "1.4.0" and found.tag == "v1.4.0"
    assert found.notes["fr"][0] == "Ton serveur se met à jour."


@respx.mock
async def test_the_release_is_proposed_once_with_its_notes_in_the_users_language(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats)
        await update.check()
        s = strings("fr")
        assert len(chats.asked) == 1
        question, options = chats.asked[0]
        assert "1.4.0" in question and "• Ton serveur se met à jour." in question
        assert options == [s.update_install, s.update_later]
        # The next day, and after a restart: never proposed again.
        update.clock.now += 25 * 3600
        await update.check()
        again = updates(tmp_path, http, chats, clock=update.clock)
        again.clock.now += 25 * 3600
        await again.check()
    assert len(chats.asked) == 1
    assert respx.mock.calls.call_count >= 3  # it did look each day


@respx.mock
@pytest.mark.parametrize(
    ("language", "line"), [("es", "• Tu servidor se actualiza."), ("zh", "• 服务器会自动更新。")]
)
async def test_spanish_and_chinese_assistants_give_the_notes_in_their_language(
    tmp_path, language, line
):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        await updates(tmp_path, http, chats, language=language).check()
    question, options = chats.asked[0]
    assert line in question
    assert options == [strings(language).update_install, strings(language).update_later]


@respx.mock
async def test_it_looks_once_a_day_and_never_with_never(tmp_path):
    route = respx.mock.get(RELEASES).respond(json=[])
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats)
        await update.check()
        await update.check()
        assert route.call_count == 1
        update.set_mode("never")
        update.clock.now += 2 * 86400
        await update.check()
    assert route.call_count == 1


def test_it_looks_and_installs_by_itself_during_the_day_only(tmp_path):
    chats = Chats()
    clock = Clock(datetime(2026, 12, 7, 23, 30, tzinfo=ZoneInfo("Europe/Paris")).timestamp())
    update = updates(tmp_path, httpx.AsyncClient(), chats, clock=clock)
    assert not update.daytime()
    clock.now = NOON
    assert update.daytime()


@respx.mock
async def test_install_tapped_asks_the_root_side_and_says_it_started(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats)
        await update.check()
        said = await update.answer("q1", [strings("fr").update_install])
    assert said == strings("fr").update_installing.format(version="1.4.0")
    # The request is the version and nothing else, whole (written aside, then renamed).
    assert (tmp_path / "request" / "update").read_text() == "v1.4.0\n"
    assert not list((tmp_path / "request").glob(".*"))
    # One at a time: a second tap is refused while it runs.
    assert update.busy()
    again = await update.answer("q1", [strings("fr").update_install])
    assert again == strings("fr").update_failed.format(
        version="1.4.0", reason=strings("fr").update_reason_busy
    )
    # Not ours: another question's tap is left to its owner.
    assert await update.answer("q9", [strings("fr").update_install]) is None


@respx.mock
async def test_not_now_is_kept_and_nothing_is_asked_of_root(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats, language="en")
        await update.check()
        said = await update.answer("q1", [strings("en").update_later])
    assert said == strings("en").update_declined.format(current="1.3.0")
    assert not (tmp_path / "request" / "update").exists()
    assert update.state["declined"] == ["1.4.0"]


@respx.mock
async def test_success_is_told_once_after_the_restart(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats)
        await update.check()
        await update.answer("q1", [strings("fr").update_install])
        say_status(tmp_path, "restarting", at="t0")
        await update.follow()
        assert chats.told == []
        say_status(tmp_path, "done", at="t1")
        # The agent started again on the new release: a new SelfUpdate reads the same state.
        after = updates(tmp_path, http, chats)
        await after.follow()
        await after.follow()
    assert chats.told == [strings("fr").update_done.format(version="1.4.0")]
    assert after.state["requested"] is None and not after.busy()


@respx.mock
async def test_a_rollback_is_told_with_why_and_never_installed_again_by_itself(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats, mode="auto")
        await update.check()
        assert chats.told[0].startswith("Lineup 1.4.0 est sorti")
        assert (tmp_path / "request" / "update").read_text() == "v1.4.0\n"
        (tmp_path / "request" / "update").unlink()
        say_status(tmp_path, "rolled_back", "unhealthy")
        await update.follow()
        s = strings("fr")
        assert chats.told[-1] == s.update_rolled_back.format(
            version="1.4.0", previous="1.3.0", reason=s.update_reason_unhealthy
        )
        assert update.state["failed"] == ["1.4.0"]
        # Auto never tries the same release again by itself.
        update.state["proposed"].clear()
        await update.act(update.latest)
    assert not (tmp_path / "request" / "update").exists()
    assert chats.asked[-1][0].startswith("Lineup 1.4.0 est prêt")


async def test_a_broken_update_says_the_server_needs_a_look(tmp_path):
    chats = Chats()
    update = updates(tmp_path, httpx.AsyncClient(), chats, language="en")
    say_status(tmp_path, "broken", "unhealthy")
    await update.follow()
    assert "needs a look" in chats.told[0] and "lineup-agent.tech/docs/updates/" in chats.told[0]


async def test_a_status_it_cannot_read_is_ignored(tmp_path):
    chats = Chats()
    update = updates(tmp_path, httpx.AsyncClient(), chats)
    (tmp_path / "status").mkdir()
    for text in (
        "{",
        "[]",
        '{"state": "rm -rf", "at": "t1"}',
        # No time: it could not be told once only, so it is not told.
        '{"state": "done", "version": "1.4.0"}',
        '{"state": "done", "version": "$(x)", "at": "t2"}',
    ):
        (tmp_path / "status" / "update.json").write_text(text)
        await update.follow()
    # The last one is told, its version left out.
    assert chats.told == [strings("fr").update_done.format(version="?")]


@respx.mock
async def test_a_server_installed_by_hand_is_told_once_how(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats()
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats, installable=False, language="en")
        await update.check()
        update.clock.now += 2 * 86400
        await update.check()
    assert chats.asked == [] and len(chats.told) == 1
    assert "updated by hand" in chats.told[0] and "Your server updates itself." in chats.told[0]


@respx.mock
async def test_with_no_chat_to_take_it_the_proposal_waits_for_the_next_look(tmp_path):
    github(respx.mock, "v1.4.0")
    chats = Chats(take=False)
    async with httpx.AsyncClient() as http:
        update = updates(tmp_path, http, chats)
        await update.check()
        assert "1.4.0" not in update.state["proposed"]
        chats.take = True
        update.clock.now += 25 * 3600
        await update.check()
    assert update.state["proposed"]["1.4.0"] == "q2"


@respx.mock
async def test_a_release_without_notes_is_still_proposed(tmp_path):
    github(respx.mock, "v1.4.0", notes=None)
    chats = Chats()
    async with httpx.AsyncClient() as http:
        await updates(tmp_path, http, chats).check()
    assert len(chats.asked) == 1 and "1.4.0" in chats.asked[0][0]


# --- The app's routes -----------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("HUB_ENABLED", "true")
    monkeypatch.setenv("HUB_DIR", str(tmp_path / "hub"))
    (tmp_path / "request").mkdir()
    monkeypatch.setenv("SELF_UPDATE_REQUESTS", str(tmp_path / "request"))
    monkeypatch.setenv("SELF_UPDATE_STATUS", str(tmp_path / "status" / "update.json"))
    get_settings.cache_clear()
    with TestClient(main.app) as test_client:
        code = test_client.post(
            "/hub/v1/pairing-codes",
            json={"kind": "app"},
            headers={"Authorization": "Bearer secret-token"},
        ).json()["code"]
        token = test_client.post(
            "/hub/v1/devices/pair", json={"code": code, "platform": "ios"}
        ).json()["token"]
        test_client.headers["Authorization"] = f"Bearer {token}"
        yield test_client
    get_settings.cache_clear()


def test_the_app_reads_and_chooses_the_mode(client):
    got = client.get("/hub/v1/updates").json()
    assert got["mode"] == "ask" and got["current"] == __version__
    assert got["installable"] is True and got["latest"] is None
    changed = client.put("/hub/v1/updates", json={"mode": "auto"})
    assert changed.status_code == 200 and changed.json()["mode"] == "auto"
    assert client.app.state.self_update.mode == "auto"
    refused = client.put("/hub/v1/updates", json={"mode": "sometimes"})
    assert refused.status_code == 422 and refused.json()["field"] == "mode"


def test_the_app_installs_only_the_release_found(client):
    update = client.app.state.self_update
    answer = client.post("/hub/v1/updates/install", json={"version": "1.4.0"})
    assert answer.status_code == 409 and answer.json()["code"] == "not_latest"
    update.current = "1.3.0"
    update.state["latest"] = {"version": "1.4.0", "published_at": "", "notes": NOTES["notes"]}
    got = client.get("/hub/v1/updates", params={"lang": "es"}).json()
    assert got["latest"]["notes"][0] == "Tu servidor se actualiza."
    assert client.post("/hub/v1/updates/install", json={"version": "x"}).status_code == 422
    started = client.post("/hub/v1/updates/install", json={"version": "1.4.0"})
    assert started.status_code == 202 and started.json()["installing"] is True
    assert Path(get_settings().self_update_requests, "update").read_text() == "v1.4.0\n"
    busy = client.post("/hub/v1/updates/install", json={"version": "1.4.0"})
    assert busy.status_code == 409 and busy.json()["code"] == "busy"


def test_the_routes_need_a_paired_app(client):
    del client.headers["Authorization"]
    assert client.get("/hub/v1/updates").status_code == 401
    assert client.put("/hub/v1/updates", json={"mode": "never"}).status_code == 401


def test_the_agent_gets_the_tools_of_the_same_updates(client):
    names = client.app.state.agent.tools.names()
    assert {"server_version", "install_server_update"} <= names


@pytest.mark.asyncio
async def test_a_look_now_is_limited_to_one_every_fifteen_minutes(tmp_path):
    clock = Clock()
    async with httpx.AsyncClient() as http, respx.mock() as router:
        github(router, "v1.3.0", "v1.4.0")
        update = updates(tmp_path, http, Chats(), clock=clock)
        await update.look()
        assert update.latest is not None and update.latest.version == "1.4.0"
        asked = router.calls.call_count
        github(router, "v1.3.0", "v1.4.0", "v1.4.1")
        router.get(NOTES_URL.format(repository=REPOSITORY, tag="v1.4.1", version="1.4.1")).respond(
            404
        )
        await update.look()
        assert router.calls.call_count == asked
        clock.now += 16 * 60
        await update.look()
        assert update.latest.version == "1.4.1"


@pytest.mark.asyncio
async def test_a_failed_look_counts_too_and_nothing_is_proposed_by_it(tmp_path):
    chats = Chats()
    async with httpx.AsyncClient() as http, respx.mock() as router:
        router.get(RELEASES).respond(500)
        update = updates(tmp_path, http, chats)
        await update.look()
        await update.look()
        assert router.calls.call_count == 1
        github(router, "v1.3.0", "v1.4.0")
        update.clock.now += 16 * 60
        await update.look()
    assert update.latest is not None and chats.asked == []


def test_the_app_checks_now_and_gets_the_updates(client, monkeypatch):
    update = client.app.state.self_update
    update.current = "1.3.0"
    found = {"version": "1.4.0", "published_at": "", "notes": NOTES["notes"]}

    async def newest(current):
        from lineup_agent.self_update import Release

        return Release.of(found)

    monkeypatch.setattr(update.feed, "newest", newest)
    got = client.post("/hub/v1/updates/check", params={"lang": "es"})
    assert got.status_code == 200
    assert got.json()["latest"]["version"] == "1.4.0"
    assert got.json()["latest"]["notes"][0] == "Tu servidor se actualiza."
    assert got.json()["checked_at"] is not None


def test_checking_needs_a_paired_app(client):
    del client.headers["Authorization"]
    assert client.post("/hub/v1/updates/check").status_code == 401
