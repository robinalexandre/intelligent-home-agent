import asyncio
import logging
from types import SimpleNamespace

import pytest

from intelligent_home_agent import main
from intelligent_home_agent.icloud_web import FIND_MY_RENEW, RENEW, ICloudWeb, find_my_renew
from intelligent_home_agent.tools import ToolError, ToolRegistry, build_find_my_tools, find_my
from intelligent_home_agent.tools.find_my import FindMy, device_from

HOME = (0.0, 0.0)
IPHONE = {
    "id": "phone-1",
    "name": "Sam's iPhone",
    "deviceDisplayName": "iPhone 15",
    "deviceStatus": "200",
    "batteryLevel": 0.84,
    "batteryStatus": "NotCharging",
    "lowPowerMode": False,
    "location": {
        "latitude": 0.00001,
        "longitude": -0.00002,
        "horizontalAccuracy": 9.4,
        "timeStamp": 1792844911957,
    },
}
WATCH = {
    "id": "watch-1",
    "name": "Sam’s Apple Watch",
    "deviceDisplayName": "Apple Watch SE",
    "deviceStatus": "203",
    "batteryLevel": 0.0,
    "batteryStatus": "Unknown",
}


def test_unknown_battery_is_none_not_zero():
    assert device_from(IPHONE, True).battery == 84
    watch = device_from(WATCH, False)
    assert watch.battery is None and watch.status == "offline" and watch.latitude is None
    flat = device_from({**WATCH, "batteryStatus": "Charging"}, False)
    assert flat.battery == 0 and flat.charging == "charging"


class FakeDevice:
    def __init__(self, data):
        self.data = data
        self.sound_available = True
        self.rang = False

    def play_sound(self):
        self.rang = True


class FakeManager(list):
    def __init__(self, devices):
        super().__init__(devices)
        self.refreshes = []
        self.user_info = {"membersInfo": {"prs-jo": {"firstName": "JO"}}}

    def refresh(self, locate):
        self.refreshes.append(locate)


FAMILY_PHONE = {**IPHONE, "id": "jo-1", "name": "Jo (2)", "prsId": "prs-jo"}


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(find_my, "LOCATE_WAIT_SECONDS", 0)
    return FakeManager([FakeDevice(IPHONE), FakeDevice(WATCH), FakeDevice(FAMILY_PHONE)])


def tools_for(manager):
    api = SimpleNamespace(
        devices=manager, data={"ok": 1}, requires_2fa=False, is_trusted_session=True
    )
    source = FindMy(ICloudWeb("sam@example.com", "unused", opener=lambda *_: api))
    return build_find_my_tools(source, "Europe/Rome", HOME)


async def test_devices_are_located_now_and_placed_against_home(ctx, manager):
    devices, _ = tools_for(manager)

    result = await devices.handler({"name": "iphone"}, ctx)

    assert manager.refreshes == [True, False]
    (phone,) = result["devices"]
    assert phone["battery_percent"] == 84 and phone["status"] == "online"
    assert phone["location"]["at_home"] is True and phone["location"]["km_from_home"] == 0.0
    assert phone["location"]["map"] == "https://maps.apple.com/?ll=0.00001,-0.00002"
    assert phone["owner"] == "the user"
    assert not devices.taints and not devices.needs_clean_turn


async def test_family_devices_on_request_with_their_owner(ctx, manager):
    devices, ring = tools_for(manager)

    mine = await devices.handler({}, ctx)
    family = await devices.handler({"family": True, "name": "jo"}, ctx)

    assert {d["id"] for d in mine["devices"]} == {"phone-1", "watch-1"}
    (phone,) = family["devices"]
    assert phone["owner"] == "Jo" and phone["model"] == "iPhone 15"
    assert await ring.summary({"id": "jo-1"}) == ('Play a sound on "Jo (2)" (iPhone 15, Jo\'s)')


