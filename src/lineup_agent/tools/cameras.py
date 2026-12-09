"""The home's cameras seen now (docs/home-devices.md#cameras): the Netatmo ones (their live
snapshot) and any camera that gives an RTSP stream on the home network (CAMERAS_RTSP). Each
capture is kept as a file, to look at (read_saved_file) and to send in the chat; so are the
pictures and videos Netatmo recorded of an event.

An Aqara camera with a privacy mode (it sleeps, lens closed, while someone is home) can also
be reached through Aqara's cloud (tools/aqara.py, unofficial): it is then woken for a picture
and put back to sleep after, and can be turned. Waking or turning it acts on the home: never
in a task, and after reading others' content only on the user's go.

An RTSP address carries the camera's login, and the Netatmo live address opens its camera
without one: neither is ever returned, quoted in an error or logged.

What the cameras show is the user's own data: after it, the request opens no new site of
its own choosing (ToolContext.account_read).
"""

from __future__ import annotations

import asyncio
import unicodedata
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from PIL import Image, ImageStat, UnidentifiedImageError

from lineup_agent.conversations import Attachment
from lineup_agent.i18n import strings
from lineup_agent.tools.aqara import DIRECTIONS, AqaraCamera, LoggedOut
from lineup_agent.tools.base import ParkInstead, Tool, ToolContext, ToolError
from lineup_agent.tools.netatmo import (
    CAMERA_TYPES,
    Camera,
    Netatmo,
    has_picture,
    has_video,
)
from lineup_agent.tools.tunnel import Tunnel

ORIGIN = "camera"
ALL = "all"
MAX_VIDEO_SECONDS = 120
RTSP_TIMEOUT = 15.0
RTSP_PORT = 554
# A camera's stream is RTSP only; FFmpeg opens it and only that: no file, no web page, no
# playlist of other sources.
STREAM_SCHEMES = ("rtsp", "rtsps")
RTSP_OPTIONS = {"rtsp_transport": "tcp", "protocol_whitelist": "rtsp,rtp,tcp,udp,tls"}
ASLEEP_MAX_LEVEL = 40
ASLEEP_MAX_SPREAD = 6.0
BLANK_MAX_SPREAD = 10.0
BLANK_RETRIES = 2
BLANK_RETRY = 3.0
LOOKS_BLANK = (
    "The camera still gave a flat, featureless picture after waiting: its lens or exposure "
    "may not be ready. Say so rather than describe the room; try again shortly."
)
NO_STREAM = (
    "The camera took the login but has no stream to give: it is asleep (a privacy mode, lens "
    "closed) or its RTSP stream is off in its app."
)
IMAGE_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif"}

WAKE_TIMEOUT = 40.0
WAKE_RETRY = 2.0
# Out of its privacy mode the lens opens, then exposure and focus settle: the stream comes
# back before that, with flat gray frames. A turn needs a moment to settle too.
WAKE_SETTLE = 5.0
TURN_SETTLE = 3.0
MAX_TURN_SECONDS = 8.0
ON_REQUEST_ONLY = (
    "The camera is asleep, and it is only woken when the user asks in a conversation, never "
    "in a task."
)
WAKE_WAITS = (
    "The camera is asleep: waking it after reading others' content waits for the user's go."
)

Remux = Callable[[str, int], bytes]
Grab = Callable[[str, float], bytes]
Pause = Callable[[float], Awaitable[None]]
Source = Callable[[ToolContext], Awaitable[bytes]]


class Asleep(ToolError):
    """The camera gives no picture because its lens is closed."""


@dataclass(frozen=True)
class RtspCamera:
    """A camera on the home network with an RTSP stream; ``url`` carries its login."""

    name: str
    url: str


def parse_rtsp_cameras(value: str) -> list[RtspCamera]:
    """CAMERAS_RTSP: ``Name=rtsp://user:password@host:554/path``, several separated by ";"."""
    cameras = []
    for entry in value.split(";"):
        name, sep, url = entry.strip().partition("=")
        if not sep or not name.strip() or not url.strip().startswith(("rtsp://", "rtsps://")):
            if entry.strip():
                # The entry may hold a login: only its position is said.
                raise ValueError(
                    f"CAMERAS_RTSP entry {len(cameras) + 1} is not Name=rtsp://...: check it."
                )
            continue
        cameras.append(RtspCamera(" ".join(name.split()), url.strip()))
    return cameras


