"""GitHub repository resolution and skill file download."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import cast
from urllib.parse import quote

from skillctl.adapters.http import HttpClient, HttpError
from skillctl.application.ports import (
    RemoteBlob,
    RemoteSkillCandidate,
    ResolvedRemoteSource,
)
from skillctl.domain.errors import RemoteSourceError
from skillctl.domain.skill import SkillOrigin, SkillOriginKind
from skillctl.domain.source_ref import GitHubRef

_API = "https://api.github.com"
_RAW = "https://raw.githubusercontent.com"
_MAX_FILES = 1000
_MAX_BYTES = 25 * 1024 * 1024


class GitHubSkillFetcher:
    """Resolve GitHub trees and download one selected skill directory."""

    _http: HttpClient
    _token: str | None

    def __init__(self, http: HttpClient, token: str | None = None) -> None:
        self._http = http
        self._token = token

    def resolve(self, ref: GitHubRef) -> ResolvedRemoteSource:
        headers = self._api_headers()
        commit_ref = ref.ref or "HEAD"
        commit_url = f"{_API}/repos/{ref.repo}/commits/{quote(commit_ref, safe='/')}"
        commit_payload = self._get_json(commit_url, headers, ref.repo)
        commit_sha = _require_str(commit_payload.get("sha"), "commit sha")
        commit_data = _as_dict(commit_payload.get("commit"), "commit object")
        tree_data = _as_dict(commit_data.get("tree"), "commit tree")
        tree_sha = _require_str(tree_data.get("sha"), "tree sha")
        tree_url = f"{_API}/repos/{ref.repo}/git/trees/{tree_sha}?recursive=1"
        tree_payload = self._get_json(tree_url, headers, ref.repo)
        if tree_payload.get("truncated") is True:
            raise RemoteSourceError(
                f"repository tree for {ref.repo} is truncated by the GitHub API"
            )
        raw_tree = tree_payload.get("tree")
        if not isinstance(raw_tree, list):
            raise RemoteSourceError(f"unexpected tree response for {ref.repo}")
        blobs: list[RemoteBlob] = []
        for item in cast(list[object], raw_tree):
            if not isinstance(item, dict):
                continue
            entry = cast(dict[str, object], item)
            if entry.get("type") != "blob":
                continue
            path = entry.get("path")
            sha = entry.get("sha")
            if not isinstance(path, str) or not isinstance(sha, str):
                continue
            raw_size = entry.get("size")
            size = raw_size if isinstance(raw_size, int) and raw_size >= 0 else None
            raw_mode = entry.get("mode")
            mode = raw_mode if isinstance(raw_mode, str) else "100644"
            blobs.append(RemoteBlob(path=path, sha=sha, size=size, mode=mode))
        candidates = _discover_candidates(ref, blobs)
        return ResolvedRemoteSource(
            repo=ref.repo,
            requested_ref=ref.ref,
            commit=commit_sha,
            candidates=candidates,
            blobs=tuple(blobs),
        )

    def fetch(
        self,
        resolved: ResolvedRemoteSource,
        candidate: RemoteSkillCandidate,
        destination: Path,
    ) -> SkillOrigin:
        selected = _blobs_for_candidate(resolved, candidate)
        if not selected:
            raise RemoteSourceError(
                f"no files found for skill path {candidate.path!r} in {resolved.repo}"
            )
        if len(selected) > _MAX_FILES:
            raise RemoteSourceError(
                f"skill has {len(selected)} files; limit is {_MAX_FILES}"
            )
        estimated = sum(blob.size or 0 for blob in selected)
        if estimated > _MAX_BYTES:
            raise RemoteSourceError(
                f"skill exceeds the {_MAX_BYTES // (1024 * 1024)} MiB size limit"
            )
        destination.mkdir(parents=True, exist_ok=True)
        downloaded = 0
        for blob in selected:
            if blob.mode == "120000":
                raise RemoteSourceError(
                    f"skill contains a symbolic link ({blob.path}); refusing to install"
                )
            relative = _relative_path(blob.path, candidate.path)
            url = f"{_RAW}/{resolved.repo}/{resolved.commit}/" + quote(
                blob.path, safe="/"
            )
            try:
                response = self._http.get(url, headers=self._raw_headers())
            except HttpError as exc:
                raise RemoteSourceError(f"cannot download {blob.path}: {exc}") from exc
            if response.status != 200:
                raise RemoteSourceError(
                    f"cannot download {blob.path}: HTTP {response.status}"
                )
            downloaded += len(response.body)
            if downloaded > _MAX_BYTES:
                raise RemoteSourceError(
                    f"skill exceeds the {_MAX_BYTES // (1024 * 1024)} MiB size limit"
                )
            target = destination / relative
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                _ = target.write_bytes(response.body)
                if blob.mode == "100755":
                    os.chmod(target, 0o755)
            except OSError as exc:
                raise RemoteSourceError(f"cannot write {relative}: {exc}") from exc
        return SkillOrigin(
            kind=SkillOriginKind.GITHUB,
            repo=resolved.repo,
            path=candidate.path or None,
            ref=resolved.requested_ref,
            commit=resolved.commit,
            url=f"https://github.com/{resolved.repo}",
        )

    def _get_json(
        self,
        url: str,
        headers: Mapping[str, str],
        repo: str,
    ) -> dict[str, object]:
        try:
            response = self._http.get(url, headers=headers)
        except HttpError as exc:
            raise RemoteSourceError(f"cannot reach GitHub: {exc}") from exc
        if response.status != 200:
            if response.status == 404:
                raise RemoteSourceError(f"GitHub repository or ref not found: {repo}")
            if response.status in {401, 403}:
                raise RemoteSourceError(
                    f"GitHub API returned HTTP {response.status} for {repo}; "
                    + "set GITHUB_TOKEN for private repositories or higher rate limits"
                )
            raise RemoteSourceError(
                f"GitHub API returned HTTP {response.status} for {repo}"
            )
        try:
            payload = cast(object, json.loads(response.body.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RemoteSourceError(f"invalid GitHub API response: {exc}") from exc
        return _as_dict(payload, "GitHub API response")

    def _api_headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _raw_headers(self) -> dict[str, str]:
        if not self._token:
            return {}
        return {"Authorization": f"Bearer {self._token}"}


def _discover_candidates(
    ref: GitHubRef,
    blobs: list[RemoteBlob],
) -> tuple[RemoteSkillCandidate, ...]:
    directories: set[str] = set()
    for blob in blobs:
        if blob.path == "SKILL.md":
            directories.add("")
        elif blob.path.endswith("/SKILL.md"):
            directory = blob.path[: -len("/SKILL.md")]
            if _safe_relative(directory):
                directories.add(directory)
    prefix = ref.path.strip("/") if ref.path else None
    if prefix is not None:
        directories = {
            directory
            for directory in directories
            if directory == prefix or directory.startswith(prefix + "/")
        }
    repo_name = ref.repo.rsplit("/", 1)[-1]
    candidates = tuple(
        RemoteSkillCandidate(
            path=directory,
            name=(directory.rsplit("/", 1)[-1] if directory else repo_name),
            id=directory or ".",
        )
        for directory in sorted(directories)
    )
    if not candidates:
        where = f" at {prefix!r}" if prefix is not None else ""
        raise RemoteSourceError(f"no skills found in {ref.repo}{where}")
    return candidates


def _blobs_for_candidate(
    resolved: ResolvedRemoteSource,
    candidate: RemoteSkillCandidate,
) -> list[RemoteBlob]:
    if candidate.path == "":
        other_dirs = [item.path for item in resolved.candidates if item.path]
        return [
            blob
            for blob in resolved.blobs
            if not any(
                blob.path.startswith(directory + "/") for directory in other_dirs
            )
        ]
    prefix = candidate.path.rstrip("/") + "/"
    return [blob for blob in resolved.blobs if blob.path.startswith(prefix)]


def _safe_relative(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path:
        return False
    return all(part not in {"", ".", ".."} for part in path.split("/"))


def _relative_path(path: str, candidate_path: str) -> Path:
    if candidate_path:
        prefix = candidate_path.rstrip("/") + "/"
        if not path.startswith(prefix):
            raise RemoteSourceError(f"unexpected file outside skill path: {path}")
        relative = path[len(prefix) :]
    else:
        relative = path
    parts = relative.split("/")
    if (
        not relative
        or relative.startswith("/")
        or "\\" in relative
        or any(part in {"", ".", ".."} for part in parts)
    ):
        raise RemoteSourceError(f"unsafe path in repository: {path!r}")
    return Path(*parts)


def _require_str(raw: object, label: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise RemoteSourceError(f"GitHub response is missing {label}")
    return raw


def _as_dict(raw: object, label: str) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise RemoteSourceError(f"unexpected {label}")
    return cast(dict[str, object], raw)
