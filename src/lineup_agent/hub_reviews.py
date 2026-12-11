"""A review the user asked for, run by itself on one of their computers, closes once its
report is in (docs/hub.md, "Handoffs that run by themselves").

The runner only writes ``status: done`` and its report into the note, which would wait in
the open handoffs for good. Only a review the hub signed closes here; a run that failed or
asks something stays open. ``auto_closed`` on the note keeps one the user restores open.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Mapping
from zoneinfo import ZoneInfo

from lineup_agent import hub_notes
from lineup_agent.hub_cache import CachedFile, Change, HubCache
from lineup_agent.hub_notes import AUTO_CLOSED, DONE, STAMP, finished_review, taken_in
from lineup_agent.tools.assistant_notes import NoteRefused, StaleFile, with_field
from lineup_agent.tools.assistant_reminders import parse
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

CHECK_SECONDS = 60.0


def to_close(meta: Mapping[str, str]) -> bool:
    return finished_review(meta) and not meta.get(AUTO_CLOSED, "").strip()


class ReviewCloser:
    def __init__(self, cache: HubCache, timezone: str) -> None:
        self.cache = cache
        self.zone = ZoneInfo(timezone)
        self._lock = asyncio.Lock()
        self._refused: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def on_changes(self, changes: list[Change], why: str) -> None:
        # Only the open notes: a close that fails writes in done/ and takes it back, which
        # must not start the next try at once.
        if any(c.new and c.path.rpartition("/")[0] == self.cache.handoffs for c in changes):
            task = asyncio.create_task(self.check())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def check(self) -> None:
        async with self._lock:
            for cached in self.cache.folder(self.cache.handoffs):
                if not cached.path.endswith(".md") or not to_close(cached.note[0]):
                    continue
                key = f"{cached.path}:{hashlib.sha256(cached.text.encode()).hexdigest()}"
                if key in self._refused:
                    continue
                try:
                    await self._close(cached)
                except StaleFile:
                    log.info("%s changed meanwhile: looked at again later", cached.path)
                except NoteRefused as exc:
                    self._refused.add(key)
                    log.warning("the finished review %s stays open: %s", cached.path, exc)
                except ToolError as exc:
                    log.warning("the finished review %s was not closed: %s", cached.path, exc)
                except Exception:
                    log.exception("closing the finished review %s failed", cached.path)

    async def _close(self, cached: CachedFile) -> None:
        current = await self.cache.writer.get(cached.path)
        if current is None or not to_close(parse(current.text)[0]):
            return
        now = hub_notes.current_time(self.zone)
        note = with_field(with_field(current.text, "closed", f"{now:{STAMP}}"), AUTO_CLOSED, "yes")
        taken = taken_in(self.cache, self.cache.handoffs, but=cached.path)
        await self.cache.writer.move(current, f"{self.cache.handoffs}/{DONE}", note, "close", taken)

    async def run(self, every: float = CHECK_SECONDS) -> None:
        """Closes what finished while the server was down, and tries failed closes again."""
        while True:
            await self.check()
            await asyncio.sleep(every)
