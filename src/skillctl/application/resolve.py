"""Resolve command targets to local skill directories and origins."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from skillctl.application.ports import (
    HomeEntryKind,
    OriginLookup,
    Registry,
    RemoteSkillCandidate,
    RemoteSkillFetcher,
    SkillHome,
)
from skillctl.domain.errors import (
    AmbiguousSkillError,
    InvalidSkillNameError,
    InvalidSourceError,
    RemoteSourceError,
    SkillNotFoundError,
)
from skillctl.domain.skill import (
    SkillOrigin,
    SkillOriginKind,
    SkillStatus,
)
from skillctl.domain.skill_name import SkillName
from skillctl.domain.source_ref import (
    GitHubRef,
    SkillsShRef,
    parse_remote_source,
)


@dataclass(frozen=True, slots=True)
class ResolvedSkill:
    """A concrete skill directory ready for inspection."""

    path: Path
    origin: SkillOrigin
    status: SkillStatus | None
    hint: str | None = None


class SkillTargetResolver:
    """Resolve installed names, local paths and remote sources."""

    _home: SkillHome
    _registry: Registry
    _fetcher: RemoteSkillFetcher | None
    _origins: OriginLookup | None

    def __init__(
        self,
        home: SkillHome,
        registry: Registry,
        fetcher: RemoteSkillFetcher | None = None,
        origins: OriginLookup | None = None,
    ) -> None:
        self._home = home
        self._registry = registry
        self._fetcher = fetcher
        self._origins = origins

    @contextmanager
    def open(
        self,
        target: str,
        *,
        skill: str | None = None,
        installed_first: bool = True,
    ) -> Generator[ResolvedSkill]:
        if installed_first:
            installed = self._installed(target)
            if installed is not None:
                yield installed
                return
        candidate = Path(target).expanduser()
        if candidate.exists() or target.startswith(("/", "./", "../", "~")):
            yield ResolvedSkill(
                path=candidate,
                origin=SkillOrigin.local(),
                status=None,
            )
            return
        try:
            remote = parse_remote_source(target)
        except InvalidSourceError:
            if "/" in target or target.casefold().startswith(
                ("github:", "skills.sh:", "http://", "https://")
            ):
                raise
            raise SkillNotFoundError(f"{target} is not installed") from None
        if self._fetcher is None:
            raise RemoteSourceError("remote sources are not enabled")
        github_ref, kind, skills_sh_id, default_selector, url = _to_github(remote)
        resolved = self._fetcher.resolve(github_ref)
        selected = choose_candidate(
            resolved.candidates,
            selector=skill or default_selector,
            allow_single_fallback=skill is None,
            fallback_message=(
                f"{target} has multiple skills; use --skill to choose one"
            ),
        )
        temporary = Path(tempfile.mkdtemp(prefix="skillctl-remote-"))
        destination = temporary / "skill"
        destination.mkdir()
        try:
            origin = self._fetcher.fetch(resolved, selected, destination)
            if kind is SkillOriginKind.SKILLS_SH:
                origin = replace(
                    origin,
                    kind=SkillOriginKind.SKILLS_SH,
                    skills_sh_id=skills_sh_id,
                    url=url,
                )
            yield ResolvedSkill(
                path=destination,
                origin=origin,
                status=None,
                hint=selected.name,
            )
        finally:
            shutil.rmtree(temporary, ignore_errors=True)

    def _installed(self, raw: str) -> ResolvedSkill | None:
        try:
            name = SkillName.parse(raw)
        except InvalidSkillNameError:
            return None
        registered = self._registry.get(name)
        entry = self._home.get(name.value)
        if registered is None and entry is None:
            return None
        if registered is not None:
            origin = registered.origin
        elif self._origins is not None:
            origin = self._origins.get(name.value) or SkillOrigin.local()
        else:
            origin = SkillOrigin.local()
        if entry is None:
            assert registered is not None
            return ResolvedSkill(
                path=registered.source,
                origin=origin,
                status=SkillStatus.DISABLED,
            )
        if entry.kind is HomeEntryKind.DIRECTORY:
            status = (
                SkillStatus.EXTERNAL if registered is None else SkillStatus.CONFLICT
            )
            return ResolvedSkill(path=entry.path, origin=origin, status=status)
        if entry.kind is HomeEntryKind.OTHER:
            return ResolvedSkill(
                path=entry.path, origin=origin, status=SkillStatus.OTHER
            )
        target_path = entry.target
        if target_path is None:
            raise SkillNotFoundError(f"{name} has a link with an unknown target")
        if not entry.target_exists:
            status = SkillStatus.BROKEN
        elif registered is None or registered.source == target_path:
            status = SkillStatus.ENABLED
        else:
            status = SkillStatus.CONFLICT
        return ResolvedSkill(path=target_path, origin=origin, status=status)


def choose_candidate(
    candidates: Sequence[RemoteSkillCandidate],
    *,
    selector: str | None,
    allow_single_fallback: bool,
    fallback_message: str | None = None,
) -> RemoteSkillCandidate:
    """Pick one candidate by explicit selector or sole-candidate fallback."""
    if selector:
        matched = match_candidate(candidates, selector)
        if matched is not None:
            return matched
        if allow_single_fallback and len(candidates) == 1:
            return candidates[0]
        available = ", ".join(candidate.id for candidate in candidates)
        raise RemoteSourceError(
            f"skill {selector!r} not found in source; available: {available}"
        )
    if len(candidates) == 1:
        return candidates[0]
    ids = [candidate.id for candidate in candidates]
    message = (
        fallback_message or "source has multiple skills; use --skill to choose one"
    )
    raise AmbiguousSkillError(f"{message}: {', '.join(ids)}", ids)


def match_candidate(
    candidates: Sequence[RemoteSkillCandidate],
    selector: str,
) -> RemoteSkillCandidate | None:
    """Match a selector against candidate path, basename or id."""
    wanted = selector.strip().strip("/").casefold()
    exact = [
        candidate
        for candidate in candidates
        if wanted in {candidate.path.casefold(), candidate.id.casefold()}
    ]
    if len(exact) == 1:
        return exact[0]
    by_name = [
        candidate for candidate in candidates if candidate.name.casefold() == wanted
    ]
    if len(by_name) == 1:
        return by_name[0]
    if len(exact) == 0 and len(by_name) > 1:
        available = ", ".join(candidate.id for candidate in candidates)
        raise RemoteSourceError(
            f"skill {selector!r} is ambiguous; available: {available}"
        )
    return None


def matching_candidates(
    candidates: Sequence[RemoteSkillCandidate],
    selector: str,
) -> list[RemoteSkillCandidate]:
    """Return all candidates matching a selector."""
    wanted = selector.strip().strip("/").casefold()
    return [
        candidate
        for candidate in candidates
        if wanted
        in {
            candidate.path.casefold(),
            candidate.name.casefold(),
            candidate.id.casefold(),
        }
    ]


def _to_github(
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
