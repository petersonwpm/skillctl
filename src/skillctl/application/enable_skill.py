"""Enable an installed skill by linking its source into the skill home."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from skillctl.application.ports import (
    HomeEntry,
    HomeEntryKind,
    RegisteredSkill,
    Registry,
    SkillHome,
    SourceInspector,
)
from skillctl.domain.errors import (
    ExternalSkillError,
    InvalidSkillError,
    SkillConflictError,
    SkillNotFoundError,
)
from skillctl.domain.skill import Skill
from skillctl.domain.skill_name import SkillName


@dataclass(frozen=True, slots=True)
class EnableResult:
    skill: Skill
    changed: bool


class EnableSkill:
    """Link a registered skill source into the skill home."""

    _home: SkillHome
    _registry: Registry
    _inspector: SourceInspector

    def __init__(
        self,
        home: SkillHome,
        registry: Registry,
        inspector: SourceInspector,
    ) -> None:
        self._home = home
        self._registry = registry
        self._inspector = inspector

    def execute(self, raw_name: str) -> EnableResult:
        name = SkillName.parse(raw_name)
        entry = self._home.get(name.value)
        registered = self._registry.get(name)
        if entry is not None:
            return self._handle_existing(name, entry, registered)
        if registered is None:
            raise SkillNotFoundError(
                f"{name} is not installed; run 'skillctl install <path>' first"
            )
        source = self._inspector.inspect(registered.source)
        self._home.link(name.value, source.path)
        _ = self._registry.upsert(name, source.path)
        return EnableResult(Skill(name, source.path), changed=True)

    def _handle_existing(
        self,
        name: SkillName,
        entry: HomeEntry,
        registered: RegisteredSkill | None,
    ) -> EnableResult:
        if entry.kind is HomeEntryKind.DIRECTORY:
            raise ExternalSkillError(
                f"{name} is an external directory in {entry.path}; skillctl does not manage it"
            )
        if entry.kind is HomeEntryKind.OTHER:
            raise SkillConflictError(
                f"{entry.path} is not a skill link; remove it before enabling {name}"
            )
        target = entry.target
        if target is None:
            raise SkillConflictError(f"cannot determine the target of {entry.path}")
        if not entry.target_exists:
            raise InvalidSkillError(
                f"{name} is a broken link to {target}; "
                + "reinstall it with 'skillctl install <path>'"
            )
        self._guard_registered(name, target, registered)
        if registered is None:
            _ = self._registry.upsert(name, target)
        return EnableResult(Skill(name, target), changed=False)

    @staticmethod
    def _guard_registered(
        name: SkillName,
        target: Path,
        registered: RegisteredSkill | None,
    ) -> None:
        if registered is None:
            return
        if registered.source == target:
            return
        raise SkillConflictError(
            f"{name} is linked to {target} but registered to {registered.source}; "
            + "reinstall it with --force to repair the mismatch"
        )
