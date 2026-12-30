"""Security levels, audit records and aggregated reports for skills."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SecurityLevel(str, Enum):
    """Normalized security rating shown to users."""

    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    PENDING = "pending"
    UNKNOWN = "unknown"


_RANK = {
    SecurityLevel.SAFE: 0,
    SecurityLevel.LOW: 1,
    SecurityLevel.MEDIUM: 2,
    SecurityLevel.HIGH: 3,
    SecurityLevel.CRITICAL: 4,
}


def is_rated(level: SecurityLevel) -> bool:
    """Return whether a level maps to an actual risk rating."""
    return level in _RANK


def worst_level(*levels: SecurityLevel) -> SecurityLevel:
    """Return the highest rated level, ignoring unrated placeholders if possible."""
    rated = [level for level in levels if level in _RANK]
    if rated:
        return max(rated, key=lambda level: _RANK[level])
    if SecurityLevel.PENDING in levels:
        return SecurityLevel.PENDING
    return SecurityLevel.UNKNOWN


def parse_risk_level(raw: str | None) -> SecurityLevel | None:
    """Translate a provider risk label into a normalized level."""
    if raw is None:
        return None
    normalized = raw.strip().lower()
    if normalized in {"none", "safe"}:
        return SecurityLevel.SAFE
    if normalized == "low":
        return SecurityLevel.LOW
    if normalized in {"medium", "med"}:
        return SecurityLevel.MEDIUM
    if normalized == "high":
        return SecurityLevel.HIGH
    if normalized == "critical":
        return SecurityLevel.CRITICAL
    return None


@dataclass(frozen=True, slots=True)
class ProviderAudit:
    """One security provider's verdict for a skill."""

    provider: str
    slug: str
    status: str
    summary: str
    risk_level: SecurityLevel | None = None
    categories: tuple[str, ...] = ()
    audited_at: str | None = None
    url: str | None = None

    @property
    def level(self) -> SecurityLevel:
        """Effective level derived from risk label, falling back to status."""
        status = self.status.strip().lower()
        if status == "fail":
            return SecurityLevel.CRITICAL
        if self.risk_level is not None:
            return self.risk_level
        if status == "pass":
            return SecurityLevel.SAFE
        if status == "warn":
            return SecurityLevel.MEDIUM
        return SecurityLevel.UNKNOWN


@dataclass(frozen=True, slots=True)
class SecurityFinding:
    """A single static-analysis finding inside a skill."""

    rule: str
    severity: SecurityLevel
    message: str
    location: str | None = None


@dataclass(frozen=True, slots=True)
class RemoteAudit:
    """Combined remote audit result from a security provider catalog."""

    level: SecurityLevel
    providers: tuple[ProviderAudit, ...] = ()
    reference: str | None = None
    audited_at: str | None = None


@dataclass(frozen=True, slots=True)
class LocalScanResult:
    """Result of the heuristic local scanner."""

    level: SecurityLevel
    findings: tuple[SecurityFinding, ...] = ()


@dataclass(frozen=True, slots=True)
class SecuritySummary:
    """Compact security projection used in listings."""

    overall: SecurityLevel
    remote: SecurityLevel
    local: SecurityLevel

    def to_dict(self) -> dict[str, str]:
        return {
            "overall": self.overall.value,
            "remote": self.remote.value,
            "local": self.local.value,
        }


@dataclass(frozen=True, slots=True)
class SecurityReport:
    """Detailed security report combining remote audits and local scan."""

    overall: SecurityLevel
    remote: SecurityLevel
    local: SecurityLevel
    providers: tuple[ProviderAudit, ...] = ()
    findings: tuple[SecurityFinding, ...] = ()
    reference: str | None = None
    audited_at: str | None = None

    @property
    def summary(self) -> SecuritySummary:
        return SecuritySummary(
            overall=self.overall,
            remote=self.remote,
            local=self.local,
        )


def build_security_report(
    local: LocalScanResult,
    remote: RemoteAudit,
) -> SecurityReport:
    """Combine a local scan and a remote audit into one report."""
    overall = worst_level(remote.level, local.level)
    return SecurityReport(
        overall=overall,
        remote=remote.level,
        local=local.level,
        providers=remote.providers,
        findings=local.findings,
        reference=remote.reference,
        audited_at=remote.audited_at,
    )
