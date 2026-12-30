import json
from datetime import UTC, datetime, timedelta

import pytest

from skillctl.adapters.json_registry import JsonRegistry
from skillctl.domain.errors import RegistryError
from skillctl.domain.skill import SkillOrigin, SkillOriginKind
from skillctl.domain.skill_name import SkillName


class FakeClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        current = self._now
        self._now += timedelta(seconds=1)
        return current


def test_missing_registry_is_empty(tmp_path):
    registry = JsonRegistry(tmp_path / "state" / "registry.json")

    assert registry.all() == []
    assert registry.get(SkillName.parse("demo")) is None


def test_upsert_persists_and_preserves_timestamps_for_same_source(tmp_path):
    path = tmp_path / "state" / "registry.json"
    registry = JsonRegistry(path, clock=FakeClock())

    first = registry.upsert(SkillName.parse("demo"), tmp_path / "one")
    second = registry.upsert(SkillName.parse("demo"), tmp_path / "one")

    assert second.installed_at == first.installed_at
    assert second.updated_at == first.updated_at
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == 2
    assert payload["skills"]["demo"]["source"] == str((tmp_path / "one").resolve())
    assert payload["skills"]["demo"]["origin"] == {"kind": "local"}


def test_upsert_new_source_keeps_install_time_and_bumps_update_time(tmp_path):
    registry = JsonRegistry(tmp_path / "registry.json", clock=FakeClock())
    name = SkillName.parse("demo")

    first = registry.upsert(name, tmp_path / "one")
    second = registry.upsert(name, tmp_path / "two")

    assert second.installed_at == first.installed_at
    assert second.updated_at is not None
    assert first.updated_at is not None
    assert second.updated_at > first.updated_at


def test_all_is_sorted_by_name(tmp_path):
    registry = JsonRegistry(tmp_path / "registry.json", clock=FakeClock())
    registry.upsert(SkillName.parse("zulu"), tmp_path / "z")
    registry.upsert(SkillName.parse("alpha"), tmp_path / "a")

    assert [skill.name.value for skill in registry.all()] == ["alpha", "zulu"]


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        json.dumps({"version": 99, "skills": {}}),
        json.dumps({"version": 1, "skills": []}),
        json.dumps({"version": 1, "skills": {"Bad Name": {"source": "/tmp/x"}}}),
        json.dumps({"version": 1, "skills": {"demo": []}}),
        json.dumps({"version": 1, "skills": {"demo": {}}}),
    ],
)
def test_invalid_registry_is_rejected(tmp_path, content):
    path = tmp_path / "registry.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(RegistryError):
        JsonRegistry(path).all()


def test_timestamps_are_tolerated_when_absent(tmp_path):
    path = tmp_path / "registry.json"
    path.write_text(
        json.dumps({"version": 1, "skills": {"demo": {"source": str(tmp_path)}}}),
        encoding="utf-8",
    )

    skill = JsonRegistry(path).get(SkillName.parse("demo"))

    assert skill is not None
    assert skill.installed_at is None
    assert skill.updated_at is None
    assert skill.origin == SkillOrigin.local()


def test_origin_round_trips_and_is_preserved_for_same_source(tmp_path):
    path = tmp_path / "registry.json"
    registry = JsonRegistry(path, clock=FakeClock())
    name = SkillName.parse("demo")
    origin = SkillOrigin(
        kind=SkillOriginKind.GITHUB,
        repo="owner/repo",
        path="skills/demo",
        ref="main",
        commit="a" * 40,
        url="https://github.com/owner/repo",
    )

    first = registry.upsert(name, tmp_path / "demo", origin)
    second = registry.upsert(name, tmp_path / "demo")

    assert first.origin == origin
    assert second.origin == origin
    assert second.updated_at == first.updated_at
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["skills"]["demo"]["origin"] == {
        "kind": "github",
        "repo": "owner/repo",
        "path": "skills/demo",
        "ref": "main",
        "commit": "a" * 40,
        "url": "https://github.com/owner/repo",
    }

    third = registry.upsert(name, tmp_path / "other")
    assert third.origin == SkillOrigin.local()


def test_version_1_registry_loads_and_is_upgraded_on_write(tmp_path):
    path = tmp_path / "registry.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "skills": {
                    "demo": {"source": str(tmp_path / "demo")},
                },
            }
        ),
        encoding="utf-8",
    )
    registry = JsonRegistry(path, clock=FakeClock())

    loaded = registry.get(SkillName.parse("demo"))

    assert loaded is not None
    assert loaded.origin == SkillOrigin.local()

    registry.upsert(SkillName.parse("other"), tmp_path / "other")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == 2
    assert payload["skills"]["other"]["origin"] == {"kind": "local"}


def test_invalid_origin_entries_are_rejected(tmp_path):
    path = tmp_path / "registry.json"
    origin_values = [
        "not-an-object",
        {"kind": "ftp"},
        {"kind": "github", "repo": 1},
    ]
    for origin in origin_values:
        path.write_text(
            json.dumps(
                {
                    "version": 2,
                    "skills": {"demo": {"source": "/tmp/x", "origin": origin}},
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(RegistryError):
            JsonRegistry(path).all()
