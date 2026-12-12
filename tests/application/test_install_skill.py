from pathlib import Path

import pytest

from skillctl.domain.errors import (
    ExternalSkillError,
    InvalidSkillError,
    SkillConflictError,
)
from skillctl.domain.skill_name import SkillName


def _make_skill(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
    return path


def test_installs_new_skill(install, home, registry, source_skill):
    result = install.execute(source_skill)

    assert result.created is True
    assert result.skill.name == SkillName.parse("demo")
    assert result.skill.source == source_skill.resolve()
    entry = home.get("demo")
    assert entry is not None
    assert entry.target == source_skill.resolve()
    registered = registry.get(SkillName.parse("demo"))
    assert registered is not None
    assert registered.source == source_skill.resolve()


def test_install_is_idempotent(install, home, source_skill):
    install.execute(source_skill)

    result = install.execute(source_skill)

    assert result.created is False
    assert (home.path / "demo").is_symlink()


def test_custom_name_is_used_for_link_and_registry(install, home, source_skill):
    result = install.execute(source_skill, name="custom")

    assert result.skill.name.value == "custom"
    assert (home.path / "custom").is_symlink()
    assert home.get("demo") is None


def test_conflicting_source_requires_force(install, registry, tmp_path, source_skill):
    install.execute(source_skill)
    other = _make_skill(tmp_path / "other", "demo")

    with pytest.raises(SkillConflictError):
        install.execute(other)

    result = install.execute(other, force=True)

    assert result.created is True
    registered = registry.get(SkillName.parse("demo"))
    assert registered is not None
    assert registered.source == other.resolve()


def test_existing_external_directory_is_never_replaced(install, home, source_skill):
    (home.path / "demo").mkdir(parents=True)

    with pytest.raises(ExternalSkillError):
        install.execute(source_skill, force=True)


def test_existing_regular_file_is_rejected(install, home, source_skill):
    home.path.mkdir(parents=True)
    (home.path / "demo").write_text("x", encoding="utf-8")

    with pytest.raises(SkillConflictError):
        install.execute(source_skill, force=True)


def test_rejects_invalid_source(install, tmp_path):
    with pytest.raises(InvalidSkillError):
        install.execute(tmp_path / "missing")


def test_reinstalls_disabled_skill(install, disable, source_skill):
    install.execute(source_skill)
    disable.execute("demo")

    result = install.execute(source_skill)

    assert result.created is True
