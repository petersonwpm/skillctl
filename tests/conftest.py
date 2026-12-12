import pytest

from skillctl.adapters.filesystem_home import FileSystemSkillHome
from skillctl.adapters.json_registry import JsonRegistry
from skillctl.adapters.settings import EnvSettings
from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.application.disable_skill import DisableSkill
from skillctl.application.enable_skill import EnableSkill
from skillctl.application.install_skill import InstallSkill
from skillctl.application.list_skills import ListSkills


@pytest.fixture
def env(tmp_path):
    return EnvSettings(skill_home=tmp_path / "home", state_dir=tmp_path / "state")


@pytest.fixture
def source_skill(tmp_path):
    path = tmp_path / "sources" / "demo"
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Demonstration skill.\n---\n\n# demo\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def home(env):
    return FileSystemSkillHome(env.skill_home)


@pytest.fixture
def registry(env):
    return JsonRegistry(env.state_dir / "registry.json")


@pytest.fixture
def inspector():
    return MarkdownSkillSourceInspector()


@pytest.fixture
def install(home, registry, inspector):
    return InstallSkill(home, registry, inspector)


@pytest.fixture
def enable(home, registry, inspector):
    return EnableSkill(home, registry, inspector)


@pytest.fixture
def disable(home, registry):
    return DisableSkill(home, registry)


@pytest.fixture
def list_skills(home, registry):
    return ListSkills(home, registry)
