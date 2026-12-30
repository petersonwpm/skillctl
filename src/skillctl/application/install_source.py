"""Install skills from local paths, GitHub repositories or skills.sh."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from skillctl.application.install_skill import InstallSkill
from skillctl.application.ports import (
    HomeEntryKind,
    Registry,
    RemoteSkillCandidate,
    RemoteSkillFetcher,
    ResolvedRemoteSource,
    SkillHome,
    SkillPreviewer,
    SourceInspector,
    SourceStore,
)
from skillctl.application.resolve import match_candidate
from skillctl.application.security_service import SecurityService
from skillctl.domain.errors import (
    AmbiguousSkillError,
    ExternalSkillError,
    InvalidSourceError,
    RemoteSourceError,
    RiskySkillError,
    SkillConflictError,
)
from skillctl.domain.security import SecurityLevel, SecurityReport
from skillctl.domain.skill import (
    Skill,
    SkillDetails,
    SkillOrigin,
    SkillOriginKind,
)
from skillctl.domain.skill_name import SkillName
from skillctl.domain.source_ref import (
    GitHubRef,
    SkillsShRef,
    parse_remote_source,
)

SelectionFn = Callable[[Sequence[RemoteSkillCandidate]], Sequence[RemoteSkillCandidate]]
ConfirmFn = Callable[[SecurityReport], bool]


@dataclass(frozen=True, slots=True)
class SourceInstallResult:
    """Outcome of installing or previewing one skill source."""

    skill: Skill
    origin: SkillOrigin
    security: SecurityReport
    created: bool
    preview: bool
    details: SkillDetails | None = None


class InstallSource:
    """Dispatch local installs, remote installs and previews."""

    _home: SkillHome
    _registry: Registry
    _inspector: SourceInspector
    _previewer: SkillPreviewer
    _install_skill: InstallSkill
    _store: SourceStore
    _fetcher: RemoteSkillFetcher | None
    _security: SecurityService

    def __init__(
        self,
        home: SkillHome,
        registry: Registry,
        inspector: SourceInspector,
        previewer: SkillPreviewer,
        install_skill: InstallSkill,
        store: SourceStore,
        fetcher: RemoteSkillFetcher | None,
        security: SecurityService,
    ) -> None:
        self._home = home
        self._registry = registry
        self._inspector = inspector
        self._previewer = previewer
        self._install_skill = install_skill
        self._store = store
        self._fetcher = fetcher
        self._security = security

    def execute(
        self,
        source: str,
        *,
        name: str | None = None,
        force: bool = False,
        skill: str | None = None,
        all_skills: bool = False,
        preview: bool = False,
        allow_risky: bool = False,
        enable_audit: bool = True,
        chooser: SelectionFn | None = None,
        confirm: ConfirmFn | None = None,
    ) -> list[SourceInstallResult]:
        candidate_path = Path(source).expanduser()
        if candidate_path.exists() or source.startswith(("/", "./", "../", "~")):
            return self._install_local(
                candidate_path,
                name=name,
                force=force,
                preview=preview,
                allow_risky=allow_risky,
                confirm=confirm,
            )
        try:
            remote = parse_remote_source(source)
        except InvalidSourceError:
            if _is_explicit_remote(source):
                raise
            return self._install_local(
                candidate_path,
                name=name,
                force=force,
                preview=preview,
                allow_risky=allow_risky,
                confirm=confirm,
            )
        if self._fetcher is None:
            raise RemoteSourceError("remote sources are not enabled")
        github_ref, kind, skills_sh_id, default_selector, url = _remote_parts(remote)
        resolved = self._fetcher.resolve(github_ref)
        chosen = self._choose(
            resolved.candidates,
            skill=skill,
            default_selector=default_selector,
            all_skills=all_skills,
            chooser=chooser,
            source_label=source,
        )
        if name is not None and len(chosen) != 1:
            raise InvalidSourceError("--name can only be used with a single skill")
        results: list[SourceInstallResult] = []
        for candidate in chosen:
            results.append(
                self._install_remote_candidate(
                    resolved,
                    candidate,
                    kind=kind,
                    skills_sh_id=skills_sh_id,
                    url=url,
                    name=name,
                    force=force,
                    preview=preview,
                    allow_risky=allow_risky,
                    enable_audit=enable_audit,
                    confirm=confirm,
                )
            )
        return results

    def _install_local(
        self,
        path: Path,
        *,
        name: str | None,
        force: bool,
        preview: bool,
        allow_risky: bool,
        confirm: ConfirmFn | None,
    ) -> list[SourceInstallResult]:
        origin = SkillOrigin.local()
        if preview:
            document = self._previewer.read(path)
            security = self._security.evaluate(
                name=str(document.source.name),
                path=document.source.path,
                origin=origin,
                enable_remote=False,
            )
            details = SkillDetails(
                name=str(document.source.name),
                status=None,
                source=document.source,
                origin=origin,
                body=document.body,
                files=document.files,
                security=security,
            )
            return [
                SourceInstallResult(
                    skill=Skill(document.source.name, document.source.path),
                    origin=origin,
                    security=security,
                    created=False,
                    preview=True,
                    details=details,
                )
            ]
        inspected = self._inspector.inspect(path)
        chosen_name = SkillName.parse(name) if name is not None else inspected.name
        security = self._security.evaluate(
            name=chosen_name.value,
            path=inspected.path,
            origin=origin,
            enable_remote=False,
        )
        self._check_risk(security, allow_risky=allow_risky, confirm=confirm)
        result = self._install_skill.execute(
            inspected.path,
            name=name,
            force=force,
            origin=origin,
        )
        return [
            SourceInstallResult(
                skill=result.skill,
                origin=origin,
                security=security,
                created=result.created,
                preview=False,
            )
        ]

    def _choose(
        self,
        candidates: Sequence[RemoteSkillCandidate],
        *,
        skill: str | None,
        default_selector: str | None,
        all_skills: bool,
        chooser: SelectionFn | None,
        source_label: str,
    ) -> list[RemoteSkillCandidate]:
        if all_skills:
            if skill is not None:
                raise InvalidSourceError("--skill and --all are mutually exclusive")
            return list(candidates)
        selector = skill or default_selector
        if selector is not None:
            matched = match_candidate(candidates, selector)
            if matched is not None:
                return [matched]
            if skill is None and len(candidates) == 1:
                return [candidates[0]]
            available = ", ".join(candidate.id for candidate in candidates)
            raise RemoteSourceError(
                f"skill {selector!r} not found in {source_label}; "
                + f"available: {available}"
            )
        if len(candidates) == 1:
            return [candidates[0]]
        if chooser is not None:
            selected = list(chooser(candidates))
            if not selected:
                raise InvalidSourceError("no skill selected")
            valid = {candidate.path for candidate in candidates}
            for candidate in selected:
                if candidate.path not in valid:
                    raise InvalidSourceError(f"unknown skill selection: {candidate.id}")
            return selected
        ids = [candidate.id for candidate in candidates]
        raise AmbiguousSkillError(
            f"{source_label} has multiple skills; use --skill to choose one "
            + f"or --all to install all: {', '.join(ids)}",
            ids,
        )

    def _install_remote_candidate(
        self,
        resolved: ResolvedRemoteSource,
        candidate: RemoteSkillCandidate,
        *,
        kind: SkillOriginKind,
        skills_sh_id: str | None,
        url: str | None,
        name: str | None,
        force: bool,
        preview: bool,
        allow_risky: bool,
        enable_audit: bool,
        confirm: ConfirmFn | None,
    ) -> SourceInstallResult:
        if self._fetcher is None:
            raise RemoteSourceError("remote sources are not enabled")
        staging: Path | None = self._store.create_staging()
        try:
            origin = self._fetcher.fetch(resolved, candidate, staging)
            if kind is SkillOriginKind.SKILLS_SH:
                origin = replace(
                    origin,
                    kind=kind,
                    skills_sh_id=skills_sh_id,
                    url=url,
                )
            inspected = self._inspector.inspect(staging)
            chosen_name = SkillName.parse(name) if name is not None else inspected.name
            final_path = self._store.target(chosen_name)
            security = self._security.evaluate(
                name=chosen_name.value,
                path=staging,
                origin=origin,
                enable_remote=enable_audit,
            )
            if preview:
                document = self._previewer.read(staging)
                display_source = replace(document.source, path=final_path)
                details = SkillDetails(
                    name=str(chosen_name),
                    status=None,
                    source=display_source,
                    origin=origin,
                    body=document.body,
                    files=document.files,
                    security=security,
                )
                return SourceInstallResult(
                    skill=Skill(chosen_name, final_path),
                    origin=origin,
                    security=security,
                    created=False,
                    preview=True,
                    details=details,
                )
            self._check_risk(security, allow_risky=allow_risky, confirm=confirm)
            replacing = self._preflight(chosen_name, final_path, origin, force)
            committed = self._store.commit(chosen_name, staging)
            staging = None
            installed = self._install_skill.execute(
                committed,
                name=chosen_name.value,
                force=force,
                origin=origin,
            )
            return SourceInstallResult(
                skill=installed.skill,
                origin=origin,
                security=security,
                created=installed.created or replacing,
                preview=False,
            )
        finally:
            if staging is not None:
                self._store.discard(staging)

    def _check_risk(
        self,
        report: SecurityReport,
        *,
        allow_risky: bool,
        confirm: ConfirmFn | None,
    ) -> None:
        level = report.overall
        if level in {
            SecurityLevel.SAFE,
            SecurityLevel.LOW,
            SecurityLevel.UNKNOWN,
            SecurityLevel.PENDING,
        }:
            return
        if allow_risky:
            return
        if level is SecurityLevel.CRITICAL:
            raise RiskySkillError(_risk_message(level, report), report)
        if confirm is not None:
            if confirm(report):
                return
            raise RiskySkillError(
                f"installation cancelled because the skill is rated {level.value}",
                report,
            )
        raise RiskySkillError(_risk_message(level, report), report)

    def _preflight(
        self,
        name: SkillName,
        final_path: Path,
        origin: SkillOrigin,
        force: bool,
    ) -> bool:
        registered = self._registry.get(name)
        if registered is not None:
            same_source = registered.source == final_path
            same_origin = _same_origin(registered.origin, origin)
            if (not same_source or not same_origin) and not force:
                raise SkillConflictError(
                    f"{name} is already installed from "
                    + f"{registered.origin.describe()} ({registered.source}); "
                    + "rerun with --force to replace it"
                )
        entry = self._home.get(name.value)
        if entry is not None:
            if entry.kind is HomeEntryKind.DIRECTORY:
                raise ExternalSkillError(
                    f"{name} already exists as an external directory in "
                    + f"{entry.path}; choose another name or remove it manually"
                )
            if entry.kind is HomeEntryKind.OTHER:
                raise SkillConflictError(
                    f"{entry.path} already exists and is not a skill link; "
                    + "remove it first"
                )
            if entry.target != final_path and not force:
                raise SkillConflictError(
                    f"{name} is already linked to {entry.target}; "
                    + "rerun with --force to replace it"
                )
        return final_path.exists() or final_path.is_symlink()


def _remote_parts(
    remote: GitHubRef | SkillsShRef,
) -> tuple[GitHubRef, SkillOriginKind, str | None, str | None, str | None]:
    if isinstance(remote, SkillsShRef):
        return (
            GitHubRef(repo=remote.repo),
            SkillOriginKind.SKILLS_SH,
            remote.id,
            remote.slug,
            f"https://skills.sh/{remote.id}",
        )
    return remote, SkillOriginKind.GITHUB, None, None, None


def _is_explicit_remote(source: str) -> bool:
    return (
        source.strip()
        .casefold()
        .startswith(("github:", "skills.sh:", "http://", "https://"))
    )


def _same_origin(left: SkillOrigin, right: SkillOrigin) -> bool:
    return (
        left.kind is right.kind
        and left.repo == right.repo
        and left.path == right.path
        and left.skills_sh_id == right.skills_sh_id
    )


def _risk_message(level: SecurityLevel, report: SecurityReport) -> str:
    return (
        f"skill security level is {level.value} "
        + f"(remote: {report.remote.value}, local: {report.local.value}); "
        + "rerun with --allow-risky to install anyway"
    )
