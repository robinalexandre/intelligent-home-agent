"""Asking Lineup on the phone for a fresh position (hub_locate.py, docs/hub-api.md §15): the
silent push, the answer tied to its request, the limits, and the departure it decides."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from lineup_agent.departure import Departure, Whereabouts
from lineup_agent.hub_apns import ApnsResult, Push
from lineup_agent.hub_locate import MAX_PER_DAY, MIN_GAP, REQUEST_PREFIX, PhoneLocator
from lineup_agent.hub_location import HubLocation, LocationStore
from lineup_agent.hub_push import PushCenter, locate_payload
from lineup_agent.hub_relay import APS_KEYS
from lineup_agent.hub_store import HubStore
from tests.test_departure import HOME_ZONE, MIDDAY, OFF_WIFI, PHONE, Watched

NOW = datetime(2026, 12, 9, 9, 30, tzinfo=UTC)
TOKEN_PHONE = "aa" * 32
TOKEN_MAC = "bb" * 32
AT_HOME = (45.00018, 4.99991)
AWAY = (45.008, 5.012)


def iso(when: datetime) -> str:
    return when.isoformat().replace("+00:00", "Z")


def fix(device: str, at: datetime, spot=AT_HOME, accuracy=16.0) -> dict:
    return {
        "latitude": spot[0],
        "longitude": spot[1],
        "accuracy_m": accuracy,
        "recorded_at": iso(at),
        "received_at": iso(at),
        "source": "manual",
        "device": device,
    }


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class FakeRelay:
    """The relay and the phone behind it: what was pushed, and the app's answer when set."""

    topic = None

    def __init__(self) -> None:
        self.sent: list[Push] = []
        self.answer = ApnsResult(200)
        self.app = None

    async def send(self, push: Push) -> ApnsResult:
        self.sent.append(push)
        if self.app is not None and self.answer.ok:
            asyncio.get_running_loop().call_soon(self.app, push)
        return self.answer

    async def aclose(self) -> None:
        pass


@pytest.fixture
def hub(tmp_path):
    store = HubStore(tmp_path / "hub.sqlite", now=lambda: NOW)
    yield store
    store.close()


def device(hub: HubStore, token: str | None, name: str = "iPhone") -> str:
    code = hub.mint_code("app", None, "agent").code
    paired, _ = hub.pair(code, None, "ios", None, None, name)
    if token:
        hub.set_push(paired.id, token, "production", {})
    return paired.id


def where(tmp_path) -> HubLocation:
    return HubLocation(LocationStore(tmp_path / "location.json"), zones=lambda: [dict(HOME_ZONE)])


def locator(hub, tmp_path, *, relayed=True, timeout=0.3, clock=None):
    relay = FakeRelay()
    center = PushCenter(hub, relay, "UTC", relayed=relayed)
    location = where(tmp_path)
    found = PhoneLocator(location, center, timeout=timeout, clock=clock or Clock(NOW))
    return found, relay, location


def request_of(push: Push) -> str:
    return push.payload.get("ref") or push.payload["hub"]["locate"]


# --- The push ------------------------------------------------------------------------------


def test_the_push_is_silent_and_carries_the_request_both_ways():
    relayed = locate_payload("loc_1", relayed=True)
    assert relayed == {"aps": {"content-available": 1}, "ref": "loc_1"}
    assert set(relayed["aps"]) <= APS_KEYS and set(relayed) == {"aps", "ref"}
    direct = locate_payload("loc_1", relayed=False)
    assert direct["aps"] == {"content-available": 1}
    # An older app reads hub.changed and sends a fresh position by itself.
    assert direct["hub"] == {"changed": ["location"], "cleared": [], "locate": "loc_1"}


async def test_only_the_phones_sharing_their_location_are_asked(hub, tmp_path):
    phone = device(hub, TOKEN_PHONE)
    mac = device(hub, TOKEN_MAC, "Mac")
    device(hub, None, "iPad")
    found, relay, location = locator(hub, tmp_path)
    location.record(fix(phone, NOW - timedelta(minutes=26)))
    assert found.sharing() == {phone}
    assert await found.locate() is None  # nobody answers
    assert [p.token for p in relay.sent] == [TOKEN_PHONE]
    push = relay.sent[0]
    assert (push.push_type, push.priority, push.collapse_id) == ("background", 5, None)
    assert "alert" not in push.payload["aps"] and "sound" not in push.payload["aps"]
    assert request_of(push).startswith(REQUEST_PREFIX)
    assert mac not in found.sharing()


