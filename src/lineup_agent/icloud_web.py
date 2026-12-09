"""The user's iCloud through the web services icloud.com uses: Reminders, Notes and Find My.

Apple has no public API for them, so this goes through pyicloud, which speaks icloud.com's
private one. It logs in with the Apple ID's own password and 2FA (app-specific passwords
are refused), by hand: `python -m lineup_agent.icloud_web` on the machine that
runs the agent, or from the chat when PUBLIC_URL is set (ICloudLogin: the user types the
password on a one-time page of the agent's own, and the code comes back through
icloud_login), docs/apple.md. The agent keeps only the trusted session that login leaves
on the data volume, never the password, so when Apple ends that session the login must
be done again.

pyicloud is blocking and its session is not safe across threads: one call at a time, in a
worker thread.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib.util
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from lineup_agent.tools.base import Tool, ToolContext, ToolError

log = logging.getLogger(__name__)

T = TypeVar("T")

# Run on the host, outside the agent's container, the login leaves its session where the
# agent never looks: the command says where it runs, and how the user knows it worked.
LOGIN = (
    "in the agent's container, on the machine that runs it: `docker compose exec agent "
    "python -m lineup_agent.icloud_web`, from the folder of docker-compose.yml "
    "(docs/apple.md). It asks the Apple ID password, then the 6-digit code shown on "
    "their devices, and is done only "
    'once it prints "Logged in: N Reminders lists"'
)
CHAT_LOGIN = (
    "from the chat, with no computer: icloud_login gives them a one-time link where they "
    "type the Apple ID password themselves (never in the chat), then the 6-digit code "
    "shown on their devices goes back to icloud_login; or "
)


def renew(chat: bool) -> str:
    how = CHAT_LOGIN + LOGIN if chat else LOGIN
    return (
        "The iCloud login (Reminders, Notes, Find My) has expired: the user must log in "
        f"again {how}."
    )


def find_my_renew(chat: bool) -> str:
    how = CHAT_LOGIN + LOGIN if chat else LOGIN
    return (
        "Find My asks for the Apple ID password again, as Apple does on icloud.com some time "
        "after each login; the agent keeps no password, so locating and ringing devices fail "
        f"until the user logs in again {how}. Offer that login. Reminders and Notes still work."
    )


RENEW = renew(chat=False)
FIND_MY_RENEW = find_my_renew(chat=False)


class LoginNeeded(Exception):
    pass


class LoginExpired(ToolError):
    """Apple wants a login the agent can't do alone: the message says how the user does it."""


def available() -> bool:
    """Whether pyicloud is installed (the "apple" extra; the Docker image has it)."""
    return importlib.util.find_spec("pyicloud") is not None


def session_dir(data_dir: str) -> str:
    """Where the login leaves its session: a folder of DATA_DIR, the agent's alone."""
    return str(Path(data_dir) / "icloud-web")


def open_session(apple_id: str, session_dir: str, password: str | None = None) -> Any:
    """A pyicloud service on the saved session; without a password it never logs in anew."""
    import keyring
    from keyring.backends.null import Keyring as NoKeyring
    from pyicloud import PyiCloudService

    # pyicloud looks for a saved password in the system keyring: there is none to find.
    keyring.set_keyring(NoKeyring())
    Path(session_dir).mkdir(parents=True, exist_ok=True)
    os.chmod(session_dir, 0o700)
    return PyiCloudService(
        apple_id,
        password,
        cookie_directory=session_dir,
        refresh_interval=None,
        with_family=True,
        authenticate=password is not None or _has_session(session_dir),
    )


def _has_session(session_dir: str) -> bool:
    return any(Path(session_dir).glob("*.session"))


