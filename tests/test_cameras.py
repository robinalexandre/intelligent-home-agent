"""A picture now from the home's cameras (tools/cameras.py): Netatmo's live snapshot and an
RTSP stream's first key frame, an event's picture or video, and the addresses (which open
the cameras) kept out of every result, error and log line."""

import json
import logging
import random
import traceback
from io import BytesIO

import httpx
import pytest
import respx
from PIL import Image

from intelligent_home_agent.tools import ToolError
from intelligent_home_agent.tools.cameras import (
    MAX_VIDEO_SECONDS,
    RTSP_TIMEOUT,
    build_camera_tools,
    hls_to_mp4,
    parse_rtsp_cameras,
    rtsp_frame,
)
from intelligent_home_agent.tools.netatmo import TOKEN_URL, Netatmo, NetatmoAuth, parse_rooms

TZ = "Europe/Paris"
RTSP = "rtsp://sam:s3cret@192.168.1.60:8554/ch1"
PROXY = "http://vpn:1055"
VPN = "https://vpn.netatmo.example.com/restricted/192.0.2.10/0123456789abcdef"
CAMERA = "70:ee:50:00:00:01"
HOMES = {
    "status": "ok",
    "body": {
        "homes": [
            {
                "id": "h1",
                "name": "Home",
                "rooms": [{"id": "r1", "name": "Entrance"}],
                "modules": [{"id": CAMERA, "type": "NACamera", "name": "Camera", "room_id": "r1"}],
            }
        ]
    },
}
STATUS = {
    "status": "ok",
    "body": {"home": {"id": "h1", "modules": [{"id": CAMERA, "monitoring": "on", "vpn_url": VPN}]}},
}
OFF = {"status": "ok", "body": {"home": {"id": "h1", "modules": [{"id": CAMERA}]}}}
PICTURE_URL = "https://netatmocameraimage.example.com/production/abc"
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
        self.result = jpeg("white") if result is None else result
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append((url, timeout))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def camera_tools(
    http, tmp_path, *, netatmo=True, url=RTSP, proxy=PROXY, grab=None, remux=None, rooms=()
):
    auth = NetatmoAuth(http, "c1", "s1", "r1", tmp_path / "netatmo.json")
    tools = build_camera_tools(
        TZ,
        Netatmo(http, auth, parse_rooms(list(rooms))) if netatmo else None,
        {"Living room": url} if url else None,
        proxy,
        **({"remux": remux} if remux else {}),
        **({"grab": grab} if grab else {}),
    )
    return {t.name: t for t in tools}


@respx.mock
async def test_every_camera_is_kept_and_sent(tmp_path, ctx, caplog):
    netatmo_api()
    entrance = respx.get(f"{VPN}/live/snapshot_720.jpg").mock(return_value=image_response(jpeg()))
    living_room = FakeGrab()
    caplog.set_level(logging.DEBUG, logger="intelligent_home_agent")
    caplog.set_level(logging.WARNING, logger="httpx")  # as main.py sets it
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, grab=living_room)
        result = await tools["take_camera_snapshot"].handler({}, ctx)

    names = result["created"]
    # A Netatmo camera goes by its room in the Netatmo app.
    assert set(names) == {"Entrance", "Living room"}
    assert names["Entrance"].startswith("Entrance ") and names["Entrance"].endswith(".jpg")
    kept = ctx.conversation.files[names["Entrance"]]
    assert kept.data == entrance.calls[0].response.content
    assert kept.mimetype == "image/jpeg" and kept.origin == "camera"
    assert ctx.conversation.files[names["Living room"]].data == jpeg("white")
    assert [a["name"] for a in ctx.actions] == [names["Entrance"], names["Living room"]]
    assert result["sent_in_chat"] is True
    assert ctx.account_read
    for secret in ("netatmo.example.com", "s3cret", "192.168.1.60"):
        assert secret not in json.dumps(result)
        assert secret not in caplog.text


@respx.mock
async def test_one_camera_alone_by_its_name_and_kept_without_sending(tmp_path, ctx):
    netatmo_api()
    entrance = respx.get(f"{VPN}/live/snapshot_720.jpg").mock(return_value=image_response(jpeg()))
    living_room = FakeGrab()
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, grab=living_room)["take_camera_snapshot"]
        result = await tool.handler({"camera": "living ROOM", "send": False}, ctx)

    assert list(result["created"]) == ["Living room"]
    assert entrance.call_count == 0 and len(living_room.calls) == 1
    assert ctx.actions == []


@respx.mock
async def test_the_rooms_setting_names_a_netatmo_camera(tmp_path, ctx):
    netatmo_api()
    respx.get(f"{VPN}/live/snapshot_720.jpg").mock(return_value=image_response(jpeg()))
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, url=None, rooms=["camera=Hall"])
        result = await tools["take_camera_snapshot"].handler({"camera": "hall"}, ctx)
    assert list(result["created"]) == ["Hall"]


async def test_the_stream_goes_through_a_local_tunnel_with_its_login(tmp_path, ctx):
    tunnelled = FakeGrab()
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=tunnelled)["take_camera_snapshot"]
        await tool.handler({}, ctx)
        direct = FakeGrab()
        tools = camera_tools(http, tmp_path, netatmo=False, proxy=None, grab=direct)
        await tools["take_camera_snapshot"].handler({}, ctx)

    url, timeout = tunnelled.calls[0]
    assert url.startswith("rtsp://sam:s3cret@127.0.0.1:") and url.endswith("/ch1")
    assert url != RTSP and timeout == RTSP_TIMEOUT
    assert direct.calls == [(RTSP, RTSP_TIMEOUT)]


