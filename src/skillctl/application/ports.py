"""Ports that use cases depend on, implemented by infrastructure adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Protocol

from skillctl.domain.skill import SkillSource
from skillctl.domain.skill_name import SkillName


class Settings(Protocol):
    """Runtime paths resolved from the environment."""

    @property
    def skill_home(self) -> Path: ...

    @property
    def state_dir(self) -> Path: ...


class HomeEntryKind(Enum):
    """Kind of filesystem entry found in the skill home."""

    SYMLINK = "symlink"
    DIRECTORY = "directory"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class HomeEntry:
    """A single entry discovered in the skill home."""

    name: str
    path: Path
    kind: HomeEntryKind
    target: Path | None
    target_exists: bool


class SkillHome(Protocol):
    """The directory agents scan for skills."""

    @property
    def path(self) -> Path: ...

    def scan(self) -> list[HomeEntry]: ...

    def get(self, name: str) -> HomeEntry | None: ...

    def link(self, name: str, source: Path) -> None: ...

    def unlink(self, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class RegisteredSkill:
    """A skill source remembered by the registry."""

    name: SkillName
    source: Path
    installed_at: datetime | None = None
    updated_at: datetime | None = None


class Registry(Protocol):
    """Persistent memory of skill sources, independent of their links."""

    def get(self, name: SkillName) -> RegisteredSkill | None: ...

    def all(self) -> list[RegisteredSkill]: ...

    def upsert(self, name: SkillName, source: Path) -> RegisteredSkill: ...


class SourceInspector(Protocol):
    """Validates a local directory as an Agent Skill."""

    def inspect(self, path: Path) -> SkillSource: ...
