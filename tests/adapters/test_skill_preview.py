from skillctl.adapters.skill_preview import MarkdownSkillPreviewer


def test_preview_reads_metadata_body_and_files(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    (root / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Demo.\n---\n\n# Demo\n\nHello.\n",
        encoding="utf-8",
    )
    (root / "scripts").mkdir()
    (root / "scripts" / "run.sh").write_text("echo hi\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("ignored\n", encoding="utf-8")
    (root / "link").symlink_to("/etc/passwd")

    document = MarkdownSkillPreviewer().read(root)

    assert document.source.name.value == "demo"
    assert document.source.metadata.description == "Demo."
    assert document.body == "# Demo\n\nHello.\n"
    assert [entry.path for entry in document.files] == [
        "SKILL.md",
        "link",
        "scripts/run.sh",
    ]
    by_path = {entry.path: entry for entry in document.files}
    assert by_path["link"].is_symlink is True
    assert by_path["scripts/run.sh"].size > 0
