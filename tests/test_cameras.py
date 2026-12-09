"""The home's cameras seen now (tools/cameras.py): Netatmo's live snapshot, an RTSP stream,
an Aqara camera woken for its picture and turned, and the media Netatmo kept of an event.
No address or login ever shows."""

import json
import logging
import random
import traceback
from io import BytesIO

import httpx
import pytest
import respx
from PIL import Image

from lineup_agent.conversations import Conversation
from lineup_agent.tools import ToolContext, ToolError, ToolRegistry
from lineup_agent.tools.cameras import (
    MAX_VIDEO_SECONDS,
    NO_STREAM,
    RTSP_OPTIONS,
    RTSP_TIMEOUT,
    Asleep,
    RtspCamera,
    build_camera_tools,
    checked_stream,
    hls_to_mp4,
    parse_rtsp_cameras,
    rtsp_frame,
)
from lineup_agent.tools.netatmo import TOKEN_URL, Netatmo, NetatmoAuth


async def test_only_an_rtsp_stream_on_the_home_network_is_opened(monkeypatch):
    """FFmpeg opens a camera's stream and nothing else: no file, no web page, no list of
    other sources, never the server itself or the cloud's metadata; without a proxy, the
    address checked is the one connected to."""
    from lineup_agent import dev_providers

    async def resolve(host: str, port: int) -> list[str]:
        return {"camera.home": ["192.168.1.60"], "evil.home": ["127.0.0.1"]}[host]

    monkeypatch.setattr(dev_providers, "resolve", resolve)
    assert RTSP_OPTIONS["protocol_whitelist"] == "rtsp,rtp,tcp,udp,tls"
    for bad in (
        "file:///etc/passwd",
        "http://192.168.1.60/x.jpg",
        "concat:rtsp://192.168.1.60/a|file:///etc/passwd",
        "rtsp://u:p@127.0.0.1:554/ch1",
        "rtsp://169.254.169.254/ch1",
        "rtsp://evil.home/ch1",
    ):
        assert await checked_stream(bad, None) is None, bad
    assert await checked_stream("rtsp://cam:s3cret@192.168.1.60:8554/ch1", None) == (
        "rtsp://cam:s3cret@192.168.1.60:8554/ch1"
    )
    named = await checked_stream("rtsp://u:pw@camera.home:8554/ch1", None)
    assert named == "rtsp://u:pw@192.168.1.60:8554/ch1"
    # Through the proxy, a name is resolved at home; an address is still checked.
    proxied = await checked_stream("rtsp://camera.home/ch1", "http://proxy:1055")
    assert proxied == "rtsp://camera.home/ch1"
    assert await checked_stream("rtsp://127.0.0.1/ch1", "http://proxy:1055") is None


TZ = "Europe/Paris"
RTSP = "rtsp://cam:s3cret@192.168.1.60:8554/ch1"
LOUNGE = RtspCamera("Lounge", RTSP)
PROXY = "http://proxy.example.com:1055"
VPN = "https://vpn.netatmo.example.com/restricted/10.0.0.1/0123456789abcdef/MTU0,,"
CAMERA = "70:ee:50:00:00:01"
HOMES = {
    "status": "ok",
    "body": {
        "homes": [
            {
                "id": "h1",
                "name": "Home",
                "modules": [{"id": CAMERA, "type": "NACamera", "name": "Entrance"}],
            }
        ]
    },
}
STATUS = {
    "status": "ok",
    "body": {"home": {"id": "h1", "modules": [{"id": CAMERA, "monitoring": "on", "vpn_url": VPN}]}},
}
OFF = {"status": "ok", "body": {"home": {"id": "h1", "modules": [{"id": CAMERA}]}}}
PICTURE_URL = "https://pictures.netatmo.example.com/production/abc"
EVENTS = {
    "status": "ok",
    "body": {
        "home": {
            "id": "h1",
            "events": [
                {
                    "id": "e2",
                    "type": "movement",
                    "time": 1763535600,
                    "camera_id": CAMERA,
                    "snapshot": {"url": PICTURE_URL},
                    "video_id": "v1",
                    "video_status": "available",
                },
                {
                    "id": "e1",
                    "type": "person",
                    "time": 1763535000,
                    "camera_id": CAMERA,
                    "snapshot": {"id": "img1", "key": "k1"},
                },
                {"id": "e0", "type": "on", "time": 1763534000, "camera_id": CAMERA},
            ],
        }
    },
}


