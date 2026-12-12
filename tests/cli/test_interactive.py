import io
from pathlib import Path

from skillctl.cli.interactive import ToggleSession


def _session(list_skills, enable, disable, inputs):
    values = iter(inputs)
    output = io.StringIO()
    session = ToggleSession(
        list_skills,
        enable,
        disable,
        input_fn=lambda: next(values),
        output=output,
    )
    return session, output


def _make_skill(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
    return path


def test_enables_disabled_skill(
    install, enable, disable, list_skills, home, source_skill
):
    install.execute(source_skill)
    disable.execute("demo")
    session, output = _session(list_skills, enable, disable, ["1", ""])

    session.run()

    assert (home.path / "demo").is_symlink()
    assert "enabled demo" in output.getvalue()
    assert "Toggle" in output.getvalue()


def test_disables_enabled_skill(
    install, enable, disable, list_skills, home, source_skill
):
    install.execute(source_skill)
    session, output = _session(list_skills, enable, disable, ["1", ""])

    session.run()

    assert home.get("demo") is None
    assert "disabled demo" in output.getvalue()


def test_external_entry_is_not_toggled(enable, disable, list_skills, home):
    (home.path / "external").mkdir(parents=True)
    session, output = _session(list_skills, enable, disable, ["1", ""])

    session.run()

    assert (home.path / "external").is_dir()
    assert "not managed" in output.getvalue()


def test_invalid_tokens_are_reported(enable, disable, list_skills, home):
    (home.path / "external").mkdir(parents=True)
    session, output = _session(
        list_skills,
        enable,
        disable,
        ["abc", "99", ""],
    )

    session.run()

    text = output.getvalue()
    assert "not a number" in text
    assert "no skill number 99" in text


def test_conflict_is_reported(
    install, enable, disable, list_skills, home, tmp_path, source_skill
):
    install.execute(source_skill)
    other = _make_skill(tmp_path / "other", "demo")
    home.unlink("demo")
    home.link("demo", other)
    session, output = _session(list_skills, enable, disable, ["1", ""])

    session.run()

    assert "conflicting entry" in output.getvalue()


def test_broken_link_can_be_disabled(enable, disable, list_skills, home, tmp_path):
    home.path.mkdir(parents=True)
    (home.path / "demo").symlink_to(tmp_path / "missing")
    session, output = _session(list_skills, enable, disable, ["1", ""])

    session.run()

    assert home.get("demo") is None
    assert "disabled broken link" in output.getvalue()


def test_eof_exits_cleanly(enable, disable, list_skills, home):
    (home.path / "external").mkdir(parents=True)

    def raise_eof() -> str:
        raise EOFError

    session = ToggleSession(
        list_skills,
        enable,
        disable,
        input_fn=raise_eof,
        output=io.StringIO(),
    )

    session.run()


def test_keyboard_interrupt_exits_cleanly(enable, disable, list_skills, home):
    (home.path / "external").mkdir(parents=True)

    def raise_interrupt() -> str:
        raise KeyboardInterrupt

    session = ToggleSession(
        list_skills,
        enable,
        disable,
        input_fn=raise_interrupt,
        output=io.StringIO(),
    )

    session.run()
