import json

from skillctl.adapters.settings import EnvSettings
from skillctl.cli.main import run


def _settings(tmp_path):
    return EnvSettings(skill_home=tmp_path / "home", state_dir=tmp_path / "state")


def test_install_command_links_skill(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)

    code = run(["install", str(source_skill)], settings=settings)

    assert code == 0
    assert "installed: demo" in capsys.readouterr().out
    assert (settings.skill_home / "demo").is_symlink()


def test_enable_and_disable_commands(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)
    run(["install", str(source_skill)], settings=settings)

    assert run(["disable", "demo"], settings=settings) == 0
    assert not (settings.skill_home / "demo").is_symlink()
    assert "disabled: demo" in capsys.readouterr().out

    assert run(["enable", "demo"], settings=settings) == 0
    assert (settings.skill_home / "demo").is_symlink()
    assert "enabled: demo" in capsys.readouterr().out


def test_idempotent_commands_explain_the_state(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)
    run(["install", str(source_skill)], settings=settings)
    run(["disable", "demo"], settings=settings)
    capsys.readouterr()

    assert run(["disable", "demo"], settings=settings) == 0
    assert "already disabled" in capsys.readouterr().out

    assert run(["enable", "demo"], settings=settings) == 0
    capsys.readouterr()
    assert run(["enable", "demo"], settings=settings) == 0
    assert "already enabled" in capsys.readouterr().out


def test_list_json_is_machine_readable(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)
    run(["install", str(source_skill)], settings=settings)
    capsys.readouterr()

    code = run(["list", "--json"], settings=settings)

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == [
        {
            "name": "demo",
            "status": "enabled",
            "source": str(source_skill.resolve()),
            "description": "Demonstration skill.",
            "security": {
                "overall": "safe",
                "remote": "unknown",
                "local": "safe",
            },
        }
    ]


def test_list_without_tty_does_not_prompt(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)
    run(["install", str(source_skill)], settings=settings)
    capsys.readouterr()

    assert run(["list"], settings=settings) == 0

    output = capsys.readouterr().out
    assert "enabled" in output
    assert "demo" in output
    assert "Toggle" not in output


def test_list_filters(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)
    run(["install", str(source_skill)], settings=settings)
    run(["disable", "demo"], settings=settings)
    capsys.readouterr()

    assert run(["list", "--enabled"], settings=settings) == 0
    assert "No skills found." in capsys.readouterr().out

    assert run(["list", "--disabled"], settings=settings) == 0
    output = capsys.readouterr().out
    assert "demo" in output
    assert "disabled" in output


def test_list_no_color_has_no_ansi_codes(tmp_path, source_skill, capsys):
    settings = _settings(tmp_path)
    run(["install", str(source_skill)], settings=settings)
    capsys.readouterr()

    run(["list", "--no-color"], settings=settings)

    assert "\x1b[" not in capsys.readouterr().out


def test_unknown_skill_returns_error_exit_code(tmp_path, capsys):
    code = run(["enable", "missing"], settings=_settings(tmp_path))

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "not installed" in captured.err


def test_invalid_install_path_returns_error_exit_code(tmp_path, capsys):
    code = run(["install", str(tmp_path / "missing")], settings=_settings(tmp_path))

    captured = capsys.readouterr()
    assert code == 1
    assert "skillctl: error:" in captured.err