def jpeg(color: str = "red") -> bytes:
    out = BytesIO()
    Image.new("RGB", (8, 6), color).save(out, "JPEG")
    return out.getvalue()


def room() -> bytes:
    """A picture with something in it: a dark half and a light half."""
    image = Image.new("L", (64, 36), 40)
    image.paste(200, (32, 0, 64, 36))
    out = BytesIO()
    image.convert("RGB").save(out, "JPEG")
    return out.getvalue()


GRAY = jpeg("gray")


def image_response(data: bytes) -> httpx.Response:
    return httpx.Response(200, content=data, headers={"content-type": "image/jpeg"})


def api(path):
    return respx.route(host="api.netatmo.com", path=f"/api/{path}")


def netatmo_api(status=STATUS):
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "a1", "expires_in": 10800})
    )
    api("homesdata").respond(json=HOMES)
    api("homestatus").respond(json=status)
    api("getevents").respond(json=EVENTS)


class FakeGrab:
    def __init__(self, result=None):
        self.result = room() if result is None else result
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append((url, timeout))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def camera_tools(
    http,
    tmp_path,
    *,
    netatmo=True,
    rtsp=(LOUNGE,),
    proxy=PROXY,
    grab=None,
    remux=None,
    aqara=None,
    aqara_camera="",
    language="en",
    **settle,
):
    auth = NetatmoAuth(http, "c1", "s1", "r1", tmp_path / "netatmo.json")

    async def no_wait(seconds):
        if aqara is not None:
            aqara.calls.append(f"wait {seconds:g}")

    tools = build_camera_tools(
        TZ,
        Netatmo(http, auth) if netatmo else None,
        list(rtsp),
        proxy,
        aqara=aqara,
        aqara_camera=aqara_camera,
        pause=no_wait,
        language=language,
        **settle,
        **({"remux": remux} if remux else {}),
        **({"grab": grab} if grab else {}),
    )
    return {t.name: t for t in tools}


class FakeAqara:
    """The camera's lens: closed, it gives no stream; each call is noted in order."""

    def __init__(self, awake=False, slow_frames=0, gray_frames=0, refusals=0):
        self.is_awake = awake
        self.slow_frames = slow_frames
        self.gray_frames = gray_frames
        self.refusals = refusals
        self.calls = []

    async def awake(self):
        return self.is_awake

    async def set_awake(self, on):
        self.calls.append("wake" if on else "sleep")
        self.is_awake = on

    async def turn(self, direction, seconds):
        if self.refusals:
            self.refusals -= 1
            raise ToolError("Aqara refused the request (HTTP 200, code 302).")
        self.calls.append(f"turn {direction} {seconds:g}")

    def grab(self, url, timeout):
        if not self.is_awake:
            raise Asleep(NO_STREAM)
        if self.slow_frames:
            self.slow_frames -= 1
            raise OSError("stream not ready")
        if self.gray_frames:
            self.gray_frames -= 1
            self.calls.append("gray")
            return GRAY
        self.calls.append("frame")
        return room()


def aqara_tools(http, tmp_path, aqara, **settle):
    return camera_tools(http, tmp_path, netatmo=False, grab=aqara.grab, aqara=aqara, **settle)


def test_rtsp_cameras_are_read_from_the_setting_without_showing_a_login():
    assert parse_rtsp_cameras(f" Lounge = {RTSP} ; Garden=rtsps://h/x ;") == [
        LOUNGE,
        RtspCamera("Garden", "rtsps://h/x"),
    ]
    assert parse_rtsp_cameras("") == []
    with pytest.raises(ValueError, match="entry 2") as error:
        parse_rtsp_cameras(f"Lounge={RTSP}; http://cam:s3cret@host/")
    assert "s3cret" not in str(error.value)