async def test_a_location_read_opens_no_new_site_but_ringing_still_runs(ctx, manager):
    devices, ring = tools_for(manager)

    await devices.handler({"name": "iphone"}, ctx)

    assert ctx.account_read and not ctx.tainted
    registry = ToolRegistry([devices, ring])
    result = await registry.run("play_sound_on_device", {"id": "phone-1"}, ctx)
    assert result["status"] == "ringing"


async def test_ringing_waits_after_a_read_and_names_the_device(ctx, manager):
    devices, ring = tools_for(manager)
    assert ring.needs_clean_turn and ring.proposable
    with pytest.raises(ToolError, match="find_my_devices"):
        await ring.summary({"id": "phone-1"})

    await devices.handler({}, ctx)
    assert await ring.summary({"id": "phone-1"}) == ('Play a sound on "Sam\'s iPhone" (iPhone 15)')
    result = await ring.handler({"id": "phone-1"}, ctx)

    assert result["status"] == "ringing" and manager[0].rang and not manager[1].rang
    assert result["owner"] == "the user"
    with pytest.raises(ToolError, match="find_my_devices"):
        await ring.handler({"id": "nope"}, ctx)


def refusing(exc_type):
    """A pyicloud service whose Find My raises exc_type, as pyicloud does when Apple answers
    450 and the saved session token can't clear it; the rest of the session still works."""

    class Api(SimpleNamespace):
        @property
        def devices(self):
            raise exc_type("sam@example.com", None)

    opened = []

    def opener(*_):
        opened.append(1)
        return Api(data={"ok": 1}, requires_2fa=False, is_trusted_session=True)

    return ICloudWeb("sam@example.com", "unused", opener=opener), opened


async def test_find_my_asking_for_a_fresh_login_leaves_the_session_to_the_other_apps(ctx):
    from pyicloud.exceptions import PyiCloudAuthRequiredException

    icloud, opened = refusing(PyiCloudAuthRequiredException)
    devices, _ = build_find_my_tools(FindMy(icloud), "Europe/Rome", HOME)

    for _ in range(2):
        with pytest.raises(ToolError) as caught:
            await devices.handler({}, ctx)
        assert str(caught.value) == FIND_MY_RENEW
    assert opened == [1]


async def test_find_my_failing_to_log_in_again_by_itself_asks_its_own_login(ctx, caplog):
    # On 450 pyicloud logs in again with the saved session token; Apple refuses it (421) and
    # the password fallback has none: pyicloud raises the login failure, not the 450.
    from pyicloud.exceptions import PyiCloudFailedLoginException

    icloud, opened = refusing(PyiCloudFailedLoginException)
    devices, ring = build_find_my_tools(FindMy(icloud), "Europe/Rome", HOME)

    with caplog.at_level(logging.WARNING):
        with pytest.raises(ToolError) as caught:
            await devices.handler({}, ctx)
        with pytest.raises(ToolError) as rang:
            await ring.handler({"id": "phone-1"}, ctx)
    assert str(caught.value) == str(rang.value) == FIND_MY_RENEW
    assert "Reminders and Notes still work" in FIND_MY_RENEW
    assert "Find My could not log in again by itself: PyiCloudFailedLoginException" in caplog.text
    # The account session is kept for Reminders and Notes, not reopened.
    assert await icloud.run(lambda api: api.data) == {"ok": 1}
    assert opened == [1]


async def test_a_reminders_call_refused_still_drops_the_whole_session():
    from pyicloud.exceptions import PyiCloudFailedLoginException

    icloud, opened = refusing(PyiCloudFailedLoginException)

    def reminders(api):
        raise PyiCloudFailedLoginException("Invalid authentication token.")

    with pytest.raises(ToolError) as caught:
        await icloud.run(reminders)
    assert str(caught.value) == RENEW
    assert await icloud.run(lambda api: api.data) == {"ok": 1}
    assert opened == [1, 1]