class ICloudWeb:
    def __init__(
        self,
        apple_id: str,
        session_dir: str,
        opener: Callable[[str, str], Any] = open_session,
    ) -> None:
        self._apple_id = apple_id
        self._session_dir = session_dir
        self._opener = opener
        self._api: Any = None
        self._lock = threading.Lock()
        self._on_login: list[Callable[[], None]] = []
        # Set once the chat can redo the login (ICloudLogin): the errors then say how.
        self.chat_login = False

    @property
    def apple_id(self) -> str:
        return self._apple_id

    @property
    def session_dir(self) -> str:
        return self._session_dir

    def adopt(self, api: Any) -> None:
        """Serve the next calls from a session just logged in, without a restart."""
        with self._lock:
            self._api = api
        for callback in self._on_login:
            callback()

    def on_login(self, callback: Callable[[], None]) -> None:
        """Call back after each login adopted (Find My's keep-alive starts again on it)."""
        self._on_login.append(callback)

    def _service(self) -> Any:
        if self._api is None:
            api = self._opener(self._apple_id, self._session_dir)
            if not getattr(api, "data", None) or api.requires_2fa or not api.is_trusted_session:
                raise LoginNeeded
            self._api = api
        return self._api

    def _call(self, fn: Callable[[Any], T], find_my: bool) -> T:
        from pyicloud.exceptions import (
            PyiCloud2FARequiredException,
            PyiCloud2SARequiredException,
            PyiCloudAuthRequiredException,
            PyiCloudException,
            PyiCloudFailedLoginException,
        )

        expired = (
            LoginNeeded,
            PyiCloudFailedLoginException,
            PyiCloud2FARequiredException,
            PyiCloud2SARequiredException,
        )
        with self._lock:
            try:
                api = self._service()
            except expired as exc:
                log.warning("iCloud login refused: %s", type(exc).__name__)
                raise LoginExpired(renew(self.chat_login)) from exc
            try:
                return fn(api)
            except PyiCloudAuthRequiredException as exc:
                # Find My's own 450, which pyicloud could not clear with the saved session
                # token: the session still serves the other apps.
                log.warning("Find My wants a fresh login: %s", exc)
                raise LoginExpired(find_my_renew(self.chat_login)) from exc
            except expired as exc:
                if find_my:
                    # On Find My's 450, pyicloud logs in again with the saved session token
                    # (accountLogin), and when Apple refuses that one (421) falls back to the
                    # password, which the agent doesn't have: the account session is intact.
                    log.warning("Find My could not log in again by itself: %s", type(exc).__name__)
                    raise LoginExpired(find_my_renew(self.chat_login)) from exc
                log.warning("iCloud login refused: %s", type(exc).__name__)
                self._api = None
                raise LoginExpired(renew(self.chat_login)) from exc
            except ToolError:
                raise
            except PyiCloudException as exc:
                log.warning("iCloud call failed: %s", exc)
                raise ToolError(f"iCloud unavailable: {type(exc).__name__}") from exc

    async def run(self, fn: Callable[[Any], T], find_my: bool = False) -> T:
        """Run fn(pyicloud service) in a worker thread, one call at a time. A Find My call
        (find_my) that Apple refuses asks for Find My's own login and keeps the session."""
        return await asyncio.to_thread(self._call, fn, find_my)


