"""Plugins: code of your own added to the agent at startup, without forking it
(docs/plugins.md).

A plugin is a Python module (or package) with a ``setup(ctx)`` function. It is found three
ways: an installed package's ``lineup_agent.plugins`` entry point, a module named in
``PLUGINS``, or a module or package in ``PLUGINS_DIR``. ``setup`` receives a
``PluginContext`` and adds through it what the plugin brings: tools, loops that run in the
background, routes, words for the system prompt, settings of its own. A plugin whose
``setup`` fails is left out whole, and the agent starts without it.

``PERSONA_FILE`` is the plain-text side of the same idea: a file the owner writes about
the assistant, the home and how to answer, added to the system prompt.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import inspect
import logging
import sys
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, TypeVar

import httpx
from fastapi import APIRouter, FastAPI
from pydantic import ValidationError

from lineup_agent.config import Settings
from lineup_agent.tools.base import Tool

if TYPE_CHECKING:
    from lineup_agent.tools.base import ToolRegistry

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "lineup_agent.plugins"
# Where a module of PLUGINS_DIR is imported, so two plugins never share a module name with
# the agent's own code.
DIR_PACKAGE = "lineup_plugins"
# Enough for a long persona; a file far bigger is a mistake (a binary, a log).
PERSONA_LIMIT = 40_000

Loop = Callable[[], Awaitable[None]]
Section = str | Callable[[], str]
Teller = Callable[[str, str], Awaitable[None]]
T = TypeVar("T")


class PluginError(Exception):
    """A plugin asked for something the agent cannot give (raised in ``setup``)."""


@dataclass
class Watcher:
    """A loop of a plugin's, listed by what_i_can_do among what runs by itself."""

    key: str
    label: str
    does: str


@dataclass
class _Added:
    tools: list[Tool] = field(default_factory=list)
    domains: dict[str, str] = field(default_factory=dict)
    domain_words: dict[str, tuple[str, str]] = field(default_factory=dict)
    loops: list[Loop] = field(default_factory=list)
    watchers: list[Watcher] = field(default_factory=list)
    routers: list[APIRouter] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    stops: list[Callable[[], Any]] = field(default_factory=list)
    live_sources: list[Any] = field(default_factory=list)
    paces: list[Any] = field(default_factory=list)


