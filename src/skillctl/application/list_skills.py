"""Build a merged, status-annotated view of managed and external skills."""

from __future__ import annotations

from pathlib import Path

from skillctl.application.ports import (
    HomeEntry,
    HomeEntryKind,
    LocalSkillScanner,
    OriginLookup,
    RegisteredSkill,
    Registry,
    SecurityAuditor,
    SkillHome,
    SourceInspector,
)
from skillctl.application.security_service import security_source_id
from skillctl.domain.errors import InvalidSkillNameError, SkillctlError
from skillctl.domain.security import (
    SecurityLevel,
    SecuritySummary,
    worst_level,
)
from skillctl.domain.skill import SkillStatus, SkillView
from skillctl.domain.skill_name import SkillName


class ListSkills:
    """Merge registry entries with the current skill home."""

    _home: SkillHome
    _registry: Registry
    _inspector: SourceInspector | None
    _scanner: LocalSkillScanner | None
    _auditor: SecurityAuditor | None
    _origins: OriginLookup | None

    def __init__(
        self,
        home: SkillHome,
        registry: Registry,
        inspector: SourceInspector | None = None,
        scanner: LocalSkillScanner | None = None,
        auditor: SecurityAuditor | None = None,
        origins: OriginLookup | None = None,
    ) -> None:
        self._home = home
        self._registry = registry
        self._inspector = inspector
        self._scanner = scanner
        self._auditor = auditor
        self._origins = origins

    def execute(self) -> list[SkillView]:
        registered = {skill.name.value: skill for skill in self._registry.all()}
        entries = {entry.name: entry for entry in self._home.scan()}
        names = sorted(set(registered) | set(entries))
        return [
            self._enrich(
                self._view(name, registered.get(name), entries.get(name)),
                registered.get(name),
            )
            for name in names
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

    def _enrich(
        self,
        view: SkillView,
        registered: RegisteredSkill | None,
    ) -> SkillView:
        source = view.source
        if source is None or not source.is_dir():
            return view
        description: str | None = None
        if self._inspector is not None:
            try:
                description = self._inspector.inspect(source).metadata.description
            except (SkillctlError, OSError):
                description = None
        security: SecuritySummary | None = None
        if self._scanner is not None:
            local = self._scanner.scan(source)
            remote_level = SecurityLevel.UNKNOWN
            if self._auditor is not None:
                origin = (
                    registered.origin
                    if registered is not None
                    else (self._origins.get(view.name) if self._origins else None)
                )
                source_id = (
                    security_source_id(view.name, origin)
                    if origin is not None
                    else None
                )
                if source_id is not None:
                    cached = self._auditor.cached(source_id)
                    if cached is not None:
                        remote_level = cached.level
            overall = worst_level(remote_level, local.level)
            security = SecuritySummary(
                overall=overall,
                remote=remote_level,
                local=local.level,
            )
        return SkillView(
            name=view.name,
            source=view.source,
            status=view.status,
            description=description,
            security=security,
        )


def _is_valid_name(raw: str) -> bool:
    try:
        _ = SkillName.parse(raw)
    except InvalidSkillNameError:
        return False
    return True