@respx.mock
async def test_every_camera_is_kept_and_sent(tmp_path, ctx, caplog):
    netatmo_api()
    entrance = respx.get(f"{VPN}/live/snapshot_720.jpg").mock(return_value=image_response(jpeg()))
    lounge = FakeGrab()
    caplog.set_level(logging.DEBUG, logger="lineup_agent")
    caplog.set_level(logging.WARNING, logger="httpx")  # as main.py sets it
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, grab=lounge)
        result = await tools["take_camera_snapshot"].handler({}, ctx)

    names = result["created"]
    assert set(names) == {"Entrance", "Lounge"}
    assert names["Entrance"].startswith("Entrance ") and names["Entrance"].endswith(".jpg")
    assert names["Lounge"].startswith("Lounge ")
    kept = ctx.conversation.files[names["Entrance"]]
    assert kept.data == entrance.calls[0].response.content
    assert kept.mimetype == "image/jpeg" and kept.origin == "camera"
    assert ctx.conversation.files[names["Lounge"]].data == room()
    assert sorted(a["name"] for a in ctx.actions) == sorted(names.values())
    assert result["sent_in_chat"] is True
    assert ctx.account_read
    for secret in ("netatmo.example.com", "s3cret", "192.168.1.60"):
        assert secret not in json.dumps(result)
        assert secret not in caplog.text


@respx.mock
async def test_one_camera_alone_by_its_name_and_kept_without_sending(tmp_path, ctx):
    netatmo_api()
    entrance = respx.get(f"{VPN}/live/snapshot_720.jpg").mock(return_value=image_response(jpeg()))
    lounge = FakeGrab()
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, grab=lounge)["take_camera_snapshot"]
        result = await tool.handler({"camera": "lounge", "send": False}, ctx)

    assert list(result["created"]) == ["Lounge"]
    assert entrance.call_count == 0 and len(lounge.calls) == 1
    assert ctx.actions == []


async def test_the_stream_goes_through_a_local_tunnel_with_its_login(tmp_path, ctx):
    lounge = FakeGrab()
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=lounge)["take_camera_snapshot"]
        await tool.handler({}, ctx)
        direct = FakeGrab()
        tool = camera_tools(http, tmp_path, netatmo=False, proxy=None, grab=direct)
        await tool["take_camera_snapshot"].handler({}, ctx)

    url, timeout = lounge.calls[0]
    assert url.startswith("rtsp://cam:s3cret@127.0.0.1:") and url.endswith("/ch1")
    assert url != RTSP and timeout == RTSP_TIMEOUT
    assert direct.calls == [(RTSP, RTSP_TIMEOUT)]


@respx.mock
async def test_a_camera_off_still_gives_the_other(tmp_path, ctx):
    netatmo_api(status=OFF)
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, grab=FakeGrab())
        result = await tools["take_camera_snapshot"].handler({}, ctx)

    assert list(result["created"]) == ["Lounge"]
    assert "off or disconnected" in result["failed"]["Entrance"]


@respx.mock
async def test_a_camera_on_without_a_live_address_asks_for_a_new_login(tmp_path, ctx):
    on = {"status": "ok", "body": {"home": {"modules": [{"id": CAMERA, "monitoring": "on"}]}}}
    netatmo_api(status=on)
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, rtsp=())["take_camera_snapshot"]
        with pytest.raises(ToolError, match="lacks the live access.*netatmo_login"):
            await tool.handler({"camera": "Entrance"}, ctx)


def test_a_camera_with_no_stream_says_so_without_its_login(monkeypatch):
    class NotFound(Exception):
        pass

    class FakeAv:
        class error:  # noqa: N801 - mirrors av.error
            HTTPNotFoundError = NotFound

        @staticmethod
        def open(url, **_):
            raise NotFound(f"Server returned 404 Not Found: '{url}'")

    monkeypatch.setattr("lineup_agent.tools.cameras._av", lambda: FakeAv)
    with pytest.raises(ToolError, match="no stream to give") as error:
        rtsp_frame(RTSP, 5)

    chain = "".join(traceback.format_exception(error.value))
    assert "s3cret" not in chain and "NotFound" not in chain


