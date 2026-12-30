"""Readable preview of a skill: metadata, manifest body and file inventory."""

from __future__ import annotations

import os
from pathlib import Path

from skillctl.adapters.frontmatter import parse_frontmatter
from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.domain.errors import InvalidSkillError
from skillctl.domain.skill import SkillDocument, SkillFile

_IGNORED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
_MAX_FILES = 500


class MarkdownSkillPreviewer:
    """Inspect a skill directory and collect its manifest body and files."""

    _inspector: MarkdownSkillSourceInspector

    def __init__(self, inspector: MarkdownSkillSourceInspector | None = None) -> None:
        self._inspector = inspector or MarkdownSkillSourceInspector()

    def read(self, path: Path) -> SkillDocument:
        source = self._inspector.inspect(path)
        manifest = source.path / "SKILL.md"
        try:
            text = manifest.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise InvalidSkillError(f"cannot read {manifest}: {exc}") from exc
        body = parse_frontmatter(text).body
        return SkillDocument(
            source=source,
            body=body,
            files=_list_files(source.path),
        )


def _list_files(root: Path) -> tuple[SkillFile, ...]:
    entries: list[SkillFile] = []
    pending: list[Path] = [root]
    while pending and len(entries) < _MAX_FILES:
        directory = pending.pop()
        try:
            with os.scandir(directory) as iterator:
                children = sorted(iterator, key=lambda entry: entry.name)
        except OSError:
            continue
        for child in reversed(children):
            if len(entries) >= _MAX_FILES:
                break
            relative = Path(child.path).relative_to(root).as_posix()
            try:
                if child.is_symlink():
                    entries.append(
                        SkillFile(
                            path=relative,
                            size=child.stat(follow_symlinks=False).st_size,
                            is_symlink=True,
                        )
                    )
                    continue
                if child.is_dir(follow_symlinks=False):
                    if child.name in _IGNORED_DIRS:
                        continue
                    pending.append(Path(child.path))
                    continue
                if child.is_file(follow_symlinks=False):
                    entries.append(SkillFile(path=relative, size=child.stat().st_size))
            except OSError:
                continue
    entries.sort(key=lambda entry: entry.path)
    return tuple(entries)
