import pytest

from skillctl.domain.errors import (
    ExternalSkillError,
    SkillConflictError,
    SkillNotFoundError,
)
from skillctl.domain.skill_name import SkillName


def test_disables_enabled_skill(install, disable, home, registry, source_skill):
    install.execute(source_skill)

    result = disable.execute("demo")

    assert result.changed is True
    assert home.get("demo") is None
    registered = registry.get(SkillName.parse("demo"))
    assert registered is not None
    assert registered.source == source_skill.resolve()


def test_disable_is_idempotent(install, disable, source_skill):
    install.execute(source_skill)
    disable.execute("demo")

    result = disable.execute("demo")

    assert result.changed is False


def test_unknown_skill_is_rejected(disable):
    with pytest.raises(SkillNotFoundError):
        disable.execute("missing")


def test_external_directory_is_rejected(disable, home):
    (home.path / "demo").mkdir(parents=True)

    with pytest.raises(ExternalSkillError):
        disable.execute("demo")


def test_regular_file_is_rejected(disable, home):
    home.path.mkdir(parents=True)
    (home.path / "demo").write_text("x", encoding="utf-8")

    with pytest.raises(SkillConflictError):
        disable.execute("demo")


def test_discovered_link_is_adopted(disable, home, registry, source_skill):
    home.link("demo", source_skill)

    result = disable.execute("demo")

    assert result.changed is True
    assert home.get("demo") is None
    registered = registry.get(SkillName.parse("demo"))
    assert registered is not None
    assert registered.source == source_skill.resolve()


def test_broken_link_can_be_disabled(disable, home, registry, tmp_path):
    home.path.mkdir(parents=True)
    (home.path / "demo").symlink_to(tmp_path / "missing")

    result = disable.execute("demo")

    assert result.changed is True
    assert home.get("demo") is None
    registered = registry.get(SkillName.parse("demo"))
    assert registered is not None
    assert registered.source == (tmp_path / "missing").resolve()


def test_enable_after_disable(install, enable, disable, home, source_skill):
    install.execute(source_skill)
    disable.execute("demo")

    enable.execute("demo")

    assert (home.path / "demo").is_symlink()
