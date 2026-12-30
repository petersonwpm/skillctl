"""Combine local scans and remote audits into a security report."""

from __future__ import annotations

from pathlib import Path

from skillctl.application.ports import LocalSkillScanner, SecurityAuditor
from skillctl.domain.security import (
    RemoteAudit,
    SecurityLevel,
    SecurityReport,
    build_security_report,
    worst_level,
)
from skillctl.domain.skill import SkillOrigin, SkillOriginKind


def security_source_id(name: str, origin: SkillOrigin) -> str | None:
    """Derive the skills.sh audit identifier for a skill origin."""
    if origin.skills_sh_id:
        return origin.skills_sh_id
    if (
        origin.kind in {SkillOriginKind.GITHUB, SkillOriginKind.SKILLS_SH}
        and origin.repo
    ):
        return f"{origin.repo}/{name}"
    return None


class SecurityService:
    """Evaluate a skill with both the local scanner and remote auditor."""

    _scanner: LocalSkillScanner
    _auditor: SecurityAuditor | None

    def __init__(
        self,
        scanner: LocalSkillScanner,
        auditor: SecurityAuditor | None = None,
    ) -> None:
        self._scanner = scanner
        self._auditor = auditor

    def evaluate(
        self,
        *,
        name: str,
        path: Path,
        origin: SkillOrigin,
        refresh: bool = False,
        enable_remote: bool = True,
    ) -> SecurityReport:
        local = self._scanner.scan(path)
        remote = RemoteAudit(level=SecurityLevel.UNKNOWN)
        if enable_remote and self._auditor is not None:
            source_id = security_source_id(name, origin)
            if source_id is not None:
                remote = self._auditor.fetch(source_id, refresh=refresh)
        return build_security_report(local, remote)

    def summary_for(
        self,
        *,
        name: str,
        path: Path,
        origin: SkillOrigin,
    ) -> tuple[SecurityLevel, SecurityLevel, SecurityLevel]:
        """Return cached remote level plus a fresh local scan for listings."""
        local = self._scanner.scan(path)
        remote_level = SecurityLevel.UNKNOWN
        source_id = security_source_id(name, origin)
        if source_id is not None and self._auditor is not None:
            cached = self._auditor.cached(source_id)
            if cached is not None:
                remote_level = cached.level
        return worst_level(remote_level, local.level), remote_level, local.level
