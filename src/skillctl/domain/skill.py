"""Skill entities and the status of an entry in the skill home."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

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
class SkillSource:
    """A validated local skill directory."""

    path: Path
    name: SkillName


@dataclass(frozen=True, slots=True)
class Skill:
    """A named skill backed by a local source directory."""

    name: SkillName
    source: Path


@dataclass(frozen=True, slots=True)
class SkillView:
    """A read-only projection used by listings and interactive toggles."""

    name: str
    source: Path | None
    status: SkillStatus