def test_find_my_s_message_leads_to_the_chat_login_first():
    chat = find_my_renew(chat=True)
    assert chat.index("icloud_login") < chat.index("docker compose")
    assert "Offer that login" in chat and "password again" in chat


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def keep_alive_setup(manager):
    api = SimpleNamespace(
        devices=manager, data={"ok": 1}, requires_2fa=False, is_trusted_session=True
    )
    clock = Clock()
    slept = []

    async def sleep(seconds):
        slept.append(seconds)
        clock.now += seconds
        if len(slept) >= 3:
            raise asyncio.CancelledError

    icloud = ICloudWeb("sam@example.com", "unused", opener=lambda *_: api)
    source = FindMy(icloud, keep_alive_seconds=300, clock=clock, sleep=sleep)
    return icloud, source, clock, slept


async def test_the_keep_alive_asks_the_device_list_without_locating(manager):
    _, source, _, slept = keep_alive_setup(manager)

    with pytest.raises(asyncio.CancelledError):
        await source.keep_alive()

    assert slept == [300, 300, 300]
    assert manager.refreshes == [False, False]
    assert not source.login_needed


async def test_the_keep_alive_stops_once_find_my_wants_the_login_until_the_next_one(
    ctx, manager, caplog
):
    from pyicloud.exceptions import PyiCloudAuthRequiredException

    icloud, source, clock, _ = keep_alive_setup(manager)
    devices, _ = build_find_my_tools(source, "Europe/Rome", HOME)
    assert await source.ping()
    clock.now += 47 * 60

    def refuse(locate):
        raise PyiCloudAuthRequiredException("sam@example.com", None)

    manager.refresh = refuse
    with caplog.at_level(logging.WARNING):
        assert not await source.ping()
    assert "Find My wants the login again, 47 min after its last answer" in caplog.text
    assert source.login_needed
    # Quiet from then on: no request until the user logs in again.
    assert not await source.ping()
    assert manager.refreshes == [False]
    with pytest.raises(ToolError, match="Find My asks for the Apple ID password again"):
        await devices.handler({}, ctx)

    manager.refresh = lambda locate: manager.refreshes.append(locate)
    icloud.adopt(SimpleNamespace(devices=manager, data={"ok": 2}))
    assert not source.login_needed
    assert await source.ping()
    assert manager.refreshes == [False, False]


async def test_a_successful_call_after_a_login_on_the_server_restarts_the_keep_alive(ctx, manager):
    _, source, _, _ = keep_alive_setup(manager)
    source._answered_at = None
    devices, _ = build_find_my_tools(source, "Europe/Rome", HOME)
    assert not await source.ping()

    await devices.handler({}, ctx)

    assert not source.login_needed
    assert await source.ping()


async def test_an_outage_leaves_the_keep_alive_trying(manager, caplog):
    from pyicloud.exceptions import PyiCloudConnectionException

    _, source, _, _ = keep_alive_setup(manager)

    def offline(locate):
        raise PyiCloudConnectionException("Request failed to iCloud")

    manager.refresh = offline
    with caplog.at_level(logging.WARNING):
        assert not await source.ping()
    assert "Find My keep-alive failed: iCloud unavailable" in caplog.text
    assert not source.login_needed


def test_the_keep_alive_runs_with_the_app_unless_set_to_zero(monkeypatch, tmp_path):
    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_API_TOKEN", "secret-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("ICLOUD_APPLE_ID", "sam@example.com")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    def keep_alives(minutes):
        monkeypatch.setenv("ICLOUD_FIND_MY_KEEP_ALIVE_MINUTES", minutes)
        registry = main.build_registry(main.Settings(_env_file=None), None, None, None)
        return [job for job in registry.jobs if getattr(job, "__name__", "") == "keep_alive"]

    (job,) = keep_alives("5")
    assert job.__self__._every == 300
    assert keep_alives("0") == []
