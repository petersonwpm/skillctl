from pathlib import Path

from skillctl.adapters.local_scanner import HeuristicSkillScanner
from skillctl.application.list_skills import ListSkills
from skillctl.domain.security import RemoteAudit, SecurityLevel
from skillctl.domain.skill import SkillOrigin, SkillOriginKind, SkillStatus
from skillctl.domain.skill_name import SkillName


class FakeAuditor:
    def __init__(self, cached=None):
        self.cached_audits = dict(cached or {})
        self.cached_ids = []
        self.fetch_called = False

    def cached(self, source_id: str):
        self.cached_ids.append(source_id)
        return self.cached_audits.get(source_id)

    def fetch(self, source_id: str, *, refresh: bool = False):
        self.fetch_called = True
        raise AssertionError("list must not fetch remote audits")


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


def test_list_enriches_description_and_local_security_without_network(
    home, registry, inspector, install, source_skill
):
    install.execute(source_skill)
    auditor = FakeAuditor()
    view = ListSkills(
        home,
        registry,
        inspector,
        HeuristicSkillScanner(),
        auditor,
    ).execute()[0]

    assert view.description == "Demonstration skill."
    assert view.security is not None
    assert view.security.overall is SecurityLevel.SAFE
    assert view.security.remote is SecurityLevel.UNKNOWN
    assert view.security.local is SecurityLevel.SAFE
    assert auditor.cached_ids == []
    assert auditor.fetch_called is False


def test_list_uses_cached_remote_audit_for_registered_origin(
    home, registry, inspector, install, source_skill
):
    install.execute(source_skill)
    origin = SkillOrigin(
        kind=SkillOriginKind.GITHUB,
        repo="owner/repo",
        path="skills/demo",
    )
    registry.upsert(SkillName.parse("demo"), source_skill.resolve(), origin)
    audit = RemoteAudit(
        level=SecurityLevel.MEDIUM,
        reference="https://skills.sh/owner/repo/demo",
    )
    auditor = FakeAuditor({"owner/repo/demo": audit})

    view = ListSkills(
        home,
        registry,
        inspector,
        HeuristicSkillScanner(),
        auditor,
    ).execute()[0]

    assert auditor.cached_ids == ["owner/repo/demo"]
    assert view.security is not None
    assert view.security.overall is SecurityLevel.MEDIUM
    assert view.security.remote is SecurityLevel.MEDIUM
    assert view.security.local is SecurityLevel.SAFE


def test_list_inferred_origin_uses_cached_remote_audit(
    home, registry, inspector, source_skill
):
    external = home.path / "demo"
    external.parent.mkdir(parents=True)
    external.mkdir()
    (external / "SKILL.md").write_text(
        "---\nname: demo\ndescription: External.\n---\n", encoding="utf-8"
    )

    class Origins:
        def get(self, name):
            if name != "demo":
                return None
            return SkillOrigin(
                kind=SkillOriginKind.GITHUB,
                repo="owner/repo",
                path="skills/demo",
            )

    auditor = FakeAuditor(
        {
            "owner/repo/demo": RemoteAudit(
                level=SecurityLevel.HIGH,
                reference="https://skills.sh/owner/repo/demo",
            )
        }
    )
    view = ListSkills(
        home,
        registry,
        inspector,
        HeuristicSkillScanner(),
        auditor,
        Origins(),
    ).execute()[0]

    assert view.status is SkillStatus.EXTERNAL
    assert view.description == "External."
    assert view.security is not None
    assert view.security.overall is SecurityLevel.HIGH
    assert view.security.remote is SecurityLevel.HIGH