class PluginContext:
    """What a plugin's ``setup`` is given. Everything it adds is taken only once ``setup``
    returns without an error."""

    def __init__(
        self, name: str, settings: Settings, http: httpx.AsyncClient, plugins: Plugins
    ) -> None:
        self.name = name
        self.settings = settings
        # The agent's shared HTTP client: closed by the agent when it stops.
        self.http = http
        self.log = logging.getLogger(f"{__name__}.{name}")
        self._plugins = plugins
        self._added = _Added()

    @property
    def data_dir(self) -> Path:
        """The plugin's own folder for what must survive a restart: DATA_DIR/plugins/<name>,
        made on first use."""
        folder = Path(self.settings.data_dir) / "plugins" / self.name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def add_tools(self, *tools: Tool, domain: str | None = None) -> None:
        """Tools for the model, with the same flags and rules as the agent's own
        (AGENTS.md, "Tool flags"). ``domain`` groups them in what_i_can_do."""
        for tool in tools:
            if not isinstance(tool, Tool):
                raise PluginError(f"add_tools takes Tool objects, not {type(tool).__name__}")
            self._added.tools.append(tool)
            if domain:
                self._added.domains[tool.name] = domain

    def describe_domain(self, key: str, label: str, summary: str = "") -> None:
        """What what_i_can_do says of one of the plugin's domains."""
        self._added.domain_words[key] = (label, summary)

    def background(
        self, loop: Loop, *, name: str | None = None, label: str = "", does: str = ""
    ) -> None:
        """A coroutine function the agent runs once started and cancels when it stops (a
        watcher, a schedule: loop and sleep inside). With ``name``, what_i_can_do lists it
        as running by itself, in ``label`` and ``does``'s words."""
        if not callable(loop):
            raise PluginError("background takes a coroutine function")
        self._added.loops.append(loop)
        if name:
            self._added.watchers.append(Watcher(name, label or name, does))

    def router(self, router: APIRouter) -> None:
        """Routes served by the agent. A route under /hub/v1 for the Lineup app guards itself
        with ``lineup_agent.hub.AppDevice`` (a paired app's token), as the hub's own do."""
        if not isinstance(router, APIRouter):
            raise PluginError("router takes a fastapi.APIRouter")
        self._added.routers.append(router)

    def prompt(self, section: Section) -> None:
        """Words added to the system prompt: a text, or a function called at each request
        (what it returns is added when not empty)."""
        self._added.sections.append(section)

    def config(self, model: type[T]) -> T:
        """The plugin's own settings: ``model`` is a pydantic-settings ``BaseSettings``
        subclass, read from the environment (and ``.env`` when its ``model_config`` says
        so). A setting that does not validate fails ``setup``: the plugin is left out, and
        the log names the setting and the mistake, never the value (it may be a secret)."""
        try:
            return model()
        except ValidationError as exc:
            raise PluginError(_without_values(exc)) from None

    async def tell(self, text: str, title: str | None = None) -> None:
        """A line for the user, written by the plugin's code: in the main chats, else as a
        push notification. Only once the agent has started (from a loop, a route)."""
        teller = self._plugins.teller
        if teller is None:
            raise PluginError("tell works once the agent has started")
        await teller(title or self.name, text)

    def live_wind_source(self, source: Any) -> None:
        """A source of wind measured now, given to get_live_wind and to the activity
        alerts with the sources LIVE_WIND_SOURCES names: an object with ``name``,
        ``max_age`` (a timedelta) and ``async nearest(lat, lon, radius_km, now)`` returning
        a ``lineup_agent.tools.live_wind.Reading`` or None."""
        for attribute in ("name", "max_age", "nearest"):
            if not hasattr(source, attribute):
                raise PluginError(f"live_wind_source: the source has no {attribute}")
        self._added.live_sources.append(source)

    def browser_pace(self, pace: Any) -> None:
        """A pace for the remote browser's requests to some sites (a bot protection that
        blocks a burst): an object with ``applies(host)``, ``request()`` (an async context
        manager held around each request), ``block()``, ``lift()`` and ``blocked_error()``
        (``lineup_agent.tools.browser.SitePace``). The plugin's own tools share the same
        object, so the pace holds across both."""
        for attribute in ("applies", "request", "block", "lift", "blocked_error"):
            if not callable(getattr(pace, attribute, None)):
                raise PluginError(f"browser_pace: the pace has no {attribute}()")
        self._added.paces.append(pace)

    def on_stop(self, cleanup: Callable[[], Any]) -> None:
        """Called (and awaited when it is a coroutine function) when the agent stops."""
        self._added.stops.append(cleanup)


@dataclass
class Plugins:
    """What the plugins added, for main's wiring."""

    names: list[str] = field(default_factory=list)
    tools: list[Tool] = field(default_factory=list)
    domains: dict[str, str] = field(default_factory=dict)
    domain_words: dict[str, tuple[str, str]] = field(default_factory=dict)
    loops: list[Loop] = field(default_factory=list)
    watchers: list[Watcher] = field(default_factory=list)
    routers: list[APIRouter] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    stops: list[Callable[[], Any]] = field(default_factory=list)
    live_sources: list[Any] = field(default_factory=list)
    paces: list[Any] = field(default_factory=list)
    # Set by main once the main chats are up (tell).
    teller: Teller | None = None
    _routes: list[Any] = field(default_factory=list)

    def take(self, ctx: PluginContext) -> None:
        added = ctx._added
        self.names.append(ctx.name)
        self.tools += added.tools
        self.domains |= added.domains
        self.domain_words |= added.domain_words
        self.loops += added.loops
        self.watchers += added.watchers
        self.routers += added.routers
        self.sections += added.sections
        self.stops += added.stops
        self.live_sources += added.live_sources
        self.paces += added.paces

    def install(self, registry: ToolRegistry) -> None:
        """The tools into the registry, a name the agent already has left out; the loops
        with the registry's jobs, which main's lifespan runs and cancels."""
        taken = registry.names()
        for tool in self.tools:
            if tool.name in taken:
                log.error("Plugin tool %s left out: the agent already has one", tool.name)
                continue
            registry.register(tool)
            taken.add(tool.name)
            if tool.name in self.domains:
                registry.tool_domains[tool.name] = self.domains[tool.name]
        registry.domain_words |= self.domain_words
        registry.jobs += self.loops
        for watcher in self.watchers:
            registry.watcher_words[watcher.key] = (watcher.label, watcher.does)
            registry.watching[watcher.key] = True

    def serve(self, app: FastAPI) -> None:
        """The plugins' routes, until ``withdraw``."""
        before = len(app.router.routes)
        for router in self.routers:
            app.include_router(router)
        self._routes = app.router.routes[before:]

    def withdraw(self, app: FastAPI) -> None:
        for route in self._routes:
            if route in app.router.routes:
                app.router.routes.remove(route)
        self._routes = []

    async def stop(self) -> None:
        for cleanup in self.stops:
            try:
                result = cleanup()
                if inspect.isawaitable(result):
                    await result
            except Exception:
                log.exception("a plugin's cleanup failed")


