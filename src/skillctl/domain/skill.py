"""Skill entities and the status of an entry in the skill home."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from skillctl.domain.security import SecurityReport, SecuritySummary
from skillctl.domain.skill_name import SkillName


class SkillStatus(str, Enum):
    """How an entry currently exists in the skill home."""

    ENABLED = "enabled"
    DISABLED = "disabled"
    BROKEN = "broken"
    EXTERNAL = "external"
    CONFLICT = "conflict"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class SkillMetadata:
    """Descriptive fields read from the ``SKILL.md`` frontmatter."""

    description: str | None = None
    license: str | None = None
    compatibility: str | None = None
    allowed_tools: tuple[str, ...] = ()
    metadata: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class SkillSource:
    """A validated local skill directory."""

    path: Path
    name: SkillName
    metadata: SkillMetadata = field(default_factory=SkillMetadata)


class SkillOriginKind(str, Enum):
    """Where a skill source originally came from."""

    LOCAL = "local"
    GITHUB = "github"
    SKILLS_SH = "skills.sh"


@dataclass(frozen=True, slots=True)
class SkillOrigin:
    """Provenance recorded for a skill source."""

    kind: SkillOriginKind = SkillOriginKind.LOCAL
    repo: str | None = None
    path: str | None = None
    ref: str | None = None
    commit: str | None = None
    skills_sh_id: str | None = None
    url: str | None = None

    @classmethod
    def local(cls) -> SkillOrigin:
        """Origin of a skill installed directly from a local directory."""
        return cls()

    def describe(self) -> str:
        """Return a compact human-readable origin label."""
        match self.kind:
            case SkillOriginKind.LOCAL:
                return "local"
            case SkillOriginKind.GITHUB:
                base = f"github:{self.repo or '?'}"
                if self.path:
                    base += f"/{self.path}"
                if self.commit:
                    base += f"@{self.commit[:7]}"
                elif self.ref:
                    base += f"@{self.ref}"
                return base
            case SkillOriginKind.SKILLS_SH:
                label = f"skills.sh:{self.skills_sh_id or '?'}"
                if self.commit:
                    label += f"@{self.commit[:7]}"
                return label


@dataclass(frozen=True, slots=True)
class SkillFile:
    """A file included in a skill directory."""

    path: str
    size: int
    is_symlink: bool = False


@dataclass(frozen=True, slots=True)
class SkillDocument:
    """Full readable content and file inventory of a skill directory."""

    source: SkillSource
    body: str
    files: tuple[SkillFile, ...]


@dataclass(frozen=True, slots=True)
class Skill:
    """A named skill backed by a local source directory."""

    name: SkillName
    source: Path


@dataclass(frozen=True, slots=True)
class SkillDetails:
    """Complete preview of a skill, including its security report."""

    name: str
    status: SkillStatus | None
    source: SkillSource
    origin: SkillOrigin
    body: str
    files: tuple[SkillFile, ...]
    security: SecurityReport


@dataclass(frozen=True, slots=True)
class SkillView:
    """A read-only projection used by listings and interactive toggles."""

    name: str
    source: Path | None
    status: SkillStatus
    description: str | None = None
    security: SecuritySummary | None = None
