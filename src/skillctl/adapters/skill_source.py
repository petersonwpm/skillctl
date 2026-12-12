"""Validation and metadata extraction for local skill directories."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

from skillctl.domain.errors import InvalidSkillError, InvalidSkillNameError
from skillctl.domain.skill import SkillSource
from skillctl.domain.skill_name import SkillName

_MAX_HEADER_BYTES = 16_384
_NAME_LINE = re.compile(r"^name:\s*(.+?)\s*$")


class MarkdownSkillSourceInspector:
    """Validate a directory and read its name from ``SKILL.md`` frontmatter."""

    def inspect(self, path: Path) -> SkillSource:
        candidate = Path(path).expanduser()
        if not candidate.exists():
            raise InvalidSkillError(f"skill source does not exist: {candidate}")
        if not candidate.is_dir():
            raise InvalidSkillError(f"skill source is not a directory: {candidate}")
        resolved = candidate.resolve()
        manifest = resolved / "SKILL.md"
        if not manifest.is_file():
            raise InvalidSkillError(f"skill source has no SKILL.md: {resolved}")
        raw_name = self._read_name(manifest) or candidate.name or resolved.name
        try:
            name = SkillName.parse(raw_name)
        except InvalidSkillNameError as exc:
            raise InvalidSkillError(f"{manifest}: {exc}") from exc
        return SkillSource(path=resolved, name=name)

    def _read_name(self, manifest: Path) -> str | None:
        try:
            with manifest.open("r", encoding="utf-8", errors="replace") as handle:
                header = handle.read(_MAX_HEADER_BYTES)
        except OSError as exc:
            raise InvalidSkillError(f"cannot read {manifest}: {exc}") from exc
        lines = header.lstrip("\ufeff").splitlines()
        if not lines or lines[0].strip() != "---":
            return None
        for line in lines[1:]:
            if line.strip() == "---":
                return None
            match = _NAME_LINE.match(line)
            if match is None:
                continue
            value = cast(str, match.group(1)).strip().strip("'\"")
            return value or None
        return None
