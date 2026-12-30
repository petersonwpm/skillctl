"""skills.sh catalog search and security audit adapters."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import cast
from urllib.parse import quote, urlencode

from skillctl.adapters.audit_cache import JsonAuditCache
from skillctl.adapters.http import HttpClient, HttpError
from skillctl.application.ports import CatalogSkill
from skillctl.domain.errors import CatalogError
from skillctl.domain.security import (
    ProviderAudit,
    RemoteAudit,
    SecurityLevel,
    parse_risk_level,
    worst_level,
)

_DEFAULT_BASE = "https://skills.sh"
_DEFAULT_TTL = timedelta(hours=24)


class SkillsShCatalog:
    """Search the public skills.sh search endpoint."""

    _http: HttpClient
    _base_url: str

    def __init__(self, http: HttpClient, base_url: str = _DEFAULT_BASE) -> None:
        self._http = http
        self._base_url = base_url.rstrip("/")

    def search(
        self,
        query: str,
        *,
        owner: str | None = None,
        limit: int = 20,
    ) -> list[CatalogSkill]:
        text = query.strip()
        if not text:
            raise CatalogError("search query must not be empty")
        if limit < 1:
            raise CatalogError("search limit must be positive")
        params = {"q": text}
        if owner:
            params["owner"] = owner.strip()
        url = f"{self._base_url}/api/search?{urlencode(params)}"
        try:
            response = self._http.get(url, headers={"Accept": "application/json"})
        except HttpError as exc:
            raise CatalogError(f"cannot reach skills.sh: {exc}") from exc
        if response.status != 200:
            raise CatalogError(f"skills.sh search failed with HTTP {response.status}")
        try:
            payload = cast(
                object,
                json.loads(response.body.decode("utf-8")),
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CatalogError(f"invalid skills.sh search response: {exc}") from exc
        if not isinstance(payload, dict):
            raise CatalogError("invalid skills.sh search response")
        raw_skills = cast(dict[str, object], payload).get("skills")
        if not isinstance(raw_skills, list):
            raise CatalogError("skills.sh search response has no skills list")
        owner_filter = owner.strip().casefold() if owner else None
        results: list[CatalogSkill] = []
        for raw in cast(list[object], raw_skills):
            if len(results) >= limit:
                break
            if not isinstance(raw, dict):
                continue
            item = cast(dict[str, object], raw)
            skill_id = item.get("id")
            if not isinstance(skill_id, str) or not skill_id:
                continue
            raw_name = item.get("name")
            raw_source = item.get("source")
            source = (
                raw_source
                if isinstance(raw_source, str)
                else skill_id.rsplit("/", 1)[0]
            )
            if owner_filter is not None and not source.casefold().startswith(
                owner_filter + "/"
            ):
                continue
            raw_installs = item.get("installs")
            results.append(
                CatalogSkill(
                    id=skill_id,
                    name=raw_name if isinstance(raw_name, str) else skill_id,
                    source=source,
                    installs=(
                        raw_installs
                        if isinstance(raw_installs, int) and raw_installs >= 0
                        else 0
                    ),
                    url=f"{self._base_url}/{skill_id}",
                )
            )
        return results


class SkillsShAuditor:
    """Fetch skills.sh security audits with a TTL cache and soft failures."""

    _http: HttpClient
    _cache: JsonAuditCache
    _base_url: str
    _ttl: timedelta
    _clock: Callable[[], datetime]

    def __init__(
        self,
        http: HttpClient,
        cache: JsonAuditCache,
        *,
        base_url: str = _DEFAULT_BASE,
        ttl: timedelta | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._http = http
        self._cache = cache
        self._base_url = base_url.rstrip("/")
        self._ttl = _DEFAULT_TTL if ttl is None else ttl
        self._clock = clock or _utc_now

    def cached(self, source_id: str) -> RemoteAudit | None:
        entry = self._cache.get(source_id)
        return entry.audit if entry is not None else None

    def fetch(self, source_id: str, *, refresh: bool = False) -> RemoteAudit:
        now = self._clock()
        if not refresh:
            entry = self._cache.get(source_id)
            if entry is not None and now - entry.fetched_at < self._ttl:
                return entry.audit
        reference = f"{self._base_url}/{source_id}"
        encoded = "/".join(
            quote(part, safe="") for part in source_id.split("/") if part
        )
        url = f"{self._base_url}/api/v1/skills/audit/{encoded}"
        try:
            response = self._http.get(url, headers={"Accept": "application/json"})
        except HttpError:
            return RemoteAudit(level=SecurityLevel.UNKNOWN, reference=reference)
        if response.status == 404:
            return RemoteAudit(level=SecurityLevel.PENDING, reference=reference)
        if response.status != 200:
            return RemoteAudit(level=SecurityLevel.UNKNOWN, reference=reference)
        try:
            payload = cast(
                object,
                json.loads(response.body.decode("utf-8")),
            )
        except (UnicodeDecodeError, json.JSONDecodeError):
            return RemoteAudit(level=SecurityLevel.UNKNOWN, reference=reference)
        if not isinstance(payload, dict):
            return RemoteAudit(level=SecurityLevel.UNKNOWN, reference=reference)
        raw_audits = cast(dict[str, object], payload).get("audits")
        if not isinstance(raw_audits, list):
            return RemoteAudit(level=SecurityLevel.UNKNOWN, reference=reference)
        providers: list[ProviderAudit] = []
        for raw in cast(list[object], raw_audits):
            provider = _parse_provider(raw, reference)
            if provider is not None:
                providers.append(provider)
        if not providers:
            audit = RemoteAudit(
                level=SecurityLevel.PENDING,
                reference=reference,
            )
        else:
            audit = RemoteAudit(
                level=worst_level(*(item.level for item in providers)),
                providers=tuple(providers),
                reference=reference,
                audited_at=max(
                    (
                        item.audited_at
                        for item in providers
                        if item.audited_at is not None
                    ),
                    default=None,
                ),
            )
        if audit.level is not SecurityLevel.UNKNOWN:
            self._cache.set(source_id, audit, now)
        return audit


def _parse_provider(raw: object, reference: str) -> ProviderAudit | None:
    if not isinstance(raw, dict):
        return None
    fields = cast(dict[str, object], raw)
    provider = fields.get("provider")
    if not isinstance(provider, str) or not provider:
        return None
    slug = fields.get("slug")
    provider_slug = slug if isinstance(slug, str) and slug else provider.lower()
    status = fields.get("status")
    summary = fields.get("summary")
    raw_risk = fields.get("riskLevel")
    risk = parse_risk_level(raw_risk) if isinstance(raw_risk, str) else None
    raw_categories = fields.get("categories")
    categories: tuple[str, ...] = ()
    if isinstance(raw_categories, list):
        categories = tuple(
            item for item in cast(list[object], raw_categories) if isinstance(item, str)
        )
    raw_audited = fields.get("auditedAt")
    return ProviderAudit(
        provider=provider,
        slug=provider_slug,
        status=status if isinstance(status, str) else "unknown",
        summary=summary if isinstance(summary, str) else "",
        risk_level=risk,
        categories=categories,
        audited_at=raw_audited if isinstance(raw_audited, str) else None,
        url=f"{reference}/security/{provider_slug}",
    )


def _utc_now() -> datetime:
    return datetime.now(UTC)
