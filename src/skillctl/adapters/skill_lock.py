"""Best-effort reading of the third-party ``.skill-lock.json`` origin file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from skillctl.domain.skill import SkillOrigin, SkillOriginKind


class SkillLockOrigins:
    """Infer GitHub origins for external skills installed by other tools."""

    _path: Path

    def __init__(self, path: Path) -> None:
        self._path = path

    def get(self, name: str) -> SkillOrigin | None:
        entries = self._load()
        raw = entries.get(name)
        if not isinstance(raw, dict):
            return None
        fields = cast(dict[str, object], raw)
        source_type = fields.get("sourceType")
        if source_type != "github":
            return None
        repo = fields.get("source")
        if not isinstance(repo, str) or "/" not in repo:
            return None
        repo = repo.strip().strip("/").removesuffix(".git")
        if "/" not in repo:
            return None
        raw_skill_path = fields.get("skillPath")
        path: str | None = None
        if isinstance(raw_skill_path, str) and raw_skill_path.strip("/"):
            cleaned = raw_skill_path.strip("/")
            if cleaned == "SKILL.md":
                path = None
            elif cleaned.endswith("/SKILL.md"):
                path = cleaned[: -len("/SKILL.md")]
            else:
                path = cleaned
        raw_url = fields.get("sourceUrl")
        url = raw_url if isinstance(raw_url, str) else f"https://github.com/{repo}"
        return SkillOrigin(
            kind=SkillOriginKind.GITHUB,
            repo=repo,
            path=path,
            url=url,
        )

    def _load(self) -> dict[str, object]:
        if not self._path.is_file():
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
        raw_skills = cast(dict[str, object], payload).get("skills")
        if not isinstance(raw_skills, dict):
            return {}
        return cast(dict[str, object], raw_skills)