@respx.mock
async def test_a_camera_off_still_gives_the_other(tmp_path, ctx):
    netatmo_api(status=OFF)
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, grab=FakeGrab())
        result = await tools["take_camera_snapshot"].handler({}, ctx)

    assert list(result["created"]) == ["Living room"]
    assert "off or disconnected" in result["failed"]["Entrance"]


@respx.mock
async def test_errors_never_quote_the_camera_address(tmp_path, ctx):
    netatmo_api()
    respx.get(f"{VPN}/live/snapshot_720.jpg").mock(side_effect=httpx.ConnectError(VPN))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, url=None)["take_camera_snapshot"]
        with pytest.raises(ToolError) as error:
            await tool.handler({"camera": "Entrance"}, ctx)

    assert "did not answer" in str(error.value)
    assert "netatmo.example.com" not in str(error.value)


async def test_a_failed_stream_never_quotes_its_login(tmp_path, ctx):
    failing = FakeGrab(OSError(f"Connection refused: '{RTSP}'"))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=failing)["take_camera_snapshot"]
        with pytest.raises(ToolError) as error:
            await tool.handler({"camera": "Living room"}, ctx)

    assert "camera Living room did not answer" in str(error.value)
    chain = "".join(traceback.format_exception(error.value))
    assert "s3cret" not in chain and "OSError" not in chain


def scene(*, lamp: bool) -> bytes:
    """Near-black noise like a camera asleep (levels 6 to 26), or a dark room with a lamp."""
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
        with pytest.raises(ToolError, match="Living room is asleep"):
            await asleep["take_camera_snapshot"].handler({"camera": "Living room"}, ctx)
        assert ctx.conversation.files == {}
        dark = camera_tools(http, tmp_path, netatmo=False, grab=FakeGrab(scene(lamp=True)))
        result = await dark["take_camera_snapshot"].handler({"camera": "Living room"}, ctx)
    assert list(result["created"]) == ["Living room"]


@pytest.mark.parametrize("sent", [b"", b"<html>"])
async def test_something_other_than_an_image_is_refused(tmp_path, ctx, sent):
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path, netatmo=False, grab=FakeGrab(sent))
        with pytest.raises(ToolError, match="camera Living room sent no"):
            await tool["take_camera_snapshot"].handler({"camera": "Living room"}, ctx)
    assert ctx.conversation.files == {}


@respx.mock
async def test_an_unknown_camera_is_refused_with_the_known_ones(tmp_path, ctx):
    netatmo_api()
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, url=None)
        assert "save_camera_event_media" in tools
        with pytest.raises(ToolError, match="Cameras: Entrance, or all"):
            await tools["take_camera_snapshot"].handler({"camera": "Garage"}, ctx)


async def test_without_netatmo_only_the_snapshot_tool(tmp_path):
    async with httpx.AsyncClient() as http:
        tools = camera_tools(http, tmp_path, netatmo=False)
    assert set(tools) == {"take_camera_snapshot"}
    assert "Living room" in tools["take_camera_snapshot"].description
    assert "rtsp" not in tools["take_camera_snapshot"].description


def test_no_camera_no_tool():
    assert build_camera_tools(TZ) == []
    assert build_camera_tools(TZ, proxy=PROXY) == []


def test_the_rtsp_setting_is_read_and_its_errors_hide_the_login():
    assert parse_rtsp_cameras(f"Living room={RTSP}; Garage=rtsp://192.168.1.61/s\n") == {
        "Living room": RTSP,
        "Garage": "rtsp://192.168.1.61/s",
    }
    assert parse_rtsp_cameras("") == {}
    with pytest.raises(ValueError, match="not an rtsp") as error:
        parse_rtsp_cameras("Garage=http://sam:s3cret@192.168.1.61/")
    assert "s3cret" not in str(error.value)
    with pytest.raises(ValueError, match="Name=rtsp"):
        parse_rtsp_cameras(RTSP.replace("rtsp:", "rtsp%3A"))


@respx.mock
async def test_an_event_picture_is_kept(tmp_path, ctx):
    netatmo_api()
    respx.get(PICTURE_URL).mock(return_value=image_response(jpeg()))
    legacy = api("getcamerapicture").mock(return_value=image_response(jpeg("green")))
    async with httpx.AsyncClient() as http:
        tool = camera_tools(http, tmp_path)["save_camera_event_media"]
        first = await tool.handler({"event_id": "e2"}, ctx)
        second = await tool.handler({"event_id": "e1", "send": False}, ctx)

    assert first["created"].startswith("Entrance event ")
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
    assert result["created"].endswith(".mp4")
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
        chain = "".join(traceback.format_exception(error.value))
        assert "netatmo.example.com" not in chain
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


def test_without_pyav_a_stream_says_which_extra(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_av(name, *args, **kwargs):
        if name == "av":
            raise ImportError(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_av)
    with pytest.raises(ToolError, match='"video" extra'):
        rtsp_frame(RTSP, 1)
