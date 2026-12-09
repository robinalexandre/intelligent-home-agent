"""The notes repository as a folder of this server's disk (NOTES_DIR): the user's config sync
folder that Syncthing keeps the same on their computers, read and written as plain files.

It answers what ``NotesRepo`` (tools/assistant_notes.py) answers over GitHub's API, so the
tools, the hub's copy (hub_cache.py) and the task runner work on it unchanged:

- A file's version is the git blob sha of its text, as GitHub gives it for a file in clear.
  A conditional write compares it with the file on disk right before writing.
- Writes are atomic (a temporary file renamed over the old one) and never take a conflict
  copy Syncthing left (``*.sync-conflict-*``) for the file itself.
- ``head()`` is a fingerprint of the folder's listing (names, sizes, modification times), so
  the hub's poll, every few seconds here, costs one ``stat`` per file and reads only what
  changed.
- Nothing is encrypted: the folder holds clear text on this server, as on each computer.
  ``keeps_private`` (where the memory's notes may go) follows the folder's ``.gitattributes``,
  which the config sync keeps for its git copy, or ``NOTES_DIR_PRIVATE`` when the folder never
  goes to a git host.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

from lineup_agent.config_crypt import encrypted_by, patterns_from_attributes
from lineup_agent.tools.assistant_notes import (
    AUTHOR,
    MAX_ATTEMPTS,
    PAST,
    BranchFile,
    FileVersion,
    NoFreeName,
    NotesRepo,
    RepoFile,
    RepoTree,
    RevChanged,
    StaleFile,
    WriteConflict,
    WriteObserver,
    refuse_secrets,
    slugify,
    with_field,
)
from lineup_agent.tools.base import ToolError

log = logging.getLogger(__name__)

# The folders and files of the sync's own machinery, never notes.
SKIPPED_DIRS = frozenset({".git", ".state", ".stfolder", ".stversions"})
CONFLICT = ".sync-conflict-"
TMP_SUFFIX = ".tmp"


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


class FolderNotes:
    """The notes kept in a local folder; the same calls as ``NotesRepo``."""

    def __init__(
        self,
        root: Path,
        author: str = AUTHOR,
        *,
        private: bool = False,
        remote: NotesRepo | None = None,
    ) -> None:
        self.root = root
        self.author = author
        self._private = private
        # GitHub's copy, when there is one, for what only lives there (pr-watch's shared
        # snapshot, on its own branch).
        self._remote = remote
        self._observers: list[WriteObserver] = []
        # (size, mtime_ns) -> blob sha, by path: a file is hashed again only once it changed.
        self._shas: dict[str, tuple[int, int, str]] = {}
        # The last listing's blob shas, for ``blob``.
        self._by_sha: dict[str, str] = {}

    # --- Paths ---------------------------------------------------------------------------

    def _path(self, path: str) -> Path:
        parts = path.strip("/").split("/")
        if not path.strip("/") or any(part in ("", ".", "..") for part in parts):
            raise ToolError(f"Not a path of the notes folder: {path!r}")
        if parts[0] in SKIPPED_DIRS or CONFLICT in parts[-1] or parts[-1].endswith(TMP_SUFFIX):
            raise ToolError(f"Not a path of the notes folder: {path!r}")
        full = self.root.joinpath(*parts)
        self._inside(full, path)
        return full

    def _inside(self, full: Path, path: str) -> None:
        """A link inside the folder must not lead out of it."""
        try:
            full.resolve().relative_to(self.root.resolve())
        except ValueError as exc:
            raise ToolError(f"Not a path of the notes folder: {path!r}") from exc

    def _walk(
        self, folder: str = "", recursive: bool = True
    ) -> Iterator[tuple[str, os.stat_result]]:
        base = self.root / folder.strip("/") if folder.strip("/") else self.root
        if not base.is_dir():
            return
        prefix = f"{folder.strip('/')}/" if folder.strip("/") else ""
        for entry in sorted(os.scandir(base), key=lambda e: e.name):
            if entry.name in SKIPPED_DIRS or entry.name.startswith(".st"):
                continue
            if entry.is_dir(follow_symlinks=False):
                if recursive:
                    yield from self._walk(f"{prefix}{entry.name}", recursive)
            elif entry.is_file(follow_symlinks=False):
                if CONFLICT in entry.name or entry.name.endswith(TMP_SUFFIX):
                    continue
                yield f"{prefix}{entry.name}", entry.stat(follow_symlinks=False)

    def _sha(self, path: str, stat: os.stat_result) -> str:
        known = self._shas.get(path)
        if known and known[0] == stat.st_size and known[1] == stat.st_mtime_ns:
            return known[2]
        sha = blob_sha((self.root / path).read_bytes())
        self._shas[path] = (stat.st_size, stat.st_mtime_ns, sha)
        return sha

    # --- Reading -------------------------------------------------------------------------

    def _read(self, path: str) -> tuple[str, str] | None:
        """The file's blob sha and text; None when there is none."""
        full = self._path(path)
        try:
            data = full.read_bytes()
        except FileNotFoundError:
            return None
        except IsADirectoryError:
            return None
        except OSError as exc:
            raise ToolError(f"Could not read {path}: {exc.strerror}") from exc
        return blob_sha(data), data.decode("utf-8", "replace")

    async def text(self, path: str) -> str:
        found = self._read(path)
        if found is None:
            raise ToolError(f"No file {path} in the notes folder.")
        return found[1]

    async def read_if_any(self, path: str) -> tuple[str, str] | None:
        return self._read(path)

    async def get(self, path: str) -> RepoFile | None:
        found = self._read(path)
        return RepoFile(path, found[0], found[1], False) if found else None

    async def version(self, path: str) -> FileVersion | None:
        found = self._read(path)
        return FileVersion(found[0], found[1], False) if found else None

    async def read_on(self, branch: str, path: str, etag: str = "") -> BranchFile | None:
        """Other branches live on GitHub only: read there when it is set, else none."""
        if self._remote is None:
            return None
        return await self._remote.read_on(branch, path, etag)

    async def files(self, folder: str, recursive: bool = True) -> list[str]:
        return list(await self.list_paths(folder, ".md", recursive))

    async def list_paths(
        self, folder: str, suffix: str | tuple[str, ...] = "", recursive: bool = True
    ) -> dict[str, str]:
        try:
            return {
                path: self._sha(path, stat)
                for path, stat in self._walk(folder, recursive)
                if path.endswith(suffix)
            }
        except OSError as exc:
            raise ToolError(f"Could not list {folder}: {exc.strerror}") from exc

    async def head(self) -> tuple[str, str]:
        """A fingerprint of the whole listing: it changes when any file does."""
        digest = hashlib.sha1(usedforsecurity=False)
        try:
            for path, stat in self._walk():
                digest.update(f"{path}\0{stat.st_size}\0{stat.st_mtime_ns}\n".encode())
        except OSError as exc:
            raise ToolError(f"Could not list the notes folder: {exc.strerror}") from exc
        mark = digest.hexdigest()
        return mark, mark

    async def tree(self, head: tuple[str, str] | None = None) -> RepoTree:
        commit = (head or await self.head())[0]
        blobs = await self.list_paths("")
        self._by_sha = {sha: path for path, sha in blobs.items()}
        self._shas = {p: v for p, v in self._shas.items() if p in blobs}
        return RepoTree(commit, blobs)

    async def blob(self, sha: str) -> str:
        path = self._by_sha.get(sha)
        found = self._read(path) if path else None
        if found is None:
            raise ToolError(f"No file {sha[:7]} in the notes folder any more.")
        return found[1]

    # --- What is private -----------------------------------------------------------------

    def encrypts(self, path: str) -> bool:
        """Files are written in clear here."""
        return False

    def keeps_private(self, folder: str) -> bool:
        """Whether files written in ``folder`` stay off any git host in clear: the whole
        folder when it never goes to one, else the folders its .gitattributes encrypts."""
        if self._private:
            return True
        try:
            attributes = (self.root / ".gitattributes").read_text(encoding="utf-8")
        except OSError:
            return False
        return encrypted_by(f"{folder.strip('/')}/x.md", patterns_from_attributes(attributes))

    def blob_sha(self, path: str, text: str) -> str:
        return blob_sha(text.encode())

    # --- Writing -------------------------------------------------------------------------

    def observe(self, observer: WriteObserver) -> None:
        self._observers.append(observer)

    async def _tell(self, path: str, text: str | None, sha: str | None) -> None:
        for observer in self._observers:
            try:
                await observer(path, text, sha)
            except Exception:
                log.exception("an observer of %s failed", path)

    def _write(self, path: str, text: str, *, new: bool = False) -> str:
        """Writes ``text`` at ``path`` at once (a reader never sees half of it); with ``new``,
        only when no file is there yet, else ``FileExistsError``. Returns its blob sha."""
        full = self._path(path)
        data = text.encode()
        try:
            full.parent.mkdir(parents=True, exist_ok=True)
            # A link that appeared since the path was checked must not lead out of the folder.
            self._inside(full.parent, path)
            # A fresh name, made only if nothing (not even a link) is there.
            fd, name = tempfile.mkstemp(prefix=f".{full.name}.", suffix=TMP_SUFFIX, dir=full.parent)
        except OSError as exc:
            raise ToolError(f"Could not write {path}: {exc.strerror}") from exc
        tmp = Path(name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            if new:
                # A hard link fails when the name is taken: no other writer's file is lost.
                os.link(tmp, full)
                tmp.unlink()
            else:
                tmp.replace(full)
        except FileExistsError:
            tmp.unlink(missing_ok=True)
            raise
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise ToolError(f"Could not write {path}: {exc.strerror}") from exc
        return blob_sha(data)

    def _unlink(self, path: str) -> bool:
        try:
            self._path(path).unlink()
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise ToolError(f"Could not delete {path}: {exc.strerror}") from exc
        return True

    async def _add(self, stem: str, text: str, taken: Callable[[str], bool] | None = None) -> str:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            path = f"{stem}.md" if attempt == 1 else f"{stem}-{attempt}.md"
            if taken is not None and taken(path.rpartition("/")[2]):
                continue
            try:
                sha = self._write(path, text, new=True)
            except FileExistsError:
                continue
            await self._tell(path, text, sha)
            return path
        raise NoFreeName("Could not find a free file name for this note.")

    async def create(
        self,
        folder: str,
        title: str,
        text: str,
        today: str,
        taken: Callable[[str], bool] | None = None,
    ) -> str:
        refuse_secrets(text)
        return await self._add(f"{folder.strip('/')}/{today}-{slugify(title)}", text, taken)

    async def put(
        self,
        path: str,
        text: str,
        why: str,
        rev: str | None = None,
        check_secrets: bool = True,
        *,
        over: FileVersion | None = None,
        new: bool = False,
    ) -> None:
        if check_secrets:
            refuse_secrets(text)
        found = self._read(path)
        current = found[0] if found else None
        if over is not None and current != over.sha:
            raise WriteConflict(f"{path} changed meanwhile.")
        if new and current is not None:
            raise WriteConflict(f"{path} was written meanwhile.")
        if rev is not None and (current or "") != rev:
            raise RevChanged(
                f"{path} changed meanwhile." if current else f"{path} was removed meanwhile."
            )
        try:
            sha = self._write(path, text, new=new)
        except FileExistsError as exc:
            raise WriteConflict(f"{path} was written meanwhile.") from exc
        await self._tell(path, text, sha)

    async def delete(self, path: str, *, over: FileVersion | None = None) -> bool:
        if over is not None:
            found = self._read(path)
            if found is None:
                return False
            if found[0] != over.sha:
                raise WriteConflict(f"{path} changed meanwhile.")
        if not self._unlink(path):
            return False
        await self._tell(path, None, None)
        return True

    async def commit(
        self,
        changes: dict[str, str | None],
        why: str,
        *,
        over: dict[str, FileVersion | None] | None = None,
        check_secrets: bool = True,
    ) -> str:
        """Writes and removes every file of ``changes`` once each file of ``over`` is
        checked to be at its version (None: no file yet). Files are written one by one: a
        reader may see some changes before the others, never half a file."""
        over = over or {}
        for path, text in changes.items():
            self._path(path)
            if text is not None and check_secrets:
                refuse_secrets(text)
        for path, version in over.items():
            found = self._read(path)
            if (found[0] if found else None) != (version.sha if version else None):
                raise WriteConflict(f"{path} changed meanwhile.")
        digest = hashlib.sha1(why.encode(), usedforsecurity=False)
        for path, text in changes.items():
            if text is None:
                gone = self._unlink(path)
                if gone:
                    await self._tell(path, None, None)
                continue
            sha = self._write(path, text)
            digest.update(f"{path}\0{sha}\n".encode())
            await self._tell(path, text, sha)
        return digest.hexdigest()

    async def close(self, path: str, closed_at: str) -> str:
        text = await self.text(path)
        folder, _, name = path.rpartition("/")
        moved = await self._add(
            f"{folder}/{PAST}/{name.removesuffix('.md')}", with_field(text, "closed", closed_at)
        )
        if self._unlink(path):
            await self._tell(path, None, None)
        return moved

    async def close_for_day(self, path: str, day: str) -> None:
        closed = with_field(await self.text(path), "done", day)
        sha = self._write(path, closed)
        await self._tell(path, closed, sha)

    async def replace(self, current: RepoFile, text: str, why: str) -> None:
        refuse_secrets(text)
        found = self._read(current.path)
        if found is None or found[0] != current.sha:
            raise StaleFile(f"{current.path} changed since it was read.")
        sha = self._write(current.path, text)
        await self._tell(current.path, text, sha)

    async def remove(self, current: RepoFile, why: str = "delete") -> None:
        found = self._read(current.path)
        if found is None or found[0] != current.sha:
            raise StaleFile(f"{current.path} changed since it was read.")
        self._unlink(current.path)
        await self._tell(current.path, None, None)

    async def move(
        self,
        current: RepoFile,
        folder: str,
        text: str,
        why: str,
        taken: Callable[[str], bool] | None = None,
    ) -> str:
        refuse_secrets(text)
        stem = current.path.rpartition("/")[2].removesuffix(".md")
        moved = await self._add(f"{folder.strip('/')}/{stem}", text, taken)
        try:
            await self.remove(current, why)
        except ToolError:
            if self._unlink(moved):
                await self._tell(moved, None, None)
            raise
        return moved


class FolderReader:
    """One folder's Markdown notes by file name, as ``ReminderRepo`` gives them from GitHub."""

    def __init__(self, notes: FolderNotes, path: str) -> None:
        self._notes = notes
        self._path = path.strip("/")

    async def files(self) -> list[str]:
        return list((await self.named_files()).values())

    async def named_files(self) -> dict[str, str]:
        found = {}
        for path in await self._notes.list_paths(self._path, ".md", recursive=False):
            read = self._notes._read(path)
            if read is not None:
                found[path.rpartition("/")[2]] = read[1]
        return found
