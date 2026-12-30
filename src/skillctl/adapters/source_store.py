"""Managed filesystem store for downloaded skill sources."""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path

from skillctl.domain.errors import RemoteSourceError
from skillctl.domain.skill_name import SkillName


class FileSystemSourceStore:
    """Store remote skill copies under a state directory with atomic swaps."""

    _root: Path

    def __init__(self, root: Path) -> None:
        self._root = root.expanduser().resolve()

    @property
    def root(self) -> Path:
        return self._root

    def create_staging(self) -> Path:
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=".staging-", dir=self._root)).resolve()
        except OSError as exc:
            raise RemoteSourceError(
                f"cannot create staging directory in {self._root}: {exc}"
            ) from exc

    def target(self, name: SkillName) -> Path:
        return (self._root / name.value).resolve()

    def commit(self, name: SkillName, staged: Path) -> Path:
        target = self.target(name)
        backup: Path | None = None
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                backup = self._root / f".old-{name.value}-{uuid.uuid4().hex}"
                os.replace(target, backup)
            os.replace(staged, target)
        except OSError as exc:
            if backup is not None and backup.exists() and not target.exists():
                try:
                    os.replace(backup, target)
                except OSError:
                    pass
            raise RemoteSourceError(
                f"cannot install managed source for {name}: {exc}"
            ) from exc
        if backup is not None:
            _remove_path(backup)
        return target

    def discard(self, staged: Path) -> None:
        if staged.exists():
            _remove_path(staged)


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
