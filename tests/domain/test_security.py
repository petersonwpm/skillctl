from skillctl.domain.security import (
    LocalScanResult,
    ProviderAudit,
    RemoteAudit,
    SecurityFinding,
    SecurityLevel,
    build_security_report,
    is_rated,
    parse_risk_level,
    worst_level,
)


def test_parse_risk_levels():
    assert parse_risk_level(None) is None
    assert parse_risk_level("NONE") is SecurityLevel.SAFE
    assert parse_risk_level("safe") is SecurityLevel.SAFE
    assert parse_risk_level("LOW") is SecurityLevel.LOW
    assert parse_risk_level("MEDIUM") is SecurityLevel.MEDIUM
    assert parse_risk_level("med") is SecurityLevel.MEDIUM
    assert parse_risk_level("High") is SecurityLevel.HIGH
    assert parse_risk_level("CRITICAL") is SecurityLevel.CRITICAL
    assert parse_risk_level("something-else") is None


def test_worst_level_ignores_unrated_when_a_rating_exists():
    assert worst_level(SecurityLevel.UNKNOWN, SecurityLevel.SAFE) is SecurityLevel.SAFE
    assert (
        worst_level(SecurityLevel.SAFE, SecurityLevel.MEDIUM, SecurityLevel.LOW)
        is SecurityLevel.MEDIUM
    )
    assert worst_level(SecurityLevel.PENDING, SecurityLevel.UNKNOWN) is (
        SecurityLevel.PENDING
    )
    assert worst_level() is SecurityLevel.UNKNOWN
    assert is_rated(SecurityLevel.CRITICAL) is True
    assert is_rated(SecurityLevel.UNKNOWN) is False


def test_provider_level_falls_back_to_status():
    def provider(status, risk=None):
        return ProviderAudit(
            provider="Test",
            slug="test",
            status=status,
            summary="",
            risk_level=risk,
        )

    assert provider("pass").level is SecurityLevel.SAFE
    assert provider("warn").level is SecurityLevel.MEDIUM
    assert provider("fail").level is SecurityLevel.CRITICAL
    assert provider("pass", SecurityLevel.HIGH).level is SecurityLevel.HIGH
    assert provider("fail", SecurityLevel.SAFE).level is SecurityLevel.CRITICAL
    assert provider("mystery").level is SecurityLevel.UNKNOWN


def test_build_report_combines_local_and_remote():
    local = LocalScanResult(
        level=SecurityLevel.HIGH,
        findings=(
            SecurityFinding(
                rule="remote-code-execution",
                severity=SecurityLevel.HIGH,
                message="bad",
                location="script.sh:1",
            ),
        ),
    )
    provider = ProviderAudit(
        provider="Snyk",
        slug="snyk",
        status="warn",
        summary="check",
        risk_level=SecurityLevel.MEDIUM,
    )
    remote = RemoteAudit(
        level=SecurityLevel.MEDIUM,
        providers=(provider,),
        reference="https://skills.sh/owner/repo/demo",
        audited_at="2026-01-01T00:00:00Z",
    )

    report = build_security_report(local, remote)

    assert report.overall is SecurityLevel.HIGH
    assert report.local is SecurityLevel.HIGH
    assert report.remote is SecurityLevel.MEDIUM
    assert report.findings == local.findings
    assert report.providers == (provider,)
    assert report.summary.to_dict() == {
        "overall": "high",
        "remote": "medium",
        "local": "high",
    }
