"""The home's cameras seen now (docs/home-devices.md#cameras): the Netatmo ones through
their live snapshot, and any camera with an RTSP stream on the home network (RTSP_CAMERAS),
whose first key frame is kept. Each picture is kept as a file, to look at
(read_saved_file) and to send in the chat; so are the pictures and videos a Netatmo camera
recorded of an event.

An RTSP address carries the camera's login, and a Netatmo live address opens its camera
without one: neither is ever returned, quoted in an error or logged. Reading a stream and
copying a video need PyAV (the ``video`` extra); without it the RTSP cameras are off and
an event's video can't be kept, the rest works.

What the cameras show is the user's own data: after it, the request opens no new site of
its own choosing (ToolContext.account_read).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from datetime import datetime
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from PIL import Image, ImageStat, UnidentifiedImageError

from intelligent_home_agent.conversations import Attachment
from intelligent_home_agent.i18n import strings
from intelligent_home_agent.tools.base import Tool, ToolContext, ToolError
from intelligent_home_agent.tools.netatmo import CAMERA_TYPES, Netatmo, has_picture, has_video
from intelligent_home_agent.tools.tunnel import Tunnel

ORIGIN = "camera"
ALL = "all"
MAX_VIDEO_SECONDS = 120
RTSP_TIMEOUT = 15.0
RTSP_PORT = 554
IMAGE_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif"}
# A camera asleep (a privacy mode) keeps streaming flat near-black frames: brightest pixel
# under this, and little variation. A dark room keeps lights and edges above that.
ASLEEP_MAX_LEVEL = 40
ASLEEP_MAX_SPREAD = 6.0

Remux = Callable[[str, int], bytes]
Grab = Callable[[str, float], bytes]


def parse_rtsp_cameras(raw: str) -> dict[str, str]:
    """RTSP_CAMERAS: ``Name=rtsp://user:password@192.168.1.60:554/stream``, several separated
    by ``;`` (a ``;`` or ``=`` in a password is written %3B or %3D). Errors never quote an
    address: it holds the login."""
    cameras: dict[str, str] = {}
    for item in raw.replace("\n", ";").split(";"):
        if not item.strip():
            continue
        name, sep, url = item.partition("=")
        name, url = name.strip(), url.strip()
        if not sep or not name:
            raise ValueError("RTSP_CAMERAS: each camera is Name=rtsp://..., separated by ;")
        parts = urlsplit(url)
        if parts.scheme not in ("rtsp", "rtsps") or not parts.hostname:
            raise ValueError(f"RTSP_CAMERAS: the address of {name!r} is not an rtsp:// one")
        cameras[name] = url
    return cameras


def _av() -> Any:
    try:
        import av  # the video extra
    except ImportError as exc:
        raise ToolError(
            'Videos and camera streams can\'t be read on this server: it needs the "video" extra.'
        ) from exc
    return av


def rtsp_frame(url: str, timeout: float) -> bytes:
    """The stream's first key frame, as a JPEG (frames before it would come out smeared)."""
    av = _av()
    with av.open(url, options={"rtsp_transport": "tcp"}, timeout=timeout) as source:
        stream = source.streams.video[0]
        stream.codec_context.skip_frame = "NONKEY"
        for frame in source.decode(stream):
            out = BytesIO()
            frame.to_image().save(out, "JPEG", quality=85)
            return out.getvalue()
    return b""


def hls_to_mp4(url: str, max_seconds: int) -> bytes:
    """An HLS recording copied into one MP4, without re-encoding, cut after max_seconds."""
    av = _av()
    out = BytesIO()
    with (
        av.open(url, timeout=30) as source,
        av.open(out, "w", format="mp4") as target,
    ):
        streams = [s for s in source.streams if s.type in ("video", "audio")]
        copies = {s.index: target.add_stream_from_template(s) for s in streams}
        for packet in source.demux(streams):
            if packet.dts is None:
                continue
            if packet.pts is not None and packet.pts * packet.time_base > max_seconds:
                break
            packet.stream = copies[packet.stream.index]
            target.mux(packet)
    return out.getvalue()


def _through(url: str, port: int) -> str:
    """The same RTSP address, login included, pointed at a local tunnel's port."""
    parts = urlsplit(url)
    login = parts.netloc.rpartition("@")[0]
    return urlunsplit(
        parts._replace(netloc=f"{login}@127.0.0.1:{port}" if login else f"127.0.0.1:{port}")
    )