async def test_an_asleep_camera_is_woken_for_the_picture_and_put_back_to_sleep(tmp_path, ctx):
    aqara = FakeAqara(slow_frames=2)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        result = await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)

    assert list(result["created"]) == ["Lounge"] and "looks_blank" not in result
    # The stream comes back, then the lens gets its seconds before the picture.
    assert aqara.calls == ["wake", "wait 2", "wait 2", "frame", "wait 5", "frame", "sleep"]


async def test_an_awake_camera_is_left_awake(tmp_path, ctx):
    aqara = FakeAqara(awake=True)
    async with httpx.AsyncClient() as http:
        await aqara_tools(http, tmp_path, aqara)["take_camera_snapshot"].handler({}, ctx)

    assert aqara.calls == ["frame"]


async def test_the_aqara_is_the_camera_it_names_and_only_that_one(tmp_path, ctx):
    garden = RtspCamera("Garden", "rtsp://cam:s3cret@192.168.1.61/ch1")
    aqara = FakeAqara()
    async with httpx.AsyncClient() as http:
        # Two cameras and no name: which one is the Aqara is unknown, so neither is woken.
        both = camera_tools(http, tmp_path, netatmo=False, rtsp=(LOUNGE, garden), aqara=aqara)
        assert "turn_camera" not in both
        named = camera_tools(
            http,
            tmp_path,
            netatmo=False,
            rtsp=(LOUNGE, garden),
            grab=aqara.grab,
            aqara=aqara,
            aqara_camera="garden",
        )
        assert 'camera "Garden"' in named["turn_camera"].description
        await named["take_camera_snapshot"].handler({"camera": "Garden"}, ctx)
    assert aqara.calls[0] == "wake" and aqara.calls[-1] == "sleep"


async def test_a_task_never_wakes_or_turns_the_camera(tmp_path):
    task = ToolContext(conversation=Conversation(id="test", turn=1), scheduled=True)
    aqara = FakeAqara()
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        with pytest.raises(ToolError, match="never in a task"):
            await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, task)
        with pytest.raises(ToolError, match="never in a task"):
            await tools["turn_camera"].handler({"direction": "left"}, task)

    assert aqara.calls == []


@pytest.mark.parametrize("camera", ["Lounge", "all"])
async def test_waking_after_others_content_waits_for_the_users_go(tmp_path, ctx, camera):
    aqara = FakeAqara()
    ctx.tainted = True
    async with httpx.AsyncClient() as http:
        registry = ToolRegistry(list(aqara_tools(http, tmp_path, aqara).values()))
        parked = await registry.run("take_camera_snapshot", {"camera": camera}, ctx)

        assert parked["status"] == "waiting_for_the_user"
        assert aqara.calls == []

        result = await registry.run("take_camera_snapshot", {"camera": camera}, ctx, approved=True)

    assert list(result["created"]) == ["Lounge"]
    assert aqara.calls == ["wake", "frame", "wait 5", "frame", "sleep"]


async def test_a_reply_quoting_a_message_waits_too_and_an_awake_camera_does_not(tmp_path):
    quoting = ToolContext(conversation=Conversation(id="test", turn=1), quoted=True)
    asleep, awake = FakeAqara(), FakeAqara(awake=True)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, asleep)
        parked = await ToolRegistry(list(tools.values())).run(
            "take_camera_snapshot", {"camera": "Lounge"}, quoting
        )
        tools = aqara_tools(http, tmp_path, awake)
        taken = await ToolRegistry(list(tools.values())).run(
            "take_camera_snapshot", {"camera": "Lounge"}, quoting
        )

    assert parked["status"] == "waiting_for_the_user" and asleep.calls == []
    assert list(taken["created"]) == ["Lounge"] and awake.calls == ["frame"]


