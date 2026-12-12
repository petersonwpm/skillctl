"""JSON-backed registry of known skill sources."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from skillctl.application.ports import RegisteredSkill
from skillctl.domain.errors import InvalidSkillNameError, RegistryError
from skillctl.domain.skill_name import SkillName

_VERSION = 1


class JsonRegistry:
    """Persist skill sources in a versioned, atomically written JSON file."""

    _path: Path
    _clock: Callable[[], datetime]

    def __init__(
        self,
        path: Path,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._path = path
        self._clock = clock or _utc_now

    @property
    def path(self) -> Path:
        return self._path

    def get(self, name: SkillName) -> RegisteredSkill | None:
        return self._load().get(name.value)

    def all(self) -> list[RegisteredSkill]:
        skills = self._load()
        return [skills[name] for name in sorted(skills)]

    def upsert(self, name: SkillName, source: Path) -> RegisteredSkill:
        skills = self._load()
        now = self._clock()
        canonical = source.expanduser().resolve()
        existing = skills.get(name.value)
        installed_at: datetime | None = (
            now if existing is None else existing.installed_at
        )
        updated_at: datetime | None = now
        if existing is not None and existing.source == canonical:
            updated_at = existing.updated_at
        skill = RegisteredSkill(name, canonical, installed_at, updated_at)
        skills[name.value] = skill
        self._save(skills)
        return skill

    def _load(self) -> dict[str, RegisteredSkill]:
        if not self._path.exists():
            return {}
        try:
            text = self._path.read_text(encoding="utf-8")
            payload = cast(object, json.loads(text))
        except (OSError, json.JSONDecodeError) as exc:
            raise RegistryError(f"cannot read registry {self._path}: {exc}") from exc
        if not isinstance(payload, dict):
            raise RegistryError(f"registry {self._path} must contain a JSON object")
        data = cast(dict[str, object], payload)
        version = data.get("version")
        if version != _VERSION:
            raise RegistryError(
                f"unsupported registry version {version!r} in {self._path}; expected {_VERSION}"
            )
        raw_skills = data.get("skills", {})
        if not isinstance(raw_skills, dict):
            raise RegistryError(
                f"registry {self._path} has a non-object 'skills' field"
            )
        skills = cast(dict[str, object], raw_skills)
        return {name: self._parse_entry(name, entry) for name, entry in skills.items()}

    def _parse_entry(self, raw_name: str, entry: object) -> RegisteredSkill:
        if not isinstance(entry, dict):
            raise RegistryError(f"registry entry {raw_name!r} must be a JSON object")
        fields = cast(dict[str, object], entry)
        raw_source = fields.get("source")
        if not isinstance(raw_source, str) or not raw_source.strip():
            raise RegistryError(f"registry entry {raw_name!r} is missing a source path")
        try:
            name = SkillName.parse(raw_name)
        except InvalidSkillNameError as exc:
            raise RegistryError(
                f"registry entry {raw_name!r} has an invalid name: {exc}"
            ) from exc
        return RegisteredSkill(
            name=name,
            source=Path(raw_source).expanduser().resolve(),
            installed_at=_parse_timestamp(fields.get("installed_at")),
            updated_at=_parse_timestamp(fields.get("updated_at")),
        )

    def _save(self, skills: dict[str, RegisteredSkill]) -> None:
        payload = {
            "version": _VERSION,
            "skills": {name: _serialize(skills[name]) for name in sorted(skills)},
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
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
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self._path)
        except OSError as exc:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            raise RegistryError(f"cannot write registry {self._path}: {exc}") from exc


def _serialize(skill: RegisteredSkill) -> dict[str, str]:
    payload = {"source": str(skill.source)}
    if skill.installed_at is not None:
        payload["installed_at"] = skill.installed_at.isoformat()
    if skill.updated_at is not None:
        payload["updated_at"] = skill.updated_at.isoformat()
    return payload


def _parse_timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _utc_now() -> datetime:
    return datetime.now(UTC)