def _key(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in decomposed if c.isalnum())


def _av() -> Any:
    try:
        import av  # the "video" extra
    except ImportError as exc:
        raise ToolError("Videos and camera streams can't be read on this server.") from exc
    return av


def rtsp_frame(url: str, timeout: float) -> bytes:
    """The stream's first key frame, as a JPEG (frames before it would come out smeared)."""
    av = _av()
    try:
        source = av.open(url, options=RTSP_OPTIONS, timeout=timeout)
    except av.error.HTTPNotFoundError:
        # The camera took the login and has no stream to give; the error quotes the address.
        raise Asleep(NO_STREAM) from None
    with source:
        stream = source.streams.video[0]
        stream.codec_context.skip_frame = "NONKEY"
        for frame in source.decode(stream):
            out = BytesIO()
            frame.to_image().save(out, "JPEG", quality=85)
            return out.getvalue()
    return b""


async def checked_stream(url: str, proxy: str | None) -> str | None:
    """The camera's address to open, or ``None`` when it is not an RTSP stream whose host
    the server may call on the home network (never itself or the cloud's metadata). Without
    a proxy, the address checked is the one connected to, so a name rebound in between
    reaches nothing else; through the proxy, the proxy resolves a name."""
    import ipaddress

    from lineup_agent.feature_settings import SettingError, allowed_addresses

    parts = urlsplit(url)
    try:
        port = parts.port or RTSP_PORT
    except ValueError:
        return None
    if parts.scheme.lower() not in STREAM_SCHEMES or not parts.hostname:
        return None
    host = parts.hostname
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    if proxy and not literal:
        return url
    try:
        addresses = await allowed_addresses(host, port, lan=True)
    except SettingError:
        return None
    if proxy or parts.scheme.lower() == "rtsps":
        # A TLS stream keeps its name for the certificate.
        return url
    login = parts.netloc.rpartition("@")[0]
    ip = addresses[0]
    where = f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"
    return urlunsplit(parts._replace(netloc=f"{login}@{where}" if login else where))


def _through(url: str, port: int) -> str:
    """The same RTSP address, login included, pointed at a local tunnel's port."""
    parts = urlsplit(url)
    login = parts.netloc.rpartition("@")[0]
    return urlunsplit(
        parts._replace(netloc=f"{login}@127.0.0.1:{port}" if login else f"127.0.0.1:{port}")
    )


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


def _gray(data: bytes) -> Image.Image | None:
    try:
        with Image.open(BytesIO(data)) as image:
            return image.convert("L").resize((384, 216))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return None


def _asleep(data: bytes) -> bool:
    """A camera in a privacy mode may still stream, but flat near-black frames (brightest
    pixel about 26/255, little variation). A dark room keeps lights and edges above that."""
    gray = _gray(data)
    if gray is None:
        return False
    flat = ImageStat.Stat(gray).stddev[0] < ASLEEP_MAX_SPREAD
    return flat and gray.getextrema()[1] < ASLEEP_MAX_LEVEL


