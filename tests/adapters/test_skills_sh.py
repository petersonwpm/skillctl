import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import pytest

from skillctl.adapters.audit_cache import JsonAuditCache
from skillctl.adapters.http import HttpError, HttpResponse
from skillctl.adapters.skills_sh import SkillsShAuditor, SkillsShCatalog
from skillctl.domain.errors import CatalogError
from skillctl.domain.security import SecurityLevel

SEARCH_URL = "https://skills.sh/api/search?q=find&owner=vercel-labs"
AUDIT_URL = "https://skills.sh/api/v1/skills/audit/vercel-labs/skills/find-skills"


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, *, headers: Mapping[str, str] | None = None):
        self.calls.append((url, dict(headers or {})))
        value = self.routes.get(url)
        if value is None:
            raise HttpError(f"unexpected URL: {url}")
        if isinstance(value, Exception):
            raise value
        return value


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


def _json(payload, status=200):
    return HttpResponse(
        status=status,
        body=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )


def _audit_response(audits):
    return _json(
        {
            "id": "vercel-labs/skills/find-skills",
            "source": "vercel-labs/skills",
            "slug": "find-skills",
            "audits": audits,
        }
    )


def test_catalog_search_parses_filters_and_limits():
    http = FakeHttp(
        {
            SEARCH_URL: _json(
                {
                    "skills": [
                        {
                            "id": "other/repo/other-skill",
                            "name": "other-skill",
                            "source": "other/repo",
                            "installs": 5,
                        },
                        {
                            "id": "vercel-labs/skills/find-skills",
                            "name": "find-skills",
                            "source": "vercel-labs/skills",
                            "installs": 123456,
                        },
                        {
                            "id": "vercel-labs/skills/second",
                            "name": "second",
                            "source": "vercel-labs/skills",
                            "installs": 2,
                        },
                    ]
                }
            )
        }
    )
    catalog = SkillsShCatalog(http)

    results = catalog.search("find", owner="vercel-labs", limit=1)

    assert len(results) == 1
    assert results[0].id == "vercel-labs/skills/find-skills"
    assert results[0].name == "find-skills"
    assert results[0].source == "vercel-labs/skills"
    assert results[0].installs == 123456
    assert results[0].url == "https://skills.sh/vercel-labs/skills/find-skills"
    assert http.calls[0][1]["Accept"] == "application/json"


def test_catalog_search_errors():
    with pytest.raises(CatalogError, match="empty"):
        SkillsShCatalog(FakeHttp({})).search("  ")
    with pytest.raises(CatalogError, match="positive"):
        SkillsShCatalog(FakeHttp({})).search("find", limit=0)
    with pytest.raises(CatalogError, match="cannot reach"):
        SkillsShCatalog(FakeHttp({"x": HttpError("down")})).search("find")
    with pytest.raises(CatalogError, match="HTTP 500"):
        SkillsShCatalog(
            FakeHttp({"https://skills.sh/api/search?q=find": _json({}, status=500)})
        ).search("find")
    with pytest.raises(CatalogError, match="invalid"):
        SkillsShCatalog(
            FakeHttp(
                {
                    "https://skills.sh/api/search?q=find": HttpResponse(
                        status=200, body=b"{", headers={}
                    )
                }
            )
        ).search("find")
    with pytest.raises(CatalogError, match="no skills"):
        SkillsShCatalog(
            FakeHttp({"https://skills.sh/api/search?q=find": _json({"skills": "nope"})})
        ).search("find")


def test_auditor_combines_providers_and_caches(tmp_path):
    clock = FakeClock()
    response = _audit_response(
        [
            {
                "provider": "Gen Agent Trust Hub",
                "slug": "gen-agent-trust-hub",
                "status": "pass",
                "summary": "Safe",
                "auditedAt": "2026-01-01T00:00:00Z",
                "riskLevel": "SAFE",
            },
            {
                "provider": "Snyk",
                "slug": "snyk",
                "status": "warn",
                "summary": "Medium risk",
                "auditedAt": "2026-01-02T00:00:00Z",
                "riskLevel": "MEDIUM",
                "categories": ["network"],
            },
            {
                "provider": "Socket",
                "slug": "socket",
                "status": "pass",
                "summary": "",
            },
        ]
    )
    http = FakeHttp({AUDIT_URL: response})
    cache = JsonAuditCache(tmp_path / "audits.json")
    auditor = SkillsShAuditor(http, cache, clock=clock)

    audit = auditor.fetch("vercel-labs/skills/find-skills")

    assert audit.level is SecurityLevel.MEDIUM
    assert audit.audited_at == "2026-01-02T00:00:00Z"
    assert audit.reference == "https://skills.sh/vercel-labs/skills/find-skills"
    assert len(audit.providers) == 3
    snyk = audit.providers[1]
    assert snyk.risk_level is SecurityLevel.MEDIUM
    assert snyk.categories == ("network",)
    assert snyk.url == (
        "https://skills.sh/vercel-labs/skills/find-skills/security/snyk"
    )
    assert auditor.cached("vercel-labs/skills/find-skills") == audit

    second = auditor.fetch("vercel-labs/skills/find-skills")
    assert second == audit
    assert len(http.calls) == 1

    clock.advance(hours=25)
    _ = auditor.fetch("vercel-labs/skills/find-skills")
    assert len(http.calls) == 2

    _ = auditor.fetch("vercel-labs/skills/find-skills", refresh=True)
    assert len(http.calls) == 3


def test_auditor_handles_pending_unknown_and_failures(tmp_path):
    clock = FakeClock()
    source_id = "vercel-labs/skills/find-skills"

    not_found = SkillsShAuditor(
        FakeHttp({AUDIT_URL: HttpResponse(status=404, body=b"", headers={})}),
        JsonAuditCache(tmp_path / "pending.json"),
        clock=clock,
    )
    pending = not_found.fetch(source_id)
    assert pending.level is SecurityLevel.PENDING
    assert not_found.fetch(source_id) == pending

    failing_http = FakeHttp({AUDIT_URL: HttpError("offline")})
    offline = SkillsShAuditor(
        failing_http,
        JsonAuditCache(tmp_path / "offline.json"),
        clock=clock,
    )
    assert offline.fetch(source_id).level is SecurityLevel.UNKNOWN
    assert offline.fetch(source_id).level is SecurityLevel.UNKNOWN
    assert len(failing_http.calls) == 2
    assert offline.cached(source_id) is None

    server_error = SkillsShAuditor(
        FakeHttp({AUDIT_URL: HttpResponse(status=500, body=b"", headers={})}),
        JsonAuditCache(tmp_path / "server-error.json"),
        clock=clock,
    )
    assert server_error.fetch(source_id).level is SecurityLevel.UNKNOWN

    empty = SkillsShAuditor(
        FakeHttp({AUDIT_URL: _audit_response([])}),
        JsonAuditCache(tmp_path / "empty.json"),
        clock=clock,
    )
    assert empty.fetch(source_id).level is SecurityLevel.PENDING

    failed = SkillsShAuditor(
        FakeHttp(
            {
                AUDIT_URL: _audit_response(
                    [
                        {
                            "provider": "Test",
                            "slug": "test",
                            "status": "fail",
                            "summary": "dangerous",
                            "riskLevel": "NONE",
                        }
                    ]
                )
            }
        ),
        JsonAuditCache(tmp_path / "failed.json"),
        clock=clock,
    )
    result = failed.fetch(source_id)
    assert result.level is SecurityLevel.CRITICAL
    assert result.providers[0].status == "fail"