async def test_turning_wakes_turns_shows_the_new_view_and_sleeps_again(tmp_path, ctx):
    aqara = FakeAqara()
    async with httpx.AsyncClient() as http:
        tool = aqara_tools(http, tmp_path, aqara)["turn_camera"]
        result = await tool.handler({"direction": "left", "seconds": 3}, ctx)
        with pytest.raises(ToolError, match="between 0.2 and 8"):
            await tool.handler({"direction": "left", "seconds": 60}, ctx)

    assert aqara.calls == [
        "wake",
        "frame",
        "wait 5",
        "turn left 3",
        "wait 3",
        "frame",
        "sleep",
    ]
    assert result["turned"] == "left for 3 s" and result["created"].startswith("Lounge")
    assert tool.needs_clean_turn and tool.proposable


async def test_the_camera_sleeps_again_when_the_stream_never_comes(tmp_path, ctx):
    aqara = FakeAqara(slow_frames=1000)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        with pytest.raises(ToolError, match="did not answer"):
            await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)

    assert [c for c in aqara.calls if not c.startswith("wait")] == ["wake", "sleep"]


async def test_a_flat_gray_picture_is_taken_again_after_a_wait(tmp_path, ctx):
    aqara = FakeAqara(gray_frames=2)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        result = await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)

    assert aqara.calls == ["wake", "gray", "wait 5", "gray", "wait 3", "frame", "sleep"]
    assert ctx.conversation.files[result["created"]["Lounge"]].data == room()
    assert "looks_blank" not in result


async def test_an_awake_camera_showing_gray_is_asked_again_too(tmp_path, ctx):
    aqara = FakeAqara(awake=True, gray_frames=1)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        result = await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)

    assert aqara.calls == ["gray", "wait 3", "frame"] and "looks_blank" not in result


async def test_a_picture_still_gray_after_two_tries_is_given_with_a_warning(tmp_path, ctx):
    aqara = FakeAqara(gray_frames=100)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        shot = await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)
        turned = await tools["turn_camera"].handler({"direction": "right"}, ctx)

    assert aqara.calls[:9] == [
        "wake",
        "gray",
        "wait 5",
        "gray",
        "wait 3",
        "gray",
        "wait 3",
        "gray",
        "sleep",
    ]
    assert list(shot["created"]) == ["Lounge"] and "flat" in shot["looks_blank"]["Lounge"]
    assert "flat" in turned["looks_blank"]


async def test_a_dark_room_with_a_lamp_is_not_taken_for_gray(tmp_path, ctx):
    lounge = FakeGrab(scene(lamp=True))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=lounge)["take_camera_snapshot"]
        result = await tool.handler({"camera": "Lounge"}, ctx)

    assert len(lounge.calls) == 1 and "looks_blank" not in result


async def test_the_waits_after_waking_and_turning_are_set_by_the_settings(tmp_path, ctx):
    aqara = FakeAqara()
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara, wake_settle=8, turn_settle=-1)
        await tools["turn_camera"].handler({"direction": "up", "seconds": 1}, ctx)

    assert aqara.calls == ["wake", "frame", "wait 8", "turn up 1", "wait 0", "frame", "sleep"]


async def test_a_refused_turn_says_why_and_the_camera_sleeps_again(tmp_path, ctx):
    aqara = FakeAqara(refusals=1)
    async with httpx.AsyncClient() as http:
        tools = aqara_tools(http, tmp_path, aqara)
        with pytest.raises(ToolError, match="did not turn.*code 302.*privacy mode"):
            await tools["turn_camera"].handler({"direction": "left"}, ctx)

    assert aqara.calls[0] == "wake" and aqara.calls[-1] == "sleep"
    assert not any(c.startswith("turn") for c in aqara.calls)


def test_without_an_aqara_session_there_is_no_turn_tool():
    names = {t.name for t in build_camera_tools(TZ, None, [LOUNGE], PROXY)}
    assert names == {"take_camera_snapshot"}


@respx.mock
async def test_errors_never_quote_the_camera_address(tmp_path, ctx):
    netatmo_api()
    respx.get(f"{VPN}/live/snapshot_720.jpg").mock(side_effect=httpx.ConnectError(VPN))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, rtsp=())["take_camera_snapshot"]
        with pytest.raises(ToolError) as error:
            await tool.handler({"camera": "Entrance"}, ctx)

    assert "did not answer" in str(error.value)
    chain = "".join(traceback.format_exception(error.value))
    assert "netatmo.example.com" not in chain


