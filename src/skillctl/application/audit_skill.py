"""Audit one installed, local or remote skill."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from skillctl.application.ports import SourceInspector
from skillctl.application.resolve import SkillTargetResolver
from skillctl.application.security_service import SecurityService
from skillctl.domain.security import SecurityReport
from skillctl.domain.skill import SkillOrigin


@dataclass(frozen=True, slots=True)
class AuditResult:
    """Security report and target metadata for one skill."""

    name: str
    source: Path
    origin: SkillOrigin
    security: SecurityReport


class AuditSkill:
    """Evaluate local scan and remote audit for a target."""

    _resolver: SkillTargetResolver
    _inspector: SourceInspector
    _security: SecurityService

    def __init__(
        self,
        resolver: SkillTargetResolver,
        inspector: SourceInspector,
        security: SecurityService,
    ) -> None:
        self._resolver = resolver
        self._inspector = inspector
        self._security = security

    def execute(
        self,
        target: str,
        *,
        skill: str | None = None,
        refresh: bool = False,
        enable_remote: bool = True,
    ) -> AuditResult:
        with self._resolver.open(target, skill=skill) as resolved:
            source = self._inspector.inspect(resolved.path)
            name = str(source.name)
            report = self._security.evaluate(
                name=name,
                path=source.path,
                origin=resolved.origin,
                refresh=refresh,
                enable_remote=enable_remote,
            )
            return AuditResult(
                name=name,
                source=source.path,
                origin=resolved.origin,
                security=report,
            )
