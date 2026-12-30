import pytest

from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.domain.errors import InvalidSkillError


def test_reads_name_from_frontmatter(tmp_path):
    source = tmp_path / "folder-name"
    source.mkdir()
    (source / "SKILL.md").write_text(
        "---\nname: from-frontmatter\ndescription: Demo.\n---\n\n# Demo\n",
        encoding="utf-8",
    )

    result = MarkdownSkillSourceInspector().inspect(source)

    assert result.name.value == "from-frontmatter"
    assert result.path == source.resolve()


def test_accepts_quoted_name(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(
        '---\nname: "quoted-name"\n---\n', encoding="utf-8"
    )

    result = MarkdownSkillSourceInspector().inspect(source)

    assert result.name.value == "quoted-name"


def test_falls_back_to_directory_name_without_frontmatter(tmp_path):
    source = tmp_path / "fallback"
    source.mkdir()
    (source / "SKILL.md").write_text("# no frontmatter\n", encoding="utf-8")

    result = MarkdownSkillSourceInspector().inspect(source)

    assert result.name.value == "fallback"


def test_ignores_indented_metadata_name(tmp_path):
    source = tmp_path / "fallback"
    source.mkdir()
    (source / "SKILL.md").write_text(
        "---\ndescription: Demo.\nmetadata:\n  name: nested\n---\n",
        encoding="utf-8",
    )

    result = MarkdownSkillSourceInspector().inspect(source)

    assert result.name.value == "fallback"


def test_resolves_symlinked_source(tmp_path):
    real = tmp_path / "real" / "demo"
    real.mkdir(parents=True)
    (real / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
    link = tmp_path / "link"
    link.symlink_to(real)

    result = MarkdownSkillSourceInspector().inspect(link)

    assert result.path == real.resolve()
    assert result.name.value == "demo"


def test_rejects_missing_source(tmp_path):
    with pytest.raises(InvalidSkillError, match="does not exist"):
        MarkdownSkillSourceInspector().inspect(tmp_path / "missing")


def test_rejects_regular_file(tmp_path):
    source = tmp_path / "file"
    source.write_text("x", encoding="utf-8")

    with pytest.raises(InvalidSkillError, match="not a directory"):
        MarkdownSkillSourceInspector().inspect(source)


def test_rejects_directory_without_manifest(tmp_path):
    source = tmp_path / "empty"
    source.mkdir()

    with pytest.raises(InvalidSkillError, match="no SKILL.md"):
        MarkdownSkillSourceInspector().inspect(source)


def test_rejects_invalid_frontmatter_name(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text("---\nname: Bad Name\n---\n", encoding="utf-8")

    with pytest.raises(InvalidSkillError, match="invalid skill name"):
        MarkdownSkillSourceInspector().inspect(source)


def test_reads_full_metadata_from_frontmatter(tmp_path):
    source = tmp_path / "demo"
    source.mkdir()
    (source / "SKILL.md").write_text(
        "---\n"
        "name: demo\n"
        "description: Demo skill.\n"
        "license: Apache-2.0\n"
        "compatibility: Python 3.12\n"
        "allowed-tools: Bash Read\n"
        "metadata:\n"
        "  author: alice\n"
        "---\n"
        "# Demo\n",
        encoding="utf-8",
    )

    result = MarkdownSkillSourceInspector().inspect(source)

    assert result.metadata.description == "Demo skill."
    assert result.metadata.license == "Apache-2.0"
    assert result.metadata.compatibility == "Python 3.12"
    assert result.metadata.allowed_tools == ("Bash", "Read")
    assert dict(result.metadata.metadata) == {"author": "alice"}