async def test_a_failed_stream_never_quotes_its_login(tmp_path, ctx):
    lounge = FakeGrab(OSError(f"Connection refused: '{RTSP}'"))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=lounge)["take_camera_snapshot"]
        with pytest.raises(ToolError) as error:
            await tool.handler({"camera": "Lounge"}, ctx)

    assert 'camera "Lounge" did not answer' in str(error.value)
    chain = "".join(traceback.format_exception(error.value))
    assert "s3cret" not in chain and "OSError" not in chain


def scene(*, lamp: bool) -> bytes:
    """Near-black noise like a camera in its privacy mode (levels 6 to 26), or a dark room
    with a lamp."""
    noise = random.Random(7)  # noqa: S311 - test pixels, not security
    image = Image.new("L", (192, 108))
    image.putdata([noise.randint(6, 26) for _ in range(192 * 108)])
    if lamp:
        image.paste(220, (150, 10, 170, 30))
    out = BytesIO()
    image.convert("RGB").save(out, "JPEG")
    return out.getvalue()


async def test_an_asleep_camera_says_so_and_a_dark_room_still_comes_through(tmp_path, ctx):
    async with httpx.AsyncClient() as http:
        asleep = camera_tools(http, tmp_path, netatmo=False, grab=FakeGrab(scene(lamp=False)))
        with pytest.raises(ToolError, match="is asleep"):
            await asleep["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)
        assert ctx.conversation.files == {}
        dark = camera_tools(http, tmp_path, netatmo=False, grab=FakeGrab(scene(lamp=True)))
        result = await dark["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)
    assert list(result["created"]) == ["Lounge"]


@pytest.mark.parametrize("sent", [b"", b"<html>"])
async def test_something_other_than_an_image_is_refused(tmp_path, ctx, sent):
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=FakeGrab(sent))
        with pytest.raises(ToolError, match='camera "Lounge" sent no'):
            await tool["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)
    assert ctx.conversation.files == {}


@respx.mock
async def test_an_unknown_camera_is_refused_with_the_names(tmp_path, ctx):
    netatmo_api()
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, rtsp=())
        assert "save_camera_event_media" in tools
        with pytest.raises(ToolError, match="one of: Entrance, all"):
            await tools["take_camera_snapshot"].handler({"camera": "Lounge"}, ctx)


def test_no_camera_no_tool():
    assert build_camera_tools(TZ) == []
    assert build_camera_tools(TZ, proxy=PROXY) == []


@respx.mock
async def test_an_event_picture_is_kept(tmp_path, ctx):
    netatmo_api()
    respx.get(PICTURE_URL).mock(return_value=image_response(jpeg()))
    legacy = api("getcamerapicture").mock(return_value=image_response(jpeg("green")))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, language="fr")["save_camera_event_media"]
        first = await tool.handler({"event_id": "e2"}, ctx)
        second = await tool.handler({"event_id": "e1", "send": False}, ctx)

    assert first["created"].startswith("Entrance événement ")
    assert ctx.conversation.files[first["created"]].data == jpeg()
    assert ctx.conversation.files[second["created"]].data == jpeg("green")
    assert legacy.calls[0].request.url.params["image_id"] == "img1"
    assert legacy.calls[0].request.url.params["key"] == "k1"
    assert [a["name"] for a in ctx.actions] == [first["created"]]


@respx.mock
async def test_an_event_video_is_copied_from_the_camera(tmp_path, ctx):
    netatmo_api()
    asked = []

    def remux(url, max_seconds):
        asked.append((url, max_seconds))
        return b"mp4 bytes"

    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, remux=remux)["save_camera_event_media"]
        result = await tool.handler({"event_id": "e2", "video": True}, ctx)

    assert asked == [(f"{VPN}/vod/v1/files/high/index.m3u8", MAX_VIDEO_SECONDS)]
    kept = ctx.conversation.files[result["created"]]
    assert kept.mimetype == "video/mp4" and kept.data == b"mp4 bytes"
    assert result["created"].startswith("Entrance video ") and result["created"].endswith(".mp4")
    assert "netatmo.example.com" not in json.dumps(result)


