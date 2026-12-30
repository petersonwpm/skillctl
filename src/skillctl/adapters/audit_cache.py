"""Best-effort JSON cache for remote security audits."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from skillctl.domain.security import (
    ProviderAudit,
    RemoteAudit,
    SecurityLevel,
    parse_risk_level,
)

_VERSION = 1


@dataclass(frozen=True, slots=True)
class CachedAudit:
    """A cached remote audit together with the time it was fetched."""

    audit: RemoteAudit
    fetched_at: datetime


class JsonAuditCache:
    """Persist remote audit results without making failures fatal."""

    _path: Path

    def __init__(self, path: Path) -> None:
        self._path = path

    def get(self, source_id: str) -> CachedAudit | None:
        return self._load().get(source_id)

    def set(self, source_id: str, audit: RemoteAudit, fetched_at: datetime) -> None:
        entries = self._load()
        entries[source_id] = CachedAudit(audit=audit, fetched_at=fetched_at)
        self._save(entries)

    def _load(self) -> dict[str, CachedAudit]:
        if not self._path.exists():
            return {}
        try:
            payload = cast(
                object,
                json.loads(self._path.read_text(encoding="utf-8")),
            )
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        data = cast(dict[str, object], payload)
        if data.get("version") != _VERSION:
            return {}
        raw_entries = data.get("entries")
        if not isinstance(raw_entries, dict):
            return {}
        entries: dict[str, CachedAudit] = {}
        for key, raw in cast(dict[str, object], raw_entries).items():
            parsed = _parse_entry(raw)
            if parsed is not None:
                entries[key] = parsed
        return entries

    def _save(self, entries: dict[str, CachedAudit]) -> None:
        payload = {
            "version": _VERSION,
            "entries": {
                source_id: _serialize_entry(entries[source_id])
                for source_id in sorted(entries)
            },
        }
        tmp_path: Path | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                tmp_path = Path(handle.name)
                json.dump(payload, handle, indent=2)
                _ = handle.write("\n")
            os.replace(tmp_path, self._path)
        except OSError:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)


def _serialize_entry(entry: CachedAudit) -> dict[str, object]:
    audit = entry.audit
    return {
        "fetched_at": entry.fetched_at.isoformat(),
        "level": audit.level.value,
        "reference": audit.reference,
        "audited_at": audit.audited_at,
        "providers": [
            {
                "provider": provider.provider,
                "slug": provider.slug,
                "status": provider.status,
                "summary": provider.summary,
                "risk_level": (
                    provider.risk_level.value
                    if provider.risk_level is not None
                    else None
                ),
                "categories": list(provider.categories),
                "audited_at": provider.audited_at,
                "url": provider.url,
            }
            for provider in audit.providers
        ],
    }


def _parse_entry(raw: object) -> CachedAudit | None:
    if not isinstance(raw, dict):
        return None
    fields = cast(dict[str, object], raw)
    raw_fetched = fields.get("fetched_at")
    if not isinstance(raw_fetched, str):
        return None
    try:
        fetched_at = datetime.fromisoformat(raw_fetched)
    except ValueError:
        return None
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)
    raw_level = fields.get("level")
    if not isinstance(raw_level, str):
        return None
    try:
        level = SecurityLevel(raw_level)
    except ValueError:
        return None
    reference = fields.get("reference")
    audited_at = fields.get("audited_at")
    raw_providers = fields.get("providers")
    providers: list[ProviderAudit] = []
    if isinstance(raw_providers, list):
        for item in cast(list[object], raw_providers):
            provider = _parse_provider(item)
            if provider is not None:
                providers.append(provider)
    return CachedAudit(
        audit=RemoteAudit(
            level=level,
            providers=tuple(providers),
            reference=reference if isinstance(reference, str) else None,
            audited_at=audited_at if isinstance(audited_at, str) else None,
        ),
        fetched_at=fetched_at,
    )


def _parse_provider(raw: object) -> ProviderAudit | None:
    if not isinstance(raw, dict):
        return None
    fields = cast(dict[str, object], raw)
    provider = fields.get("provider")
    slug = fields.get("slug")
    status = fields.get("status")
    summary = fields.get("summary")
    if not isinstance(provider, str) or not isinstance(slug, str):
        return None
    if not isinstance(status, str):
        status = "unknown"
    raw_risk = fields.get("risk_level")
    risk = parse_risk_level(raw_risk) if isinstance(raw_risk, str) else None
    raw_categories = fields.get("categories")
    categories: tuple[str, ...] = ()
    if isinstance(raw_categories, list):
        categories = tuple(
            item for item in cast(list[object], raw_categories) if isinstance(item, str)
        )
    audited_at = fields.get("audited_at")
    url = fields.get("url")
    return ProviderAudit(
        provider=provider,
        slug=slug,
        status=status,
        summary=summary if isinstance(summary, str) else "",
        risk_level=risk,
        categories=categories,
        audited_at=audited_at if isinstance(audited_at, str) else None,
        url=url if isinstance(url, str) else None,
    )
