"""Filesystem adapter for the directory agents scan for skills."""

from __future__ import annotations

import os
from pathlib import Path

from skillctl.application.ports import HomeEntry, HomeEntryKind


class FileSystemSkillHome:
    """A skill home backed by symlinks in a single directory."""

    _root: Path

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def path(self) -> Path:
        return self._root

    def scan(self) -> list[HomeEntry]:
        if not self._root.is_dir():
            return []
        candidates = sorted(self._root.iterdir(), key=lambda path: path.name)
        return [
            self._classify(path) for path in candidates if not path.name.startswith(".")
        ]

    def get(self, name: str) -> HomeEntry | None:
        path = self._root / name
        if not path.is_symlink() and not path.exists():
            return None
        return self._classify(path)

    def link(self, name: str, source: Path) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        os.symlink(source, self._root / name, target_is_directory=True)

    def unlink(self, name: str) -> None:
        (self._root / name).unlink()

    def _classify(self, path: Path) -> HomeEntry:
        if path.is_symlink():
            target = self._resolve_target(path)
            return HomeEntry(
                name=path.name,
                path=path,
                kind=HomeEntryKind.SYMLINK,
                target=target,
                target_exists=target.is_dir(),
            )
        if path.is_dir():
            return HomeEntry(path.name, path, HomeEntryKind.DIRECTORY, None, True)
        return HomeEntry(path.name, path, HomeEntryKind.OTHER, None, True)

    @staticmethod
    def _resolve_target(path: Path) -> Path:
        raw = Path(os.readlink(path))
        if raw.is_absolute():
            return raw.expanduser().resolve()
        return (path.parent / raw).resolve()
