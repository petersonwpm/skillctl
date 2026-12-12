import pytest

from skillctl.adapters.settings import EnvSettings


def test_defaults_use_home_and_xdg(tmp_path):
    settings = EnvSettings.from_env(
        {"HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "xdg")}
    )

    assert settings.skill_home == tmp_path / ".agents" / "skills"
    assert settings.state_dir == tmp_path / "xdg" / "skillctl"


def test_state_defaults_without_xdg(tmp_path):
    settings = EnvSettings.from_env({"HOME": str(tmp_path)})

    assert settings.state_dir == tmp_path / ".local" / "state" / "skillctl"


def test_explicit_overrides_win(tmp_path):
    settings = EnvSettings.from_env(
        {
            "HOME": str(tmp_path),
            "SKILL_HOME": str(tmp_path / "skills"),
            "SKILLCTL_STATE_DIR": str(tmp_path / "state"),
        }
    )

    assert settings.skill_home == (tmp_path / "skills").resolve()
    assert settings.state_dir == (tmp_path / "state").resolve()


def test_relative_paths_resolve_from_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    settings = EnvSettings.from_env({"HOME": str(tmp_path), "SKILL_HOME": "custom"})

    assert settings.skill_home == (tmp_path / "custom").resolve()


@pytest.mark.parametrize("key", ["SKILL_HOME", "SKILLCTL_STATE_DIR", "XDG_STATE_HOME"])
def test_blank_values_are_ignored(tmp_path, key):
    settings = EnvSettings.from_env({"HOME": str(tmp_path), key: "   "})

    assert settings.skill_home == tmp_path / ".agents" / "skills"
    assert settings.state_dir == tmp_path / ".local" / "state" / "skillctl"
