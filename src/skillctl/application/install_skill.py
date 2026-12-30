"""Register and link a local skill directory."""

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
from skillctl.domain.errors import ExternalSkillError, SkillConflictError
from skillctl.domain.skill import Skill, SkillOrigin
from skillctl.domain.skill_name import SkillName


@dataclass(frozen=True, slots=True)
class InstallResult:
    skill: Skill
    created: bool


class InstallSkill:
    """Validate a local skill, remember its source and link it into the home."""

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

    def execute(
        self,
        source_path: str | Path,
        name: str | None = None,
        force: bool = False,
        origin: SkillOrigin | None = None,
    ) -> InstallResult:
        source = self._inspector.inspect(Path(source_path))
        chosen = self._choose_name(source.name, name)
        registered = self._registry.get(chosen)
        self._guard_registered(chosen, registered, source.path, force)
        entry = self._home.get(chosen.value)
        if entry is not None:
            return self._handle_existing(chosen, source.path, entry, force, origin)
        self._home.link(chosen.value, source.path)
        _ = self._registry.upsert(chosen, source.path, origin)
        return InstallResult(Skill(chosen, source.path), created=True)

    @staticmethod
    def _choose_name(source_name: SkillName, override: str | None) -> SkillName:
        if override is None:
            return source_name
        return SkillName.parse(override)

    @staticmethod
    def _guard_registered(
        name: SkillName,
        registered: RegisteredSkill | None,
        source: Path,
        force: bool,
    ) -> None:
        if registered is None:
            return
        if registered.source == source:
            return
        if force:
            return
        raise SkillConflictError(
            f"{name} is already registered to {registered.source}; "
            + "rerun with --force to replace it"
        )

    def _handle_existing(
        self,
        name: SkillName,
        source: Path,
        entry: HomeEntry,
        force: bool,
        origin: SkillOrigin | None = None,
    ) -> InstallResult:
        if entry.kind is HomeEntryKind.DIRECTORY:
            raise ExternalSkillError(
                f"{name} already exists as an external directory in {entry.path}; "
                + "choose another name or remove it manually"
            )
        if entry.kind is HomeEntryKind.OTHER:
            raise SkillConflictError(
                f"{entry.path} already exists and is not a skill link; remove it first"
            )
        if entry.target == source:
            _ = self._registry.upsert(name, source, origin)
            return InstallResult(Skill(name, source), created=False)
        if not force:
            raise SkillConflictError(
                f"{name} is already linked to {entry.target}; "
                + f"rerun with --force to link it to {source} instead"
            )
        self._home.unlink(name.value)
        self._home.link(name.value, source)
        _ = self._registry.upsert(name, source, origin)
        return InstallResult(Skill(name, source), created=True)
