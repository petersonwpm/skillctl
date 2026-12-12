from pathlib import Path

from skillctl.adapters.filesystem_home import FileSystemSkillHome
from skillctl.application.ports import HomeEntryKind


def test_scan_missing_home_returns_empty(tmp_path):
    home = FileSystemSkillHome(tmp_path / "missing")

    assert home.scan() == []
    assert home.get("demo") is None


def test_link_and_scan(tmp_path):
    source = tmp_path / "src" / "demo"
    source.mkdir(parents=True)
    home = FileSystemSkillHome(tmp_path / "home")

    home.link("demo", source)

    assert home.path == tmp_path / "home"
    entry = home.get("demo")
    assert entry is not None
    assert entry.kind is HomeEntryKind.SYMLINK
    assert entry.target == source.resolve()
    assert entry.target_exists is True
    assert [item.name for item in home.scan()] == ["demo"]


def test_scan_classifies_entries_and_skips_hidden(tmp_path):
    home_path = tmp_path / "home"
    home_path.mkdir()
    (home_path / "real").mkdir()
    (home_path / "file").write_text("x", encoding="utf-8")
    (home_path / "broken").symlink_to(tmp_path / "missing")
    (home_path / ".hidden").mkdir()

    entries = {entry.name: entry for entry in FileSystemSkillHome(home_path).scan()}

    assert set(entries) == {"real", "file", "broken"}
    assert entries["real"].kind is HomeEntryKind.DIRECTORY
    assert entries["file"].kind is HomeEntryKind.OTHER
    assert entries["broken"].kind is HomeEntryKind.SYMLINK
    assert entries["broken"].target_exists is False


def test_relative_symlink_target_is_resolved(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    home_path = tmp_path / "home"
    home_path.mkdir()
    (home_path / "demo").symlink_to(Path("../source"))

    entry = FileSystemSkillHome(home_path).get("demo")

    assert entry is not None
    assert entry.target == source.resolve()


def test_unlink_removes_link_and_keeps_source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    home = FileSystemSkillHome(tmp_path / "home")
    home.link("demo", source)

    home.unlink("demo")

    assert home.get("demo") is None
    assert source.is_dir()
