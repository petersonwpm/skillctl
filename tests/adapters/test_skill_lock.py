import json

from skillctl.adapters.skill_lock import SkillLockOrigins
from skillctl.domain.skill import SkillOriginKind


def test_reads_github_origin_from_skill_lock(tmp_path):
    lock = tmp_path / ".skill-lock.json"
    lock.write_text(
        json.dumps(
            {
                "version": 3,
                "skills": {
                    "find-skills": {
                        "source": "vercel-labs/skills",
                        "sourceType": "github",
                        "sourceUrl": "https://github.com/vercel-labs/skills.git",
                        "skillPath": "skills/find-skills/SKILL.md",
                    },
                    "root-skill": {
                        "source": "owner/repo",
                        "sourceType": "github",
                        "skillPath": "SKILL.md",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    origins = SkillLockOrigins(lock)

    origin = origins.get("find-skills")
    assert origin is not None
    assert origin.kind is SkillOriginKind.GITHUB
    assert origin.repo == "vercel-labs/skills"
    assert origin.path == "skills/find-skills"
    assert origin.url == "https://github.com/vercel-labs/skills.git"

    root = origins.get("root-skill")
    assert root is not None
    assert root.path is None
    assert root.url == "https://github.com/owner/repo"


def test_ignores_unknown_malformed_and_missing_lock_files(tmp_path):
    assert SkillLockOrigins(tmp_path / "missing.json").get("demo") is None
    lock = tmp_path / ".skill-lock.json"
    lock.write_text("not json", encoding="utf-8")
    assert SkillLockOrigins(lock).get("demo") is None
    lock.write_text(
        json.dumps(
            {
                "skills": {
                    "other": {
                        "source": "owner/repo",
                        "sourceType": "well-known",
                    },
                    "broken": {"source": "noslash", "sourceType": "github"},
                }
            }
        ),
        encoding="utf-8",
    )
    origins = SkillLockOrigins(lock)
    assert origins.get("other") is None
    assert origins.get("broken") is None
    assert origins.get("missing") is None