async def test_nothing_is_asked_without_a_phone_sharing_or_pushes(hub, tmp_path):
    device(hub, TOKEN_PHONE)
    found, relay, _ = locator(hub, tmp_path)
    assert await found.locate() is None and relay.sent == []
    off, relay, location = locator(hub, tmp_path / "off", timeout=0)
    location.record(fix(device(hub, TOKEN_MAC), NOW))
    assert not off.enabled and await off.locate() is None and relay.sent == []


async def test_a_push_nobody_took_is_not_waited_for(hub, tmp_path):
    phone = device(hub, TOKEN_PHONE)
    found, relay, location = locator(hub, tmp_path, timeout=30)
    location.record(fix(phone, NOW - timedelta(hours=1)))
    relay.answer = ApnsResult(500)
    assert await asyncio.wait_for(found.locate(), 2) is None


# --- The answer ----------------------------------------------------------------------------


async def test_the_answer_of_the_phone_asked_ends_the_wait(hub, tmp_path):
    phone = device(hub, TOKEN_PHONE)
    found, relay, location = locator(hub, tmp_path, timeout=5)
    location.record(fix(phone, NOW - timedelta(minutes=26)))
    fresh = fix(phone, NOW + timedelta(seconds=4))
    relay.app = lambda push: found.answer(request_of(push), phone, fresh)
    assert await asyncio.wait_for(found.locate(), 2) == fresh
    # Good for one answer only.
    assert not found.answer(request_of(relay.sent[0]), phone, fresh)


async def test_an_answer_to_another_request_or_from_another_device_is_ignored(hub, tmp_path):
    phone = device(hub, TOKEN_PHONE)
    other = device(hub, TOKEN_MAC, "Other")
    found, relay, location = locator(hub, tmp_path)
    location.record(fix(phone, NOW - timedelta(minutes=26)))
    answers = []

    def app(push):
        request = request_of(push)
        answers.append(found.answer(request + "x", phone, fix(phone, NOW)))
        answers.append(found.answer("loc_" + "0" * 24, phone, fix(phone, NOW)))
        answers.append(found.answer(request, other, fix(other, NOW)))
        answers.append(found.answer(request, phone, fix(phone, NOW - timedelta(minutes=20))))
        answers.append(found.answer(42, phone, fix(phone, NOW)))

    relay.app = app
    assert await found.locate() is None
    assert answers == [False] * 5


async def test_an_answer_after_the_wait_is_an_ordinary_position(hub, tmp_path):
    phone = device(hub, TOKEN_PHONE)
    found, relay, location = locator(hub, tmp_path, timeout=0.1)
    location.record(fix(phone, NOW - timedelta(minutes=26)))
    assert await found.locate() is None
    assert not found.answer(request_of(relay.sent[0]), phone, fix(phone, NOW))


async def test_requests_are_rate_limited(hub, tmp_path):
    phone = device(hub, TOKEN_PHONE)
    clock = Clock(NOW)
    found, relay, location = locator(hub, tmp_path, timeout=0.01, clock=clock)
    location.record(fix(phone, NOW - timedelta(hours=1)))
    await found.locate()
    clock.now = NOW + MIN_GAP - timedelta(seconds=1)
    await found.locate()
    assert len(relay.sent) == 1
    for step in range(1, MAX_PER_DAY + 3):
        clock.now = NOW + MIN_GAP * step
        await found.locate()
    assert len(relay.sent) == MAX_PER_DAY
    clock.now = NOW + timedelta(days=1, minutes=1)
    await found.locate()
    assert len(relay.sent) == MAX_PER_DAY + 1


# --- The departure it decides --------------------------------------------------------------

GONE = MIDDAY + timedelta(minutes=15)


def departure(home, tmp_path, location, ask):
    return Departure(
        home.registry(),
        state_file=tmp_path / "departure.json",
        wifi_device=PHONE,
        wifi_minutes=20,
        whereabouts=Whereabouts(location, clock=lambda: home.now),
        locate=ask,
        clock=lambda: home.now,
    )