class ICloudLogin:
    """The iCloud login redone from the chat, with no computer. icloud_login gives a link to
    a page of the agent's own (PAGE_PATH), valid once for a few minutes, where the user
    types the Apple ID password: it goes from their browser to Apple, never through the
    chat or the model, and is forgotten once Apple has answered. Apple then shows a code on
    their devices, which they give in the chat, and icloud_login finishes with it. The
    trusted session lands in the session folder, and the running Reminders, Notes and Find
    My serve from it at once."""

    PAGE_PATH = "/v1/icloud/login"
    VALID_SECONDS = 600
    CODE_TRIES = 3

    def __init__(
        self,
        icloud: ICloudWeb,
        public_url: str,
        opener: Callable[..., Any] = open_session,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._icloud = icloud
        self._opener = opener
        self._clock = clock
        self.page_url = public_url.rstrip("/") + self.PAGE_PATH
        self._links: dict[str, float] = {}
        # The login waiting for its code: pyicloud's service, the password already dropped.
        self._waiting: Any = None
        self._waiting_until = 0.0
        self._tries = 0
        self._lock = asyncio.Lock()
        icloud.chat_login = True

    @property
    def apple_id(self) -> str:
        return self._icloud.apple_id

    def link(self) -> str:
        now = self._clock()
        self._links = {s: t for s, t in self._links.items() if t > now}
        state = secrets.token_urlsafe(24)
        self._links[state] = now + self.VALID_SECONDS
        return f"{self.page_url}?state={state}"

    def link_valid(self, state: str) -> bool:
        return self._links.get(state, 0.0) > self._clock()

    @property
    def code_waiting(self) -> bool:
        return self._waiting is not None and self._waiting_until > self._clock()

    async def submit_password(self, state: str, password: str) -> str:
        """The password typed on the page: "connected", or "code_needed" once Apple has
        sent the code to the user's devices. The link is spent either way."""
        expires = self._links.pop(state, None)
        if expires is None or expires <= self._clock():
            raise ToolError("This iCloud link is unknown or expired: ask for a new one.")
        if not password:
            raise ToolError("No password typed.")
        async with self._lock:
            api, needs_code = await asyncio.to_thread(self._sign_in, password)
            if not needs_code:
                await self._connected(api)
                return "connected"
            self._waiting = api
            self._waiting_until = self._clock() + self.VALID_SECONDS
            self._tries = 0
            return "code_needed"

    def _sign_in(self, password: str) -> tuple[Any, bool]:
        from pyicloud.exceptions import PyiCloudException

        try:
            api = self._opener(self._icloud.apple_id, self._icloud.session_dir, password)
        except PyiCloudException as exc:
            log.warning("iCloud login from the chat refused: %s", type(exc).__name__)
            raise ToolError("Apple refused the password.") from None
        # pyicloud keeps the password to log in anew by itself: the agent never does.
        if hasattr(api, "_password_raw"):
            api._password_raw = None
        if api.requires_2sa:
            raise ToolError("This Apple ID uses two-step verification (2SA): turn on 2FA first.")
        if api.requires_2fa:
            api.request_2fa_code()
            return api, True
        if not api.is_trusted_session and not api.trust_session():
            raise ToolError("Apple did not trust this session: try again.")
        return api, False

    async def finish(self, code: str) -> dict[str, Any]:
        """The code the user's devices showed: the session is trusted, saved and in use."""
        code = "".join(code.split())
        async with self._lock:
            if not self.code_waiting:
                self._waiting = None
                raise ToolError(
                    "No iCloud login is waiting for a code: give the user a new link "
                    "(icloud_login without code) and let them type the password first."
                )
            api = self._waiting
            try:
                accepted = await asyncio.to_thread(self._validate, api, code)
            except ToolError:
                self._waiting = None
                raise
            if not accepted:
                self._tries += 1
                if self._tries >= self.CODE_TRIES:
                    self._waiting = None
                    raise ToolError("Code refused too many times: the login must start again.")
                raise ToolError("Apple refused this code: ask the user for the one shown now.")
            self._waiting = None
            await self._connected(api)
        lists = await self._icloud.run(lambda service: len(list(service.reminders.lists())))
        return {"status": "connected", "reminders_lists": lists}

    @staticmethod
    def _validate(api: Any, code: str) -> bool:
        from pyicloud.exceptions import PyiCloudException

        try:
            if not api.validate_2fa_code(code):
                return False
            if not api.is_trusted_session and not api.trust_session():
                raise ToolError("Apple did not trust this session: the login must start again.")
        except PyiCloudException as exc:
            log.warning("iCloud code check failed: %s", type(exc).__name__)
            raise ToolError("Apple did not take the code: the login must start again.") from None
        return True

    async def _connected(self, api: Any) -> None:
        await asyncio.to_thread(self._icloud.adopt, api)
        log.info("iCloud logged in again from the chat")


def build_icloud_login_tools(login: ICloudLogin) -> list[Tool]:
    async def icloud_login(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        if ctx.scheduled and not ctx.approved_plan:
            raise ToolError("An iCloud login needs the user at their phone: not from a task.")
        code = str(args.get("code") or "").strip()
        if code:
            return await login.finish(code)
        return {
            "link": login.link(),
            "note": (
                "Valid 10 minutes, once. The user opens it and types their Apple ID password "
                "there, never in the chat; Apple then shows a 6-digit code on their devices, "
                "which they give you: call icloud_login again with it."
            ),
        }

    return [
        Tool(
            name="icloud_login",
            description=(
                "Log in to iCloud again (Reminders, Notes, Find My) from the chat, when an "
                'iCloud tool says the login has expired and the user asks for it ("reconnect '
                'iCloud"). Without code: a one-time link where the user types their Apple ID '
                "password themselves; give it as is, in writing, and never ask for the "
                "password in the chat. Then call again with code, the 6-digit code their "
                "devices show: Reminders, Notes and Find My work again at once."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "The 6-digit code shown on the user's devices, once "
                        "they typed the password on the link's page.",
                    }
                },
            },
            handler=icloud_login,
            secret_args=frozenset({"code"}),
        )
    ]


def login(apple_id: str, session_dir: str) -> None:
    """Log in by hand, with the password and the 2FA code; only the session is kept."""
    password = getpass.getpass(f"Apple ID password for {apple_id} (not an app-specific one): ")
    api = open_session(apple_id, session_dir, password)
    if api.requires_2sa:
        raise SystemExit("This Apple ID uses two-step verification (2SA): turn on 2FA first.")
    if api.requires_2fa:
        api.request_2fa_code()
        code = input("2FA code shown on your devices: ").strip()
        if not api.validate_2fa_code(code):
            raise SystemExit("Code refused.")
    if not api.is_trusted_session and not api.trust_session():
        raise SystemExit("Apple did not trust this session: try again.")
    lists = list(api.reminders.lists())
    print(f"Logged in: {len(lists)} Reminders lists. The session is in {session_dir}.")


def main() -> None:
    from lineup_agent.config import get_settings

    settings = get_settings()
    parser = argparse.ArgumentParser(description=login.__doc__)
    parser.add_argument("apple_id", nargs="?", default=settings.icloud_apple_id)
    args = parser.parse_args()
    if not args.apple_id:
        raise SystemExit("Set ICLOUD_APPLE_ID or pass the Apple ID.")
    if not available():
        raise SystemExit('pyicloud is not installed: pip install ".[icloud]"')
    login(args.apple_id, session_dir(settings.data_dir))


if __name__ == "__main__":
    main()
