"""Parts of the server added from the Lineup app (docs/hub-api.md §2.9, docs/install.md,
"Adding a part from the app"): a container next to the agent (the knowledge base, WhatsApp's
gateway) or an optional part of the agent's image (voice, video, iCloud, investments).

The agent installs nothing itself: it has no Docker socket and no access to the host. On a
server installed by deploy/install.sh, root's supervisor (deploy/supervisor.py) does the
work, from a closed list, and rolls it back when the agent does not answer after. The agent
reaches it on a Unix socket mounted into its container alone (``SUPERVISOR_SOCKET``) and
signs each ask with the key next to it (``SUPERVISOR_KEY_FILE``): HMAC-SHA256 over the
method, the path, the time, a nonce and the body, as ``sign`` does.

Only a paired app's tap reaches it: the routes below take an ``app`` device's token and an
explicit ``confirmed``, a few times in ten minutes. No tool of the assistant imports this
module or reads ``app.state.supervisor`` (tests/test_server_bricks.py keeps it so): what the
model reads can never add a container.

Elsewhere (a server installed by hand, the one-click Hostinger deploy) nothing is added from
here and the app keeps saying how to do it on the server; on a server that does not run in
Docker, that it is done by hand.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, Request, Response

from lineup_agent import feature_settings
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    RateLimiter,
    invalid,
    not_found,
    read_json,
    request_language,
    respond,
)

log = logging.getLogger(__name__)

STATUS_TIMEOUT = 3.0
CHANGE_TIMEOUT = 15.0
# A few taps in ten minutes per device: the supervisor itself takes six jobs a day.
CHANGES = RateLimiter(3, 600.0)
KINDS = ("brick", "extra")
FINAL = ("done", "failed", "rolled_back", "broken")


def _l(en: str, fr: str, es: str, zh: str) -> dict[str, str]:
    return {"en": en, "fr": fr, "es": es, "zh": zh}


def say(words: dict[str, str], language: str) -> str:
    return words.get(language) or words["en"]


# --- What may be added, and for which feature ----------------------------------------------


@dataclass(frozen=True)
class Part:
    kind: str
    name: str
    label: dict[str, str]


PARTS: dict[tuple[str, str], Part] = {
    ("brick", "kb"): Part(
        "brick",
        "kb",
        _l("the knowledge base", "la base de connaissances", "la base de conocimiento", "知识库"),
    ),
    ("brick", "whatsapp"): Part(
        "brick",
        "whatsapp",
        _l(
            "WhatsApp's gateway",
            "la passerelle WhatsApp",
            "la pasarela de WhatsApp",
            "WhatsApp 网关",
        ),
    ),
    ("extra", "voice"): Part(
        "extra",
        "voice",
        _l(
            "speech recognition",
            "la reconnaissance vocale",
            "el reconocimiento de voz",
            "语音识别",
        ),
    ),
    ("extra", "video"): Part(
        "extra",
        "video",
        _l(
            "video for the cameras", "la vidéo des caméras", "el vídeo de las cámaras", "摄像头视频"
        ),
    ),
    ("extra", "icloud"): Part(
        "extra",
        "icloud",
        _l(
            "the iCloud library", "la bibliothèque iCloud", "la biblioteca de iCloud", "iCloud 组件"
        ),
    ),
    ("extra", "investments"): Part(
        "extra",
        "investments",
        _l(
            "the Trade Republic library",
            "la bibliothèque Trade Republic",
            "la biblioteca de Trade Republic",
            "Trade Republic 组件",
        ),
    ),
}

# A feature of hub_features.FEATURES whose container the supervisor adds; the parts of the
# image come from its Configure sheet (feature_settings.Config.extra).
FEATURE_BRICKS = {"kb": "kb", "whatsapp": "whatsapp"}


def part_of(feature: str) -> tuple[str, str] | None:
    """The part a feature needs from the server, if one may be added."""
    if feature in FEATURE_BRICKS:
        return "brick", FEATURE_BRICKS[feature]
    config = feature_settings.config_of(feature)
    if config is not None and config.extra and ("extra", config.extra) in PARTS:
        return "extra", config.extra
    return None


# --- Words ---------------------------------------------------------------------------------

_CONFIRM_ADD = _l(
    "This adds {part} to your server: about {mb} MB to download, then the server restarts "
    "(a few minutes). If it does not answer after, everything goes back as it was.",
    "Cela ajoute {part} à ton serveur : environ {mb} Mo à télécharger, puis le serveur "
    "redémarre (quelques minutes). S'il ne répond pas ensuite, tout revient comme avant.",
    "Esto añade {part} a tu servidor: unos {mb} MB para descargar y luego el servidor se "
    "reinicia (unos minutos). Si después no responde, todo vuelve a como estaba.",
    "这会把{part}添加到你的服务器：约需下载 {mb} MB，然后服务器会重启（几分钟）。"
    "如果之后没有响应，一切会恢复原样。",
)
_CONFIRM_REMOVE = _l(
    "This removes {part} from your server; what it kept stays. The server restarts.",
    "Cela retire {part} de ton serveur ; ce qu'il gardait reste. Le serveur redémarre.",
    "Esto quita {part} de tu servidor; lo que guardaba se queda. El servidor se reinicia.",
    "这会从你的服务器移除{part}；它保存的数据会保留。服务器会重启。",
)
STATE_WORDS: dict[str, dict[str, str]] = {
    "preparing": _l("Getting ready", "Préparation", "Preparando", "准备中"),
    "pulling": _l("Downloading", "Téléchargement", "Descargando", "下载中"),
    "building": _l("Building", "Construction", "Construyendo", "构建中"),
    "starting": _l("Starting", "Démarrage", "Iniciando", "启动中"),
    "checking": _l(
        "Checking it answers",
        "Vérification qu'il répond",
        "Comprobando que responde",
        "检查是否响应",
    ),
    "done": _l("Done", "Terminé", "Hecho", "完成"),
    "failed": _l("Not added", "Pas ajouté", "No se añadió", "未添加"),
    "rolled_back": _l(
        "Put back as it was",
        "Remis comme avant",
        "Vuelto a como estaba",
        "已恢复原样",
    ),
    "broken": _l(
        "Stopped: it needs a look on the server",
        "Arrêté : il faut regarder sur le serveur",
        "Detenido: hay que revisarlo en el servidor",
        "已停止：需要在服务器上检查",
    ),
}
REASON_WORDS: dict[str, dict[str, str]] = {
    "busy": _l(
        "Something else was under way on the server (an update?). Try again later.",
        "Autre chose était en cours sur le serveur (une mise à jour ?). Réessaie plus tard.",
        "Otra cosa estaba en curso en el servidor (¿una actualización?). Inténtalo más tarde.",
        "服务器上正在进行其他操作（更新？）。请稍后再试。",
    ),
    "limit": _l(
        "Six changes a day at most: try again tomorrow.",
        "Six changements par jour au plus : réessaie demain.",
        "Seis cambios al día como máximo: inténtalo mañana.",
        "每天最多六次更改：请明天再试。",
    ),
    "download": _l(
        "The download failed: check the server's connection and its free disk.",
        "Le téléchargement a échoué : vérifie la connexion du serveur et son disque libre.",
        "La descarga falló: revisa la conexión del servidor y su disco libre.",
        "下载失败：请检查服务器的网络连接和可用磁盘空间。",
    ),
    "build": _l(
        "The build failed on the server.",
        "La construction a échoué sur le serveur.",
        "La construcción falló en el servidor.",
        "服务器上的构建失败。",
    ),
    "start": _l(
        "It did not start on the server.",
        "Il n'a pas démarré sur le serveur.",
        "No se inició en el servidor.",
        "它没有在服务器上启动。",
    ),
    "unhealthy": _l(
        "The server did not answer after the change.",
        "Le serveur n'a pas répondu après le changement.",
        "El servidor no respondió después del cambio.",
        "更改后服务器没有响应。",
    ),
}
_MANUAL = _l(
    "This server does not run in Docker: it is added by hand (docs/install.md).",
    "Ce serveur ne tourne pas dans Docker : cela s'ajoute à la main (docs/install.md).",
    "Este servidor no funciona en Docker: se añade a mano (docs/install.md).",
    "此服务器未在 Docker 中运行：需要手动添加（docs/install.md）。",
)
_REFUSED: dict[str, tuple[int, dict[str, str]]] = {
    "busy": (409, REASON_WORDS["busy"]),
    "limit": (429, REASON_WORDS["limit"]),
    "unchanged": (
        409,
        _l(
            "It is that way on the server already.",
            "C'est déjà le cas sur le serveur.",
            "Ya está así en el servidor.",
            "服务器上已经是这样了。",
        ),
    ),
    "not_addable": (
        409,
        _l(
            "No ready-made image has it with what this server runs: it is built by hand.",
            "Aucune image toute faite ne l'a avec ce que ce serveur fait tourner : cela se "
            "construit à la main.",
            "Ninguna imagen ya hecha lo tiene con lo que ejecuta este servidor: se construye "
            "a mano.",
            "没有现成镜像同时包含它和此服务器正在运行的部分：需要手动构建。",
        ),
    ),
    "not_set_up": (
        409,
        _l(
            "The server is not set up yet.",
            "Le serveur n'est pas encore configuré.",
            "El servidor aún no está configurado.",
            "服务器尚未配置。",
        ),
    ),
}
_UNAVAILABLE = _l(
    "Nothing on this server adds parts from the app: add it on the server.",
    "Rien sur ce serveur n'ajoute de partie depuis l'app : ajoute-la sur le serveur.",
    "Nada en este servidor añade partes desde la app: añádela en el servidor.",
    "此服务器无法从 App 添加组件：请在服务器上添加。",
)
_CONFIRM_NEEDED = _l(
    "Confirm first: the app shows what it adds and downloads.",
    "Confirme d'abord : l'app montre ce qui est ajouté et téléchargé.",
    "Confirma primero: la app muestra lo que se añade y se descarga.",
    "请先确认：App 会显示要添加和下载的内容。",
)


def confirm_text(part: Part, on: bool, download_mb: int, language: str) -> str:
    words = _CONFIRM_ADD if on else _CONFIRM_REMOVE
    return say(words, language).format(part=say(part.label, language), mb=download_mb)


def manual_text(language: str) -> str:
    return say(_MANUAL, language)


# --- The supervisor's client ----------------------------------------------------------------


def sign(key: bytes, method: str, path: str, stamp: str, nonce: str, body: bytes) -> str:
    """The request's HMAC-SHA256, hexadecimal: deploy/supervisor.py checks the same."""
    message = "\n".join([method, path, stamp, nonce, hashlib.sha256(body).hexdigest()])
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


