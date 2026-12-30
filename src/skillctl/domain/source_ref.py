"""Parsing of remote skill source specifications."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from skillctl.domain.errors import InvalidSourceError, UnsupportedSourceError

_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
_GITHUB_HOSTS = {"github.com", "www.github.com"}
_SKILLS_SH_HOSTS = {"skills.sh", "www.skills.sh"}


@dataclass(frozen=True, slots=True)
class GitHubRef:
    """A GitHub repository and optional skill subpath/ref."""

    repo: str
    path: str | None = None
    ref: str | None = None


@dataclass(frozen=True, slots=True)
class SkillsShRef:
    """A GitHub-backed skill identifier from skills.sh."""

    id: str
    repo: str
    slug: str


RemoteRef = GitHubRef | SkillsShRef


def parse_remote_source(raw: str) -> RemoteRef:
    """Parse an explicit remote source string into a typed reference."""
    value = raw.strip()
    if not value:
        raise InvalidSourceError("source must not be empty")
    lowered = value.lower()
    if lowered.startswith("github:"):
        return _parse_github_spec(value[len("github:") :])
    if lowered.startswith("skills.sh:"):
        return _parse_skills_sh_id(value[len("skills.sh:") :])
    if lowered.startswith(("http://", "https://")):
        return _parse_url(value)
    if value.startswith(("/", "./", "../", "~")):
        raise InvalidSourceError(f"not a remote source: {raw!r}")
    if "/" not in value:
        raise InvalidSourceError(f"not a remote source: {raw!r}")
    bare_parts = [part for part in value.split("/") if part]
    if len(bare_parts) == 2 and "." in bare_parts[0]:
        raise UnsupportedSourceError(
            "skills.sh well-known sources are not supported yet; "
            + "use a GitHub-backed skill id"
        )
    return _parse_github_spec(value)


def _parse_url(raw: str) -> RemoteRef:
    parsed = urlsplit(raw)
    host = (parsed.hostname or "").lower()
    if host in _GITHUB_HOSTS:
        return _parse_github_url(parsed.path)
    if host in _SKILLS_SH_HOSTS:
        return _parse_skills_sh_url(parsed.path)
    raise InvalidSourceError(f"unsupported source URL host: {host or raw!r}")


def _parse_github_url(path: str) -> GitHubRef:
    parts = [unquote(part) for part in path.strip("/").split("/") if part]
    if len(parts) < 2:
        raise InvalidSourceError("GitHub URL must include owner and repository")
    repo = _validate_repo(parts[0], parts[1])
    if len(parts) == 2:
        return GitHubRef(repo=repo)
    if len(parts) < 4 or parts[2] not in {"tree", "commit"}:
        raise InvalidSourceError(f"unsupported GitHub URL path: /{'/'.join(parts)}")
    ref = parts[3].strip()
    if not ref:
        raise InvalidSourceError("GitHub URL is missing a ref")
    if parts[2] == "commit":
        if len(parts) != 4:
            raise InvalidSourceError("GitHub commit URL must not include a path")
        return GitHubRef(repo=repo, ref=ref)
    subpath = _validate_path("/".join(parts[4:])) if len(parts) > 4 else None
    return GitHubRef(repo=repo, path=subpath, ref=ref)


def _parse_github_spec(spec: str) -> GitHubRef:
    value = spec.strip().strip("/")
    ref: str | None = None
    if "@" in value:
        body, raw_ref = value.rsplit("@", 1)
        ref = raw_ref.strip()
        if not ref:
            raise InvalidSourceError("GitHub reference must not be empty")
        value = body
    parts = [part for part in value.split("/") if part]
    if len(parts) < 2:
        raise InvalidSourceError("GitHub source must be owner/repo[/path][@ref]")
    repo = _validate_repo(parts[0], parts[1])
    subpath = _validate_path("/".join(parts[2:])) if len(parts) > 2 else None
    return GitHubRef(repo=repo, path=subpath, ref=ref)


def _parse_skills_sh_url(path: str) -> SkillsShRef:
    parts = [unquote(part) for part in path.strip("/").split("/") if part]
    if len(parts) == 2:
        if "." in parts[0]:
            raise UnsupportedSourceError(
                "skills.sh well-known sources are not supported yet; "
                + "use a GitHub-backed skill id"
            )
        raise InvalidSourceError("skills.sh URL must be owner/repo/skill")
    if len(parts) != 3:
        raise InvalidSourceError("skills.sh URL must be owner/repo/skill")
    return _build_skills_sh_ref(parts[0], parts[1], parts[2])


def _parse_skills_sh_id(raw: str) -> SkillsShRef:
    value = raw.strip().strip("/")
    parts = [part for part in value.split("/") if part]
    if len(parts) == 2 and "." in parts[0]:
        raise UnsupportedSourceError(
            "skills.sh well-known sources are not supported yet; "
            + "use a GitHub-backed skill id"
        )
    if len(parts) != 3:
        raise InvalidSourceError("skills.sh source must be owner/repo/skill")
    return _build_skills_sh_ref(parts[0], parts[1], parts[2])


def _build_skills_sh_ref(owner: str, repo_name: str, slug: str) -> SkillsShRef:
    repo = _validate_repo(owner, repo_name)
    candidate = slug.strip()
    if not candidate or "/" in candidate:
        raise InvalidSourceError("skills.sh skill slug must not be empty")
    return SkillsShRef(id=f"{repo}/{candidate}", repo=repo, slug=candidate)


def _validate_repo(owner: str, name: str) -> str:
    repo_name = name.removesuffix(".git")
    if "." in owner:
        raise InvalidSourceError(f"invalid GitHub repository: {owner}/{name}")
    for part in (owner, repo_name):
        if part in {"", ".", ".."} or _SEGMENT.fullmatch(part) is None:
            raise InvalidSourceError(f"invalid GitHub repository: {owner}/{name}")
    return f"{owner}/{repo_name}"


def _validate_path(raw: str) -> str | None:
    parts = [part for part in raw.split("/") if part]
    if not parts:
        return None
    for part in parts:
        if part in {".", ".."} or "\\" in part:
            raise InvalidSourceError(f"invalid source path: {raw!r}")
    return "/".join(parts)
