from pathlib import Path

from skillctl.domain.skill import SkillStatus


def _make_skill(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
    return path


def test_empty_home_and_registry_list_nothing(list_skills):
    assert list_skills.execute() == []


def test_enabled_and_disabled_states(install, disable, list_skills, source_skill):
    install.execute(source_skill)

    views = list_skills.execute()

    assert [(view.name, view.status) for view in views] == [
        ("demo", SkillStatus.ENABLED)
    ]

    disable.execute("demo")
    views = list_skills.execute()

    assert views[0].status is SkillStatus.DISABLED
    assert views[0].source == source_skill.resolve()


def test_classifies_unmanaged_entries(list_skills, home, tmp_path):
    home.path.mkdir(parents=True)
    (home.path / "external").mkdir()
    (home.path / "broken").symlink_to(tmp_path / "missing")
    (home.path / "loose-file").write_text("x", encoding="utf-8")

    views = {view.name: view for view in list_skills.execute()}

    assert views["external"].status is SkillStatus.EXTERNAL
    assert views["external"].source == home.path / "external"
    assert views["broken"].status is SkillStatus.BROKEN
    assert views["broken"].source == (tmp_path / "missing").resolve()
    assert views["loose-file"].status is SkillStatus.OTHER


def test_discovered_valid_link_is_enabled(list_skills, home, source_skill):
    home.link("demo", source_skill)

    views = list_skills.execute()

    assert views[0].status is SkillStatus.ENABLED


def test_conflicting_link_is_reported(
    install, list_skills, home, tmp_path, source_skill
):
    install.execute(source_skill)
    other = _make_skill(tmp_path / "other", "demo")
    home.unlink("demo")
    home.link("demo", other)

    views = list_skills.execute()

    assert views[0].status is SkillStatus.CONFLICT


def test_real_directory_conflicts_with_registration(
    install, list_skills, home, source_skill
):
    install.execute(source_skill)
    home.unlink("demo")
    (home.path / "demo").mkdir()

    views = list_skills.execute()

    assert views[0].status is SkillStatus.CONFLICT


def test_invalid_symlink_name_is_unsupported(list_skills, home, source_skill):
    home.link("Invalid.Name", source_skill)

    views = list_skills.execute()

    assert views[0].status is SkillStatus.OTHER


def test_listing_is_sorted_by_name(install, list_skills, tmp_path, source_skill):
    install.execute(source_skill)
    install.execute(_make_skill(tmp_path / "z", "zulu"))

    views = list_skills.execute()

    assert [view.name for view in views] == ["demo", "zulu"]