class SupervisorError(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status, self.code = status, code


class Supervisor:
    """Root's supervisor, on its socket. The key is read at each call: ``lineup start``
    writes it before the agent starts, and it never leaves this object."""

    def __init__(
        self,
        socket_path: str,
        key_file: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.key_file = Path(key_file)
        self.client = httpx.AsyncClient(
            transport=transport or httpx.AsyncHTTPTransport(uds=socket_path),
            base_url="http://supervisor",
        )
        self.clock = clock

    def _key(self) -> bytes:
        return self.key_file.read_text(encoding="ascii").strip().encode()

    async def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, *, seconds: float
    ) -> dict[str, Any]:
        data = json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
        stamp = str(int(self.clock()))
        nonce = secrets.token_hex(16)
        headers = {
            "X-Lineup-Time": stamp,
            "X-Lineup-Nonce": nonce,
            "X-Lineup-Signature": sign(self._key(), method, path, stamp, nonce, data),
        }
        if data:
            headers["Content-Type"] = "application/json"
        answer = await self.client.request(
            method, path, content=data or None, headers=headers, timeout=seconds
        )
        try:
            content = answer.json()
        except ValueError:
            content = {}
        if not isinstance(content, dict):
            content = {}
        if answer.status_code >= 400:
            raise SupervisorError(answer.status_code, str(content.get("error") or "error"))
        return content

    async def status(self) -> dict[str, Any] | None:
        """What it offers and its last job; None when it does not answer."""
        try:
            return await self.call("GET", "/v1/status", seconds=STATUS_TIMEOUT)
        except (OSError, httpx.HTTPError, SupervisorError) as exc:
            log.warning("The supervisor does not answer: %s", type(exc).__name__)
            return None

    async def change(self, kind: str, name: str, on: bool) -> dict[str, Any]:
        answer = await self.call(
            "POST",
            "/v1/change",
            {"kind": kind, "name": name, "on": on},
            seconds=CHANGE_TIMEOUT,
        )
        return answer.get("job") or {}

    async def restart(self) -> dict[str, Any]:
        answer = await self.call("POST", "/v1/restart", {}, seconds=CHANGE_TIMEOUT)
        return answer.get("job") or {}


def open_supervisor(settings: Any) -> Supervisor | None:
    if not (settings.supervisor_socket and settings.supervisor_key_file):
        return None
    return Supervisor(settings.supervisor_socket, settings.supervisor_key_file)


def _supervisor(app: FastAPI) -> Supervisor | None:
    found = getattr(app.state, "supervisor", None)
    return found if isinstance(found, Supervisor) else None


def _docker(app: FastAPI) -> bool:
    return bool(getattr(app.state, "restart_available", False))


# --- What the app reads ---------------------------------------------------------------------


def _items(status: dict[str, Any] | None) -> dict[tuple[str, str], dict[str, Any]]:
    """The parts the supervisor offers, as it says: ``(kind, name) -> {on, download_mb}``."""
    found: dict[tuple[str, str], dict[str, Any]] = {}
    if not status:
        return found
    for kind, key in (("brick", "bricks"), ("extra", "extras")):
        listed = status.get(key)
        if not isinstance(listed, dict):
            continue
        for name, item in listed.items():
            if (kind, name) not in PARTS or not isinstance(item, dict):
                continue
            mb = item.get("download_mb")
            found[(kind, name)] = {
                "on": item.get("on") is True,
                "download_mb": mb if isinstance(mb, int) and 0 <= mb < 100_000 else 0,
                "addable": item.get("addable", True) is True,
            }
    return found


def job_json(job: Any, language: str) -> dict[str, Any] | None:
    """The supervisor's job, for the app: its step and why it ended so, in the app's
    language. Only the names the lists know are passed on."""
    if not isinstance(job, dict):
        return None
    state = job.get("state")
    part = PARTS.get((job.get("kind"), job.get("name")))
    if state not in STATE_WORDS:
        return None
    reason = job.get("reason")
    reason = reason if reason in REASON_WORDS else None
    kind = part.kind if part else ("stack" if job.get("kind") == "stack" else None)
    return {
        "id": str(job.get("id") or "")[:32],
        "kind": kind,
        "name": part.name if part else None,
        "label": say(part.label, language) if part else None,
        "on": job.get("on") is True,
        "state": state,
        "state_label": say(STATE_WORDS[state], language),
        "final": state in FINAL,
        "reason": reason,
        "reason_text": say(REASON_WORDS[reason], language) if reason else None,
        "steps": [s for s in job.get("steps") or [] if s in STATE_WORDS][:20],
        "started_at": str(job.get("started_at") or "")[:40] or None,
        "at": str(job.get("at") or "")[:40] or None,
    }


class Snapshot:
    """What the supervisor said, read once per request of the app."""

    def __init__(self, mode: str, status: dict[str, Any] | None) -> None:
        self.mode = mode
        self.status = status
        self.items = _items(status) if mode == "supervisor" else {}

    def server_add(self, feature: str, language: str) -> dict[str, Any] | None:
        """The row's "Add to the server": what is added and its confirmation, when the
        supervisor may add what the feature needs and it is not there yet."""
        found = part_of(feature)
        item = self.items.get(found) if found else None
        if found is None or item is None or item["on"] or not item["addable"]:
            return None
        part = PARTS[found]
        return {
            "kind": part.kind,
            "name": part.name,
            "label": say(part.label, language),
            "download_mb": item["download_mb"],
            "confirm": confirm_text(part, True, item["download_mb"], language),
        }

    def manual(self, feature: str) -> bool:
        """The app says it is done by hand: a server that does not run in Docker."""
        return self.mode == "not_docker" and part_of(feature) is not None


async def snapshot(app: FastAPI) -> Snapshot:
    supervisor = _supervisor(app)
    if supervisor is not None:
        status = await supervisor.status()
        return Snapshot("supervisor" if status is not None else "unreachable", status)
    if getattr(app.state, "service_switches", None) is not None:
        return Snapshot("one_click", None)
    return Snapshot("manual" if _docker(app) else "not_docker", None)


# --- Routes (docs/hub-api.md §2.9) -----------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


def _hub(request: Request) -> None:
    if getattr(request.app.state, "hub", None) is None:
        raise not_found("The hub is off on this server (HUB_ENABLED).")


def _features_of(kind: str, name: str) -> list[str]:
    from lineup_agent.hub_features import FEATURES

    return [f.name for f in FEATURES if part_of(f.name) == (kind, name)]


@router.get("/server/bricks")
async def list_parts(request: Request, me: AppDevice) -> Response:
    """What may be added to this server from the app, and the last job's progress."""
    _hub(request)
    language = request_language(request)
    seen = await snapshot(request.app)
    items = [
        {
            "kind": kind,
            "name": name,
            "label": say(PARTS[(kind, name)].label, language),
            "on": item["on"],
            "addable": item["addable"],
            "download_mb": item["download_mb"],
            "confirm": confirm_text(
                PARTS[(kind, name)], not item["on"], item["download_mb"], language
            ),
            "features": _features_of(kind, name),
        }
        for (kind, name), item in sorted(seen.items.items())
    ]
    job = job_json((seen.status or {}).get("job"), language)
    return respond(
        request,
        {
            "mode": seen.mode,
            "available": seen.mode == "supervisor",
            "items": items,
            "job": job,
            "busy": bool((seen.status or {}).get("busy")),
            "manual": manual_text(language) if seen.mode == "not_docker" else None,
        },
    )


def _refused(code: str, status: int) -> HubError:
    found = _REFUSED.get(code)
    if found is None:
        return HubError(502, "supervisor", f"The supervisor refused it ({code}).")
    http_status, words = found
    return HubError(http_status, code, words["en"], words=words)


def _confirmed(body: dict[str, Any]) -> None:
    if body.get("confirmed") is not True:
        raise HubError(428, "confirmation_needed", _CONFIRM_NEEDED["en"], words=_CONFIRM_NEEDED)


def _limited(device: str) -> None:
    if wait := CHANGES.wait(device):
        raise HubError(
            429,
            "rate_limited",
            "Too many changes of the server: wait a little.",
            headers={"Retry-After": str(wait)},
        )


def _ready(request: Request) -> Supervisor:
    supervisor = _supervisor(request.app)
    if supervisor is None:
        raise HubError(409, "not_available", _UNAVAILABLE["en"], words=_UNAVAILABLE)
    return supervisor


@router.post("/server/bricks")
async def change_part(request: Request, me: AppDevice) -> Response:
    """Adds (or removes) one part from the list, once the owner confirmed in the app: the
    supervisor does it and rolls it back if the server does not answer after. ``202`` with
    the job; ``GET /server/bricks`` follows it."""
    _hub(request)
    body = await read_json(request)
    kind, name, on = body.get("kind"), body.get("name"), body.get("on")
    if kind not in KINDS:
        raise invalid("kind", "kind is brick or extra.")
    if not isinstance(name, str) or (kind, name) not in PARTS:
        raise invalid("name", "name is one of the parts GET /server/bricks lists.")
    if not isinstance(on, bool):
        raise invalid("on", "on must be true or false.")
    _confirmed(body)
    supervisor = _ready(request)
    _limited(me.id)
    try:
        job = await supervisor.change(kind, name, on)
    except SupervisorError as exc:
        raise _refused(exc.code, exc.status) from exc
    except (OSError, httpx.HTTPError) as exc:
        log.warning("The supervisor does not answer: %s", type(exc).__name__)
        raise HubError(503, "unavailable", "The server's supervisor does not answer.") from exc
    log.warning(
        "Server part %s %s turned %s, asked by %s", kind, name, "on" if on else "off", me.id
    )
    return respond(request, {"job": job_json(job, request_language(request))}, 202)


@router.post("/server/restart")
async def restart_stack(request: Request, me: AppDevice) -> Response:
    """The whole stack started again as its settings say, by the supervisor (after a part
    left it stopped, for instance); confirmed in the app."""
    _hub(request)
    _confirmed(await read_json(request))
    supervisor = _ready(request)
    _limited(me.id)
    try:
        job = await supervisor.restart()
    except SupervisorError as exc:
        raise _refused(exc.code, exc.status) from exc
    except (OSError, httpx.HTTPError) as exc:
        raise HubError(503, "unavailable", "The server's supervisor does not answer.") from exc
    log.warning("Server stack restarted, asked by %s", me.id)
    return respond(request, {"job": job_json(job, request_language(request))}, 202)