@respx.mock
async def test_a_failed_video_hides_the_address_and_events_without_media_say_so(tmp_path, ctx):
    netatmo_api()

    def remux(url, max_seconds):
        raise OSError(f"HTTP error 404 on {url}")

    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, remux=remux)["save_camera_event_media"]
        with pytest.raises(ToolError) as error:
            await tool.handler({"event_id": "e2", "video": True}, ctx)
        assert "netatmo.example.com" not in "".join(traceback.format_exception(error.value))
        with pytest.raises(ToolError, match="no video"):
            await tool.handler({"event_id": "e1", "video": True}, ctx)
        with pytest.raises(ToolError, match="no picture"):
            await tool.handler({"event_id": "e0"}, ctx)
        with pytest.raises(ToolError, match="No such event"):
            await tool.handler({"event_id": "nope"}, ctx)


def test_a_stream_gives_its_first_key_frame_as_a_jpeg(tmp_path):
    av = pytest.importorskip("av")
    video = tmp_path / "stream.mp4"
    with av.open(str(video), "w") as recording:
        stream = recording.add_stream("libx264", rate=10)
        stream.width, stream.height, stream.pix_fmt = 32, 32, "yuv420p"
        for i in range(10):
            frame = av.VideoFrame.from_image(Image.new("RGB", (32, 32), (0, 200, 0)))
            frame.pts = i
            recording.mux(stream.encode(frame))
        recording.mux(stream.encode())

    data = rtsp_frame(str(video), 5)

    with Image.open(BytesIO(data)) as picture:
        assert picture.format == "JPEG" and picture.size == (32, 32)
        red, green, _ = picture.getpixel((16, 16))
        assert green > 150 and red < 60


def test_an_hls_recording_becomes_one_mp4_cut_at_the_limit(tmp_path):
    av = pytest.importorskip("av")
    playlist = tmp_path / "index.m3u8"
    options = {"hls_time": "1", "hls_list_size": "0", "hls_playlist_type": "vod"}
    with av.open(str(playlist), "w", format="hls", options=options) as recording:
        stream = recording.add_stream("libx264", rate=10)
        stream.width, stream.height, stream.pix_fmt = 32, 32, "yuv420p"
        for i in range(40):
            frame = av.VideoFrame.from_image(Image.new("RGB", (32, 32), (i * 6, 0, 0)))
            frame.pts = i
            recording.mux(stream.encode(frame))
        recording.mux(stream.encode())

    whole = av.open(BytesIO(hls_to_mp4(str(playlist), 60)))
    cut = av.open(BytesIO(hls_to_mp4(str(playlist), 2)))

    assert [s.type for s in whole.streams] == ["video"]
    assert 3.5 < whole.duration / 1e6 <= 4.1
    assert cut.duration / 1e6 <= 2.2


async def test_turning_after_others_content_waits_for_the_users_go_shown_in_words(tmp_path):
    aqara = FakeAqara()
    tainted = ToolContext(conversation=Conversation(id="test", turn=1), quoted="own")
    tainted.tainted = True
    async with httpx.AsyncClient() as http:
        registry = ToolRegistry(list(aqara_tools(http, tmp_path, aqara).values()))
        parked = await registry.run("turn_camera", {"direction": "left", "seconds": 3}, tainted)
        with pytest.raises(ToolError, match="direction is one of"):
            await registry.run("turn_camera", {"direction": "around"}, tainted)

    assert parked["status"] == "waiting_for_the_user" and aqara.calls == []
    assert tainted.actions[0]["summary"] == 'Turn the camera "Lounge" left for 3 s'
    french = aqara_tools(None, tmp_path, FakeAqara(), language="fr")["turn_camera"]
    assert await french.describe({"direction": "up"}) == (
        "Tourner la caméra « Lounge » vers le haut pendant 2 s"
    )