def _asleep(data: bytes) -> bool:
    """Whether a frame is the flat near-black one a camera asleep streams."""
    try:
        with Image.open(BytesIO(data)) as image:
            gray = image.convert("L").resize((384, 216))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return False
    flat = ImageStat.Stat(gray).stddev[0] < ASLEEP_MAX_SPREAD
    return flat and gray.getextrema()[1] < ASLEEP_MAX_LEVEL


def _checked_image(data: bytes, source: str) -> str:
    """The image's type, or an error when the camera sent something else."""
    try:
        with Image.open(BytesIO(data)) as image:
            kind = Image.MIME.get(image.format or "", "")
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ToolError(f"{source} sent no readable image.") from exc
    if kind not in IMAGE_EXTENSIONS:
        raise ToolError(f"{source} sent no readable image.")
    return kind


def build_camera_tools(
    timezone: str,
    netatmo: Netatmo | None = None,
    rtsp: dict[str, str] | None = None,
    proxy: str | None = None,
    *,
    language: str = "en",
    remux: Remux = hls_to_mp4,
    grab: Grab = rtsp_frame,
) -> list[Tool]:
    """rtsp: camera name -> its RTSP address with its login (parse_rtsp_cameras); proxy:
    the HTTP CONNECT proxy into the home network (a VPN sidecar's), none when the agent
    runs at home."""
    rtsp = rtsp or {}
    if netatmo is None and not rtsp:
        return []
    tz = ZoneInfo(timezone)
    s = strings(language)

    async def stream(name: str) -> bytes:
        url = rtsp[name]
        address = urlsplit(url)
        async with AsyncExitStack() as stack:
            if proxy:
                tunnel = Tunnel(
                    proxy, address.hostname or "", address.port or RTSP_PORT, RTSP_TIMEOUT
                )
                url = _through(url, await stack.enter_async_context(tunnel))
            try:
                data = await asyncio.to_thread(grab, url, RTSP_TIMEOUT)
            except ToolError:
                raise
            except Exception:
                # PyAV's errors quote the address, login included: none of it is kept.
                raise ToolError(
                    f"The camera {name} did not answer: it may be unplugged, or the home "
                    "network out of reach."
                ) from None
        if not data:
            raise ToolError(f"The camera {name} sent no picture.")
        if _asleep(data):
            raise ToolError(
                f"The camera {name} is asleep (a privacy mode, often on while someone is "
                "home) or covered: it only sends a black picture until it is woken in its "
                "own app."
            )
        return data

    async def sources() -> tuple[dict[str, Callable[[], Awaitable[bytes]]], dict[str, str]]:
        """What can take a picture now, by the name the user knows (a Netatmo camera's
        room, else its name), with what failed to list."""
        found: dict[str, Callable[[], Awaitable[bytes]]] = {}
        failed: dict[str, str] = {}
        if netatmo is not None:
            try:
                cameras = await netatmo.cameras()
            except ToolError as exc:
                cameras, failed["Netatmo"] = [], str(exc)
            for camera in cameras:
                label = camera.room or camera.name
                if label in found:
                    label = f"{label} ({camera.name})"
                found[label] = lambda camera=camera: netatmo.live_snapshot(camera)
        for name in rtsp:
            found[name if name not in found else f"{name} (RTSP)"] = lambda name=name: stream(name)
        return found, failed

    def keep(ctx: ToolContext, label: str, data: bytes, kind: str, send: bool) -> str:
        stamp = datetime.now(tz).strftime("%H-%M")
        name = f"{label} {stamp}.{IMAGE_EXTENSIONS.get(kind) or 'mp4'}"
        kept = ctx.conversation.keep_file(Attachment(name, kind, data, ORIGIN))
        if send:
            ctx.actions.append({"type": "share_file", "name": kept.filename})
        return kept.filename

    async def take_camera_snapshot(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        asked = str(args.get("camera") or ALL).strip()
        send = args.get("send", True) is not False
        ctx.account_read = True
        found, failed = await sources()
        if asked.casefold() == ALL:
            names = list(found)
        else:
            names = [n for n in found if n.casefold() == asked.casefold()]
            if not names:
                known = ", ".join(found) or "none"
                raise ToolError(f"No camera named {asked!r}. Cameras: {known}, or {ALL}.")
        if not names:
            raise ToolError(" ".join(failed.values()) or "No camera answers.")
        taken = await asyncio.gather(*(found[n]() for n in names), return_exceptions=True)
        created: dict[str, str] = {}
        for name, result in zip(names, taken, strict=True):
            try:
                if isinstance(result, BaseException):
                    raise result
                kind = _checked_image(result, f"The camera {name}")
            except ToolError as exc:
                failed[name] = str(exc)
                continue
            created[name] = keep(ctx, name, result, kind, send)
        if not created:
            raise ToolError(" ".join(failed.values()))
        answer: dict[str, Any] = {
            "created": created,
            "sent_in_chat": send,
            "check": "read_saved_file shows each image: look at it before describing it.",
        }
        if failed:
            answer["failed"] = failed
        return answer

    async def save_camera_event_media(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        assert netatmo is not None
        event_id = str(args.get("event_id") or "")
        video = args.get("video") is True
        send = args.get("send", True) is not False
        ctx.account_read = True
        event = None
        for home in await netatmo.homes():
            if not any(m.get("type") in CAMERA_TYPES for m in home.get("modules") or []):
                continue
            found = [e for e in await netatmo.events(str(home["id"])) if e.get("id") == event_id]
            if found:
                event = found[0]
                break
        if event is None:
            raise ToolError("No such event: take its id from get_camera_events.")
        camera = await netatmo.camera(str(event.get("camera_id") or event.get("module_id") or ""))
        label = camera.room or camera.name
        if not video:
            data = await netatmo.event_picture(event) if has_picture(event) else None
            if data is None:
                raise ToolError("Netatmo kept no picture of this event.")
            kind = _checked_image(data, "Netatmo")
            return {
                "created": keep(ctx, f"{label} {s.camera_event_file}", data, kind, send),
                "sent_in_chat": send,
                "check": "read_saved_file shows it: look at it before describing it.",
            }
        if not has_video(event):
            raise ToolError("This event has no video (yet): ask for its picture.")
        url = f"{await netatmo.vpn_url(camera)}/vod/{event['video_id']}/files/high/index.m3u8"
        try:
            data = await asyncio.to_thread(remux, url, MAX_VIDEO_SECONDS)
        except ToolError:
            raise
        except Exception:  # the camera's address never shows in the error
            raise ToolError(
                "The video could not be read from the camera: it may be off or its SD card "
                "may have dropped it."
            ) from None
        if not data:
            raise ToolError("The camera sent an empty video.")
        return {
            "created": keep(ctx, f"{label} {s.camera_video_file}", data, "video/mp4", send),
            "size_kb": round(len(data) / 1024),
            "sent_in_chat": send,
            "longest_seconds": MAX_VIDEO_SECONDS,
        }

    which = []
    if netatmo is not None:
        which.append("the Netatmo cameras (by their room, else their name)")
    if rtsp:
        which.append(", ".join(rtsp))
    tools = [
        Tool(
            name="take_camera_snapshot",
            description=(
                f"Take a picture now from the home's cameras: {' and '.join(which)}; to see "
                "who or what is there (the pet, someone, a light left on). camera: one of "
                f"them by name, or {ALL} (default). Each picture is kept as a file: look at it "
                "with read_saved_file before saying what it shows. send: false to keep it "
                "without sending it in the chat (sent by default). After it, no new site "
                "opens in this request."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "camera": {"type": "string"},
                    "send": {"type": "boolean"},
                },
            },
            handler=take_camera_snapshot,
        )
    ]
    if netatmo is not None:
        tools.append(
            Tool(
                name="save_camera_event_media",
                description=(
                    "Keep the picture (default) or the video (video: true, at most "
                    f"{MAX_VIDEO_SECONDS} s) a Netatmo camera recorded of an event, by its id "
                    "from get_camera_events. Kept as a file, sent in the chat unless send is "
                    "false; read_saved_file shows a picture. After it, no new site opens in "
                    "this request."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "event_id": {"type": "string"},
                        "video": {"type": "boolean"},
                        "send": {"type": "boolean"},
                    },
                    "required": ["event_id"],
                },
                handler=save_camera_event_media,
            )
        )
    return tools
