"""The Accounts screen of the Lineup app (docs/hub-api.md §28, over accounts.py): every
personal account in one list, added with a password or an OAuth sign-in, its services
ticked, paused or removed, applied at once.

A password or an authorization code comes in once and stays on the server; no answer holds
a secret. An app that finds no ``accounts`` in ``GET /about`` shows no Accounts screen; an
older app never calls these routes.
"""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Request, Response

from lineup_agent.accounts import AccountError, AccountsRuntime
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    idempotent,
    no_content,
    not_found,
    read_json,
    respond,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix=ROUTE, include_in_schema=False)

_ACCOUNT_ID = re.compile(r"\Aacc_[0-9a-f]{8}\Z")
_FLOW_ID = re.compile(r"\Af_[0-9a-f]{12}\Z")


def _accounts(request: Request) -> AccountsRuntime:
    found: AccountsRuntime | None = getattr(request.app.state, "accounts", None)
    settings = getattr(request.app.state, "settings", None)
    if found is None or (settings is not None and not settings.accounts_in_app):
        raise not_found("The Accounts screen is off on this server (ACCOUNTS_IN_APP).")
    return found


def _error(exc: AccountError) -> HubError:
    return HubError(exc.status, exc.code, exc.detail, field=exc.field)


def _account_id(account_id: str) -> str:
    if not _ACCOUNT_ID.fullmatch(account_id):
        raise not_found("No such account.")
    return account_id


@router.get("/accounts")
async def list_accounts(request: Request, _me: AppDevice) -> Response:
    accounts = _accounts(request)
    return respond(
        request,
        {
            "providers": accounts.providers_json(),
            "accounts": [accounts.account_json(a) for a in accounts.accounts],
        },
    )


@router.post("/accounts")
async def add_account(request: Request, me: AppDevice) -> Response:
    accounts = _accounts(request)
    body = await read_json(request)

    async def create() -> tuple[int, object]:
        try:
            account = await accounts.add_password(body, me.id)
        except AccountError as exc:
            raise _error(exc) from None
        return 201, {"account": accounts.account_json(account)}

    # The password is no part of what the idempotency record keeps a hash of.
    kept = {k: v for k, v in body.items() if k != "password"}
    return await idempotent(request, me.id, create, kept)


@router.post("/accounts/oauth/google/app")
async def google_from_app(request: Request, me: AppDevice) -> Response:
    accounts = _accounts(request)
    body = await read_json(request)

    async def create() -> tuple[int, object]:
        try:
            account = await accounts.google_app(body, me.id)
        except AccountError as exc:
            raise _error(exc) from None
        return 201, {"account": accounts.account_json(account)}

    kept = {k: v for k, v in body.items() if k not in ("code", "code_verifier")}
    return await idempotent(request, me.id, create, kept)


@router.post("/accounts/oauth/google/web")
async def google_from_web(request: Request, _me: AppDevice) -> Response:
    accounts = _accounts(request)
    body = await read_json(request)
    try:
        flow = accounts.google_web(body)
    except AccountError as exc:
        raise _error(exc) from None
    return respond(request, {"flow": accounts.flow_json(flow)}, 201)


@router.post("/accounts/oauth/microsoft")
async def microsoft(request: Request, me: AppDevice) -> Response:
    accounts = _accounts(request)
    body = await read_json(request)
    try:
        flow = await accounts.microsoft(body, me.id)
    except AccountError as exc:
        raise _error(exc) from None
    return respond(request, {"flow": accounts.flow_json(flow)}, 201)


@router.get("/accounts/flows/{flow_id}")
async def read_flow(flow_id: str, request: Request, _me: AppDevice) -> Response:
    accounts = _accounts(request)
    flow = accounts.flow(flow_id) if _FLOW_ID.fullmatch(flow_id) else None
    if flow is None:
        raise not_found("No such sign-in.")
    return respond(request, {"flow": accounts.flow_json(flow)})


@router.delete("/accounts/flows/{flow_id}")
async def cancel_flow(flow_id: str, request: Request, _me: AppDevice) -> Response:
    accounts = _accounts(request)
    if _FLOW_ID.fullmatch(flow_id):
        accounts.cancel(flow_id)
    return no_content()


@router.patch("/accounts/{account_id}")
async def change_account(account_id: str, request: Request, me: AppDevice) -> Response:
    accounts = _accounts(request)
    body = await read_json(request)
    try:
        account = await accounts.update(_account_id(account_id), body)
    except AccountError as exc:
        raise _error(exc) from None
    log.info("Account %s changed by %s", account_id, me.id)
    return respond(request, {"account": accounts.account_json(account)})


@router.post("/accounts/{account_id}/calendars/refresh")
async def refresh_calendars(account_id: str, request: Request, _me: AppDevice) -> Response:
    accounts = _accounts(request)
    try:
        account = await accounts.refresh_calendars(_account_id(account_id))
    except AccountError as exc:
        raise _error(exc) from None
    return respond(request, {"account": accounts.account_json(account)})


@router.delete("/accounts/{account_id}")
async def remove_account(account_id: str, request: Request, me: AppDevice) -> Response:
    accounts = _accounts(request)
    if _ACCOUNT_ID.fullmatch(account_id):
        await accounts.remove(account_id)
        log.info("Account %s removed by %s", account_id, me.id)
    return no_content()
