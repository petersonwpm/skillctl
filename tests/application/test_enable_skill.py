import shutil
from pathlib import Path

import pytest

from skillctl.domain.errors import (
    ExternalSkillError,
    InvalidSkillError,
    SkillConflictError,
    SkillNotFoundError,
)
from skillctl.domain.skill_name import SkillName


def _make_skill(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
    return path


def test_enables_disabled_skill(install, enable, disable, home, source_skill):
    install.execute(source_skill)
    disable.execute("demo")

    result = enable.execute("demo")

    assert result.changed is True
    assert (home.path / "demo").is_symlink()


def test_enable_is_idempotent(install, enable, source_skill):
    install.execute(source_skill)

    result = enable.execute("demo")

    assert result.changed is False


def test_unknown_skill_is_rejected(enable):
    with pytest.raises(SkillNotFoundError):
        enable.execute("missing")


def test_external_directory_is_rejected(enable, home):
    (home.path / "demo").mkdir(parents=True)

    with pytest.raises(ExternalSkillError):
        enable.execute("demo")


def test_broken_link_is_rejected(enable, home, tmp_path):
    home.path.mkdir(parents=True)
    (home.path / "demo").symlink_to(tmp_path / "missing")

    with pytest.raises(InvalidSkillError, match="broken link"):
        enable.execute("demo")


def test_registered_source_that_disappeared_is_rejected(
    install, enable, disable, source_skill
):
    install.execute(source_skill)
    disable.execute("demo")
    shutil.rmtree(source_skill)

    with pytest.raises(InvalidSkillError):
        enable.execute("demo")


def test_discovered_link_is_adopted(enable, home, registry, source_skill):
    home.link("demo", source_skill)

    result = enable.execute("demo")

    assert result.changed is False
    registered = registry.get(SkillName.parse("demo"))
    assert registered is not None
    assert registered.source == source_skill.resolve()


def test_link_to_a_different_source_is_a_conflict(
    install, enable, home, tmp_path, source_skill
):
    install.execute(source_skill)
    other = _make_skill(tmp_path / "other", "demo")
    home.unlink("demo")
    home.link("demo", other)

    with pytest.raises(SkillConflictError):
        enable.execute("demo")
