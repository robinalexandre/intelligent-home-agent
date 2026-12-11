"""The Lineup app fills a login in the remote browser (password_fill.py, docs/hub-api.md
§2.10): it asks which field the page the user sees has focused, then sends the login its
AutoFill gave, or asks the server's vault to fill it.

- Only a paired app calls these routes, on the user's tap: the model has no tool that
  reaches them, so a page or a mail it read cannot ask for a fill.
- The values come once, in the body, and go nowhere else: never logged (not even on an
  error), never stored, never in an answer; the body's bytes are overwritten once parsed.
- The origin the sheet showed comes back with them, and the filler types only if the page
  is still on exactly that origin, into the page itself and never into a frame.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request, Response

from lineup_agent.hub import ROUTE, AppDevice, HubError, bad_request, invalid, not_found, respond
from lineup_agent.hub_passkeys import positions_refusal
from lineup_agent.hub_store import Device
from lineup_agent.password_fill import MAX_CODE, Filler, FillRefused, Secret, check_value

router = APIRouter(prefix=ROUTE, include_in_schema=False)

BODY_LIMIT = 8 * 1024


_UNTRUSTED = {
    "passkey_required": "Filling a login from a browser needs a passkey check on it first.",
    "no_passkey": "This browser has no passkey: fill logins from the Apple app.",
    "untrusted_pairing": (
        "This device was paired with a code from a browser: it never fills a login."
    ),
}


def check_trusted(request: Request, device: Device) -> None:
    """The positions' bar, for logins too: a trusted native app, or a browser with a live
    passkey check (hub_passkeys.positions_refusal). A stolen web token alone fills nothing."""
    refusal = positions_refusal(request, device)
    if refusal is not None:
        raise HubError(403, refusal.code, _UNTRUSTED.get(refusal.code, refusal.detail))


def filler_of(request: Request) -> Filler:
    """The agent's filler, which build_agent keeps with its tools (registry.password_filler)."""
    tools = getattr(getattr(request.app.state, "agent", None), "tools", None)
    filler = getattr(tools, "password_filler", None)
    if not isinstance(filler, Filler):
        raise not_found("The remote browser is not running on this server.")
    return filler


async def _body(request: Request) -> dict[str, Any]:
    """The JSON body, its raw bytes overwritten once parsed. Errors name no value."""
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > BODY_LIMIT:
            raw[:] = bytes(len(raw))
            raise HubError(413, "too_large", f"The body is over {BODY_LIMIT} bytes.")
    try:
        body = json.loads(bytes(raw)) if raw.strip() else {}
    except ValueError:
        body = None
    finally:
        raw[:] = bytes(len(raw))
    if not isinstance(body, dict):
        raise bad_request("The body must be a JSON object.")
    return body


def _origin(body: dict[str, Any]) -> str:
    origin = body.get("origin")
    if not isinstance(origin, str) or not origin.startswith(("https://", "http://")):
        raise invalid("origin", "origin is the address the sheet showed, as https://host.")
    return origin


def _chat(body: dict[str, Any]) -> bool:
    """``"from": "chat"``: the fill link of the chat, for the tab the assistant asked a
    login on (Filler.ask); anything else is the tab the user sees."""
    return body.get("from") == "chat"


def _submit(body: dict[str, Any]) -> bool:
    submit = body.get("submit", False)
    if not isinstance(submit, bool):
        raise invalid("submit", "submit is true to send the login form once filled.")
    return submit


def _code(body: dict[str, Any]) -> Secret | None:
    """The one-time code, its spaces taken out; ``ValueError("code")`` when it is not one
    line of text of at most MAX_CODE characters."""
    value = body.get("code")
    if value is None:
        return None
    if not isinstance(value, str) or any(c in value for c in "\r\n"):
        raise ValueError("code")
    value = value.replace(" ", "")
    if len(value) > MAX_CODE:
        raise ValueError("code")
    return check_value(value, "code")


def _wipe(*values: Secret | None) -> None:
    for value in values:
        if value is not None:
            value.wipe()


def _refused(exc: FillRefused) -> HubError:
    status = 404 if exc.code == "no_vault" else 409
    return HubError(status, exc.code, exc.detail)


@router.get("/browser/login-field")
async def login_field(request: Request, me: AppDevice) -> Response:
    """The focused field of the page the user sees in the remote browser."""
    filler = filler_of(request)
    check_trusted(request, me)
    if not filler.phone and not filler.vaults:
        raise not_found("Filling logins is turned off on this server.")
    try:
        found = await filler.focused(
            chat=request.query_params.get("from") == "chat",
            expect=request.query_params.get("expect"),
        )
    except FillRefused as exc:
        raise _refused(exc) from None
    found["vaults"] = [vault.name for vault in filler.vaults]
    return respond(request, found)


@router.post("/browser/fill")
async def fill(request: Request, me: AppDevice) -> Response:
    """Types the login the app's AutoFill gave, on the origin the user was shown."""
    filler = filler_of(request)
    check_trusted(request, me)
    if not filler.phone:
        raise not_found("Filling logins from the app is turned off on this server.")
    body = await _body(request)
    try:
        origin = _origin(body)
        username = password = code = None
        try:
            username = check_value(body.get("username"), "username")
            password = check_value(body.get("password"), "password")
            code = _code(body)
        except ValueError as exc:
            _wipe(username, password, code)
            limit = MAX_CODE if str(exc) == "code" else 1024
            raise invalid(
                str(exc), f"{exc} must be text on one line, at most {limit} characters."
            ) from None
        if code is not None and (username is not None or password is not None):
            _wipe(username, password, code)
            raise invalid("code", "Send a code alone, not with a username or a password.")
        if username is None and password is None and code is None:
            raise invalid("password", "Send a username, a password, both or a code.")
        try:
            submit = _submit(body)
        except HubError:
            _wipe(username, password, code)
            raise
        try:
            if code is not None:
                filled = await filler.fill_code(origin, code, chat=_chat(body), submit=submit)
            else:
                filled = await filler.fill(
                    origin, username, password, chat=_chat(body), submit=submit
                )
        except FillRefused as exc:
            raise _refused(exc) from None
    finally:
        body.clear()
    return respond(request, {"status": "filled", "filled": filled, "code_step": True})


@router.post("/browser/vault-fill")
async def vault_fill(request: Request, me: AppDevice) -> Response:
    """Types the login the server's vault holds for the page's site."""
    filler = filler_of(request)
    check_trusted(request, me)
    if not filler.vaults:
        raise not_found("No password vault is set up on this server.")
    body = await _body(request)
    origin = _origin(body)
    try:
        vault, filled = await filler.fill_from_vault(origin, chat=_chat(body), submit=_submit(body))
    except FillRefused as exc:
        raise _refused(exc) from None
    return respond(
        request, {"status": "filled", "filled": filled, "vault": vault, "code_step": True}
    )
