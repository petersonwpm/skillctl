"""Build a merged, status-annotated view of managed and external skills."""

from __future__ import annotations

from pathlib import Path

from skillctl.application.ports import (
    HomeEntry,
    HomeEntryKind,
    RegisteredSkill,
    Registry,
    SkillHome,
)
from skillctl.domain.errors import InvalidSkillNameError
from skillctl.domain.skill import SkillStatus, SkillView
from skillctl.domain.skill_name import SkillName


class ListSkills:
    """Merge registry entries with the current skill home."""

    _home: SkillHome
    _registry: Registry

    def __init__(self, home: SkillHome, registry: Registry) -> None:
        self._home = home
        self._registry = registry

    def execute(self) -> list[SkillView]:
        registered = {skill.name.value: skill for skill in self._registry.all()}
        entries = {entry.name: entry for entry in self._home.scan()}
        names = sorted(set(registered) | set(entries))
        return [
            self._view(name, registered.get(name), entries.get(name)) for name in names
        ]

    def _view(
        self,
        name: str,
        registered: RegisteredSkill | None,
        entry: HomeEntry | None,
    ) -> SkillView:
        if entry is None:
            return self._view_disabled(name, registered)
        if entry.kind is HomeEntryKind.DIRECTORY:
            return self._view_directory(entry, registered)
        if entry.kind is HomeEntryKind.OTHER:
            return SkillView(entry.name, entry.path, SkillStatus.OTHER)
        return self._view_symlink(name, entry, registered)

    @staticmethod
    def _view_disabled(
        name: str,
        registered: RegisteredSkill | None,
    ) -> SkillView:
        source = registered.source if registered is not None else None
        return SkillView(name, source, SkillStatus.DISABLED)

    @staticmethod
    def _view_directory(
        entry: HomeEntry,
        registered: RegisteredSkill | None,
    ) -> SkillView:
        if registered is None:
            return SkillView(entry.name, entry.path, SkillStatus.EXTERNAL)
        return SkillView(entry.name, entry.path, SkillStatus.CONFLICT)

    def _view_symlink(
        self,
        name: str,
        entry: HomeEntry,
        registered: RegisteredSkill | None,
    ) -> SkillView:
        if not entry.target_exists:
            return SkillView(name, entry.target, SkillStatus.BROKEN)
        if registered is not None:
            return self._view_registered(name, entry.target, registered)
        if not _is_valid_name(name):
            return SkillView(name, entry.target, SkillStatus.OTHER)
        return SkillView(name, entry.target, SkillStatus.ENABLED)

    @staticmethod
    def _view_registered(
        name: str,
        target: Path | None,
        registered: RegisteredSkill,
    ) -> SkillView:
        if registered.source == target:
            return SkillView(name, target, SkillStatus.ENABLED)
        return SkillView(name, target, SkillStatus.CONFLICT)


def _is_valid_name(raw: str) -> bool:
    try:
        _ = SkillName.parse(raw)
    except InvalidSkillNameError:
        return False
    return True
