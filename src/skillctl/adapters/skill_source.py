"""Validation and metadata extraction for local skill directories."""

from __future__ import annotations

from pathlib import Path

from skillctl.adapters.frontmatter import metadata_from_frontmatter, parse_frontmatter
from skillctl.domain.errors import InvalidSkillError, InvalidSkillNameError
from skillctl.domain.skill import SkillSource
from skillctl.domain.skill_name import SkillName

_MAX_HEADER_BYTES = 65_536


class MarkdownSkillSourceInspector:
    """Validate a directory and read its metadata from ``SKILL.md`` frontmatter."""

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
        header = self._read_header(manifest)
        frontmatter = parse_frontmatter(header)
        raw_name = frontmatter.values.get("name")
        if raw_name is None or not raw_name.strip():
            raw_name = candidate.name or resolved.name
        try:
            name = SkillName.parse(raw_name)
        except InvalidSkillNameError as exc:
            raise InvalidSkillError(f"{manifest}: {exc}") from exc
        return SkillSource(
            path=resolved,
            name=name,
            metadata=metadata_from_frontmatter(frontmatter),
        )

    def _read_header(self, manifest: Path) -> str:
        try:
            with manifest.open("r", encoding="utf-8", errors="replace") as handle:
                return handle.read(_MAX_HEADER_BYTES)
        except OSError as exc:
            raise InvalidSkillError(f"cannot read {manifest}: {exc}") from exc