def _blank(data: bytes) -> bool:
    """Flat all over, whatever its level: the uniform gray of a lens still opening or an
    exposure not set yet. A real room, even dark or blurred, varies more than that."""
    gray = _gray(data)
    return gray is not None and ImageStat.Stat(gray).stddev[0] < BLANK_MAX_SPREAD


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
    rtsp: list[RtspCamera] | None = None,
    proxy: str | None = None,
    *,
    remux: Remux = hls_to_mp4,
    grab: Grab = rtsp_frame,
    aqara: AqaraCamera | None = None,
    aqara_camera: str = "",
    pause: Pause = asyncio.sleep,
    wake_settle: float = WAKE_SETTLE,
    turn_settle: float = TURN_SETTLE,
    language: str = "en",
) -> list[Tool]:
    """rtsp: the cameras reached by their stream; proxy: the HTTP CONNECT proxy into the home
    network, none when on the same network; aqara: one of the RTSP cameras through Aqara's
    cloud, named by aqara_camera (the only RTSP camera when empty), to wake it for a picture
    and to turn it; wake_settle and turn_settle: the seconds it is left to get ready after
    waking and after a turn, before its picture."""
    streams = {_key(c.name): c for c in rtsp or []}
    if not netatmo and not streams:
        return []
    s = strings(language)
    wake_settle = max(0.0, wake_settle)
    turn_settle = max(0.0, turn_settle)
    tz = ZoneInfo(timezone)
    woken_camera: RtspCamera | None = None
    if aqara is not None:
        wanted = _key(aqara_camera) if aqara_camera else ""
        if wanted in streams:
            woken_camera = streams[wanted]
        elif not wanted and len(streams) == 1:
            woken_camera = next(iter(streams.values()))

    @asynccontextmanager
    async def woken(camera: RtspCamera) -> AsyncIterator[bool]:
        """The camera awake for the block, and asleep again after it when it was. Once woken,
        the block starts when its stream is back and its lens had wake_settle to get ready."""
        assert aqara is not None
        was_awake = await aqara.awake()
        if not was_awake:
            await aqara.set_awake(True)
        try:
            if not was_awake:
                await first_frame(camera)
                await pause(wake_settle)
            yield not was_awake
        finally:
            if not was_awake:
                await asyncio.shield(aqara.set_awake(False))

    async def first_frame(camera: RtspCamera) -> bytes:
        """The stream takes a while to come back after waking."""
        waited = 0.0
        while True:
            try:
                return await frame(camera)
            except ToolError:
                if waited >= WAKE_TIMEOUT:
                    raise
            await pause(WAKE_RETRY)
            waited += WAKE_RETRY

    async def clear_frame(camera: RtspCamera, data: bytes | None = None) -> bytes:
        """A frame that shows something: a flat gray one is taken again, BLANK_RETRIES times
        at most; the last one is given even when still flat."""
        if data is None:
            data = await first_frame(camera)
        for _ in range(BLANK_RETRIES):
            if not _blank(data):
                break
            await pause(BLANK_RETRY)
            data = await first_frame(camera)
        return data

    async def frame(camera: RtspCamera) -> bytes:
        address = urlsplit(camera.url)
        async with AsyncExitStack() as stack:
            url = await checked_stream(camera.url, proxy)
            if url is None:
                raise ToolError(
                    f'The camera "{camera.name}" is not an RTSP stream on the home network.'
                )
            if proxy:
                tunnel = Tunnel(
                    proxy, address.hostname or "", address.port or RTSP_PORT, RTSP_TIMEOUT
                )
                url = _through(camera.url, await stack.enter_async_context(tunnel))
            try:
                data = await asyncio.to_thread(grab, url, RTSP_TIMEOUT)
            except ToolError:
                raise
            except Exception:
                # PyAV's errors quote the address, login included: none of it is kept.
                raise ToolError(
                    f'The camera "{camera.name}" did not answer: it may be unplugged, or the '
                    "home network unreachable from here."
                ) from None
        if not data:
            raise ToolError(f'The camera "{camera.name}" sent no picture.')
        if _asleep(data):
            raise Asleep(
                f'The camera "{camera.name}" is asleep (a privacy mode, lens closed): it shows '
                "nothing until it is woken in its app."
            )
        return data

    def rtsp_source(camera: RtspCamera) -> Source:
        async def take(ctx: ToolContext) -> bytes:
            try:
                return await clear_frame(camera, await frame(camera))
            except Asleep:
                if camera is not woken_camera:
                    raise
            if ctx.scheduled:
                raise ToolError(ON_REQUEST_ONLY)
            if (ctx.tainted or ctx.quoted) and not ctx.approving:
                raise ParkInstead(WAKE_WAITS)
            async with woken(camera):
                return await clear_frame(camera)

        return take

    def netatmo_source(camera: Camera) -> Source:
        async def take(_: ToolContext) -> bytes:
            assert netatmo is not None
            return await netatmo.live_snapshot(camera)

        return take

    async def sources() -> tuple[dict[str, tuple[str, Source]], dict[str, str]]:
        """Every camera by its key: its name and how to take its picture; and what failed."""
        found = {key: (c.name, rtsp_source(c)) for key, c in streams.items()}
        failed: dict[str, str] = {}
        if netatmo is not None:
            try:
                for camera in await netatmo.cameras():
                    found.setdefault(_key(camera.name), (camera.name, netatmo_source(camera)))
            except ToolError as exc:
                failed["Netatmo"] = str(exc)
        return found, failed

    def keep(ctx: ToolContext, label: str, data: bytes, kind: str, send: bool) -> str:
        stamp = datetime.now(tz).strftime("%H.%M")
        name = f"{label} {stamp}.{IMAGE_EXTENSIONS.get(kind) or 'mp4'}"
        kept = ctx.conversation.keep_file(Attachment(name, kind, data, ORIGIN))
        if send:
            ctx.actions.append({"type": "share_file", "name": kept.filename})
        return kept.filename

    async def take_camera_snapshot(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        asked = str(args.get("camera") or ALL).strip()
        send = args.get("send", True) is not False
        everything, failed = await sources()
        if _key(asked) == ALL:
            chosen = list(everything)
        elif _key(asked) in everything:
            chosen = [_key(asked)]
        else:
            names = [name for name, _ in everything.values()]
            raise ToolError(f"camera is one of: {', '.join([*names, ALL])}.")
        if not chosen:
            raise ToolError(" ".join(failed.values()) or "No camera answered.")
        ctx.account_read = True
        taken = await asyncio.gather(
            *(everything[key][1](ctx) for key in chosen), return_exceptions=True
        )
        for result in taken:
            if isinstance(result, ParkInstead):
                raise result
        created: dict[str, str] = {}
        blank: list[str] = []
        for key, result in zip(chosen, taken, strict=True):
            name = everything[key][0]
            try:
                if isinstance(result, BaseException):
                    raise result
                kind = _checked_image(result, f'The camera "{name}"')
            except ToolError as exc:
                failed[name] = str(exc)
                continue
            created[name] = keep(ctx, name, result, kind, send)
            if key in streams and _blank(result):
                blank.append(name)
        if not created:
            raise ToolError(" ".join(failed.values()))
        answer: dict[str, Any] = {
            "created": created,
            "sent_in_chat": send,
            "check": "read_saved_file shows each image: look at it before describing it.",
        }
        if blank:
            answer["looks_blank"] = {name: LOOKS_BLANK for name in blank}
        if failed:
            answer["failed"] = failed
        return answer

    async def turn_camera(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        assert aqara is not None and woken_camera is not None
        direction = str(args.get("direction") or "")
        if direction not in DIRECTIONS:
            raise ToolError(f"direction is one of: {', '.join(DIRECTIONS)}.")
        seconds = seconds_of(args)
        if ctx.scheduled:
            raise ToolError(ON_REQUEST_ONLY)
        send = args.get("send", True) is not False
        ctx.account_read = True
        async with woken(woken_camera):
            try:
                await aqara.turn(direction, seconds)
            except LoggedOut:
                raise
            except ToolError as exc:
                raise ToolError(
                    f"The camera did not turn: {exc} It may still be coming out of its "
                    "privacy mode; try again in a moment."
                ) from None
            await pause(turn_settle)
            data = await clear_frame(woken_camera)
        kind = _checked_image(data, f'The camera "{woken_camera.name}"')
        answer = {
            "turned": f"{direction} for {seconds:g} s",
            "created": keep(ctx, woken_camera.name, data, kind, send),
            "sent_in_chat": send,
            "check": "read_saved_file shows the new view: look at it before describing it.",
            "to_come_back": "the opposite direction for the same seconds.",
        }
        if _blank(data):
            answer["looks_blank"] = LOOKS_BLANK
        return answer

    def seconds_of(args: dict[str, Any]) -> float:
        try:
            seconds = float(args.get("seconds", 2))
        except (TypeError, ValueError):
            raise ToolError("seconds is a number.") from None
        if not 0.2 <= seconds <= MAX_TURN_SECONDS:
            raise ToolError(f"seconds is between 0.2 and {MAX_TURN_SECONDS:g}.")
        return seconds

    def vet_turn(args: dict[str, Any], _: ToolContext) -> None:
        if str(args.get("direction") or "") not in DIRECTIONS:
            raise ToolError(f"direction is one of: {', '.join(DIRECTIONS)}.")
        seconds_of(args)

    async def describe_turn(args: dict[str, Any]) -> str:
        assert woken_camera is not None
        direction = s.camera_directions.get(str(args.get("direction")), str(args.get("direction")))
        return s.camera_turn_summary.format(
            name=woken_camera.name, direction=direction, seconds=f"{seconds_of(args):g}"
        )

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
        camera = await netatmo.camera(str(event.get("camera_id") or ""))
        if not video:
            data = await netatmo.event_picture(event) if has_picture(event) else None
            if data is None:
                raise ToolError("Netatmo kept no picture of this event.")
            kind = _checked_image(data, "Netatmo")
            label = f"{camera.name} {s.camera_event_label}"
            return {
                "created": keep(ctx, label, data, kind, send),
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
                "The video could not be read from the camera: it may be off or its SD card may "
                "have dropped it."
            ) from None
        if not data:
            raise ToolError("The camera sent an empty video.")
        return {
            "created": keep(ctx, f"{camera.name} {s.camera_video_label}", data, "video/mp4", send),
            "size_kb": round(len(data) / 1024),
            "sent_in_chat": send,
            "longest_seconds": MAX_VIDEO_SECONDS,
        }

    known = [c.name for c in streams.values()]
    if netatmo is not None:
        known.append("each Netatmo camera by its name (get_home_security_status lists them)")
    asleep_note = (
        f'The camera "{woken_camera.name}" sleeps in its privacy mode: it is woken for the '
        "picture and put back to sleep after. "
        if woken_camera is not None
        else ""
    )
    tools = [
        Tool(
            name="take_camera_snapshot",
            description=(
                "Take a picture now from the home's cameras, to see who or what is there (a pet, "
                f"someone, a light left on). camera: {'; '.join(known)}; or all (default). "
                + asleep_note
                + "Each picture is kept as a file: look at it with read_saved_file before "
                "saying what it shows. send: false to keep it without sending it in the chat "
                "(sent by default); send_saved_file sends it later when the user asks to see it."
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
    if woken_camera is not None:
        tools.append(
            Tool(
                name="turn_camera",
                description=(
                    f'Turn the camera "{woken_camera.name}" to look elsewhere in the room, then '
                    "take its picture: direction left, right, up or down, for seconds (2 by "
                    f"default, {MAX_TURN_SECONDS:g} at most; about 3 s is a wide move). Asleep, "
                    "it is woken for the move and put back to sleep after. Only when the user "
                    "asks for it; turn it back the same way once they have seen."
                ),
                input_schema={
                    "type": "object",
                    "properties": {
                        "direction": {"type": "string", "enum": list(DIRECTIONS)},
                        "seconds": {"type": "number"},
                        "send": {"type": "boolean"},
                    },
                    "required": ["direction"],
                },
                handler=turn_camera,
                needs_clean_turn=True,
                proposable=True,
                describe=describe_turn,
                vet=vet_turn,
            )
        )
    if netatmo is not None:
        tools.append(
            Tool(
                name="save_camera_event_media",
                description=(
                    "Keep the picture (default) or the video (video: true, at most "
                    f"{MAX_VIDEO_SECONDS} s) a Netatmo camera recorded of an event, by its id "
                    "from get_camera_events. Kept as a file, sent in the chat unless send is "
                    "false; read_saved_file shows a picture."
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
                keeps=True,
            )
        )
    return tools
