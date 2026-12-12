"""Disable a skill by removing its link while keeping its source registered."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from skillctl.application.ports import (
    HomeEntryKind,
    RegisteredSkill,
    Registry,
    SkillHome,
)
from skillctl.domain.errors import (
    ExternalSkillError,
    SkillConflictError,
    SkillNotFoundError,
)
from skillctl.domain.skill import Skill
from skillctl.domain.skill_name import SkillName


@dataclass(frozen=True, slots=True)
class DisableResult:
    skill: Skill
    changed: bool


class DisableSkill:
    """Remove a skill link, remembering the source for a later enable."""

    _home: SkillHome
    _registry: Registry

    def __init__(self, home: SkillHome, registry: Registry) -> None:
        self._home = home
        self._registry = registry

    def execute(self, raw_name: str) -> DisableResult:
        name = SkillName.parse(raw_name)
        entry = self._home.get(name.value)
        registered = self._registry.get(name)
        if entry is None:
            return self._already_disabled(name, registered)
        if entry.kind is HomeEntryKind.DIRECTORY:
            raise ExternalSkillError(
                f"{name} is an external directory in {entry.path}; skillctl does not manage it"
            )
        if entry.kind is HomeEntryKind.OTHER:
            raise SkillConflictError(
                f"{entry.path} is not a skill link; remove it manually"
            )
        source = self._source_of(entry.target, registered)
        self._home.unlink(name.value)
        _ = self._registry.upsert(name, source)
        return DisableResult(Skill(name, source), changed=True)

    @staticmethod
    def _source_of(
        target: Path | None,
        registered: RegisteredSkill | None,
    ) -> Path:
        if registered is not None:
            return registered.source
        if target is None:
            raise SkillConflictError("cannot determine the source of the skill link")
        return target

    @staticmethod
    def _already_disabled(
        name: SkillName,
        registered: RegisteredSkill | None,
    ) -> DisableResult:
        if registered is None:
            raise SkillNotFoundError(f"{name} is not installed")
        return DisableResult(Skill(name, registered.source), changed=False)