def _without_values(exc: ValidationError) -> str:
    """Only the declared field and the kind of mistake (``int_parsing``): pydantic's
    message, a validator's own words and the rest of the location (a dict's keys) may all
    quote the values it was given."""
    errors = exc.errors(include_input=False, include_context=False, include_url=False)
    return "settings that can't be used: " + "; ".join(
        f"{str(error['loc'][0]).upper() if error['loc'] else 'settings'}: {error['type']}"
        for error in errors
    )


def _setup_of(target: Any) -> Callable[[PluginContext], Any] | None:
    if isinstance(target, ModuleType):
        target = getattr(target, "setup", None)
    return target if callable(target) else None


def _from_folder(path: Path) -> ModuleType:
    """A module or a package of PLUGINS_DIR, imported as lineup_plugins.<name>."""
    if DIR_PACKAGE not in sys.modules:
        package = ModuleType(DIR_PACKAGE)
        package.__path__ = []
        sys.modules[DIR_PACKAGE] = package
    name = f"{DIR_PACKAGE}.{path.stem}"
    if path.is_dir():
        spec = importlib.util.spec_from_file_location(
            name, path / "__init__.py", submodule_search_locations=[str(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _folder_entries(folder: Path) -> list[Path]:
    if not folder.is_dir():
        log.error("PLUGINS_DIR %s is not a folder: no plugin read from it", folder)
        return []
    return [
        path
        for path in sorted(folder.iterdir())
        if not path.name.startswith(("_", "."))
        and (
            (path.is_file() and path.suffix == ".py")
            or (path.is_dir() and (path / "__init__.py").is_file())
        )
    ]


def discover(settings: Settings) -> Iterator[tuple[str, Callable[[], Any]]]:
    """Each plugin's name and a loader of its module, in a fixed order: entry points, then
    PLUGINS, then PLUGINS_DIR. A name met twice is loaded once."""
    for point in sorted(
        importlib.metadata.entry_points(group=ENTRY_POINT_GROUP), key=lambda p: p.name
    ):
        yield point.name, point.load
    for module in settings.plugins:
        yield module.rpartition(".")[2], lambda module=module: importlib.import_module(module)
    if settings.plugins_dir:
        for path in _folder_entries(Path(settings.plugins_dir)):
            yield path.stem, lambda path=path: _from_folder(path)


def load_plugins(settings: Settings, http: httpx.AsyncClient) -> Plugins:
    """Every plugin set up; one that fails to import or to set up is logged and left out."""
    plugins = Plugins()
    for name, load in discover(settings):
        if name in plugins.names:
            log.warning("Plugin %s found twice: loaded once", name)
            continue
        try:
            setup = _setup_of(load())
            if setup is None:
                raise PluginError("no setup(ctx) function")
            if inspect.iscoroutinefunction(setup):
                raise PluginError("setup must be a plain function, not async")
            ctx = PluginContext(name, settings, http, plugins)
            setup(ctx)
        except PluginError as exc:
            log.error("Plugin %s left out: %s", name, exc)
            continue
        except ValidationError as exc:
            # A model the plugin validated itself: its message would quote the values.
            log.error("Plugin %s left out: %s", name, _without_values(exc))
            continue
        except Exception:
            log.exception("Plugin %s left out: it failed to load", name)
            continue
        plugins.take(ctx)
        log.info(
            "plugin %s: %d tool(s), %d loop(s), %d router(s), %d prompt section(s)",
            name,
            len(ctx._added.tools),
            len(ctx._added.loops),
            len(ctx._added.routers),
            len(ctx._added.sections),
        )
    return plugins


def read_persona(settings: Settings) -> str:
    """PERSONA_FILE's text, or "" when unset; a file that cannot be read is logged and
    skipped, never fatal."""
    if not settings.persona_file:
        return ""
    path = Path(settings.persona_file)
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        log.error("PERSONA_FILE %s not read: %s", path, exc)
        return ""
    if len(text) > PERSONA_LIMIT:
        log.warning("PERSONA_FILE %s cut at %d characters", path, PERSONA_LIMIT)
        text = text[:PERSONA_LIMIT]
    return text
