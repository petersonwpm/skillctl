from datetime import UTC, datetime

from skillctl.adapters.audit_cache import JsonAuditCache
from skillctl.domain.security import (
    ProviderAudit,
    RemoteAudit,
    SecurityLevel,
)


def test_cache_round_trips_remote_audit(tmp_path):
    path = tmp_path / "audits.json"
    cache = JsonAuditCache(path)
    audit = RemoteAudit(
        level=SecurityLevel.MEDIUM,
        providers=(
            ProviderAudit(
                provider="Snyk",
                slug="snyk",
                status="warn",
                summary="Medium risk",
                risk_level=SecurityLevel.MEDIUM,
                categories=("network",),
                audited_at="2026-01-01T00:00:00Z",
                url="https://skills.sh/owner/repo/demo/security/snyk",
            ),
        ),
        reference="https://skills.sh/owner/repo/demo",
        audited_at="2026-01-01T00:00:00Z",
    )
    fetched = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)

    cache.set("owner/repo/demo", audit, fetched)

    entry = JsonAuditCache(path).get("owner/repo/demo")
    assert entry is not None
    assert entry.fetched_at == fetched
    assert entry.audit == audit


def test_corrupt_or_missing_cache_is_ignored(tmp_path):
    path = tmp_path / "audits.json"
    path.write_text("{not json", encoding="utf-8")

    cache = JsonAuditCache(path)

    assert cache.get("owner/repo/demo") is None
    assert JsonAuditCache(tmp_path / "missing.json").get("x") is None


def test_invalid_entries_in_cache_are_skipped(tmp_path):
    path = tmp_path / "audits.json"
    path.write_text(
        '{"version": 1, "entries": {"bad": {"fetched_at": "no"}}}',
        encoding="utf-8",
    )

    assert JsonAuditCache(path).get("bad") is None