async def off_the_wifi(home, check) -> bool:
    assert not await check.look_at_wifi()
    home.off_wifi(OFF_WIFI)
    home.now = GONE
    return await check.look_at_wifi()


class Phone:
    """Lineup on the phone, as the departure's ``locate`` sees it through a fake relay."""

    def __init__(self, hub, tmp_path, *, answers_at=AT_HOME, with_id=True, timeout=1.0):
        self.home = Watched()
        self.id = device(hub, TOKEN_PHONE)
        self.found, self.relay, self.location = locator(
            hub, tmp_path, timeout=timeout, clock=lambda: self.home.now
        )
        # The 2026-12-09 case: Lineup's last position, at home, 26 minutes old.
        self.location.record(fix(self.id, GONE - timedelta(minutes=26)))
        self.answers_at = answers_at
        self.with_id = with_id
        self.relay.app = self.answer

    def answer(self, push: Push) -> None:
        if self.answers_at is None:
            return
        sent = fix(self.id, self.home.now, self.answers_at)
        self.location.record(sent)
        if self.with_id:
            self.found.answer(request_of(push), self.id, sent)

    def departure(self, tmp_path):
        return departure(self.home, tmp_path, self.location, self.found.ask)


async def test_a_stale_position_and_the_phone_answering_at_home_is_no_departure(hub, tmp_path):
    phone = Phone(hub, tmp_path)
    check = phone.departure(tmp_path)
    assert not await off_the_wifi(phone.home, check)
    assert len(phone.relay.sent) == 1 and not check.away
    # Still off the Wi-Fi later: the answer still holds, the phone is not asked again.
    phone.home.now = GONE + timedelta(minutes=30)
    assert not await check.look_at_wifi()
    assert len(phone.relay.sent) == 1


async def test_a_stale_position_and_the_phone_answering_away_is_a_departure(hub, tmp_path):
    phone = Phone(hub, tmp_path, answers_at=AWAY)
    assert await off_the_wifi(phone.home, phone.departure(tmp_path))
    assert len(phone.relay.sent) == 1


async def test_no_answer_in_time_and_the_wifi_decides(hub, tmp_path):
    phone = Phone(hub, tmp_path, answers_at=None, timeout=0.1)
    check = phone.departure(tmp_path)
    assert await off_the_wifi(phone.home, check)
    assert check.away and len(phone.relay.sent) == 1


async def test_an_older_app_answering_without_the_id_still_counts(hub, tmp_path):
    # Straight to Apple, an older app answers hub.changed with a fresh position, no id.
    phone = Phone(hub, tmp_path, with_id=False, timeout=0.2)
    assert not await off_the_wifi(phone.home, phone.departure(tmp_path))


async def test_a_fresh_position_needs_no_question(tmp_path):
    asked = []

    async def ask():
        asked.append(True)
        return True

    for spot, gone in ((AT_HOME, False), (AWAY, True)):
        home = Watched()
        folder = tmp_path / str(gone)
        location = where(folder)
        location.record(fix("d_1", MIDDAY + timedelta(minutes=8), spot))
        assert await off_the_wifi(home, departure(home, folder, location, ask)) is gone
    assert asked == []


async def test_the_phone_is_asked_once_per_time_off_the_wifi(tmp_path):
    asked = []

    async def ask():
        asked.append(True)
        return False

    home = Watched()
    check = departure(home, tmp_path, where(tmp_path), ask)
    assert await off_the_wifi(home, check)
    home.now = GONE + timedelta(minutes=5)
    assert not await check.look_at_wifi()
    assert len(asked) == 1
    # Back on the Wi-Fi, then off it again: a new departure, asked anew.
    home.phone = {"device": PHONE, "connected": True}
    home.now = GONE + timedelta(minutes=30)
    await check.look_at_wifi()
    home.off_wifi(iso(home.now))
    home.now += timedelta(minutes=25)
    assert await check.look_at_wifi()
    assert len(asked) == 2


async def test_asking_that_fails_leaves_the_wifi_to_decide(tmp_path):
    async def ask():
        raise RuntimeError("relay down")

    home = Watched()
    assert await off_the_wifi(home, departure(home, tmp_path, where(tmp_path), ask))
