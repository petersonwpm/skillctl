import json
import stat
from collections.abc import Mapping

import pytest

from skillctl.adapters import github_source
from skillctl.adapters.github_source import GitHubSkillFetcher
from skillctl.adapters.http import HttpError, HttpResponse
from skillctl.application.ports import RemoteSkillCandidate, ResolvedRemoteSource
from skillctl.domain.errors import RemoteSourceError
from skillctl.domain.skill import SkillOriginKind
from skillctl.domain.source_ref import GitHubRef

COMMIT = "a" * 40
TREE_SHA = "b" * 40


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, *, headers: Mapping[str, str] | None = None):
        self.calls.append((url, dict(headers or {})))
        value = self.routes.get(url)
        if value is None:
            raise HttpError(f"unexpected URL: {url}")
        if isinstance(value, Exception):
            raise value
        return value


def _json(payload, status=200):
    return HttpResponse(
        status=status,
        body=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )


def _tree(*entries):
    return _json(
        {
            "sha": TREE_SHA,
            "truncated": False,
            "tree": [
                {
                    "path": path,
                    "mode": mode,
                    "type": "blob",
                    "sha": "c" * 40,
                    "size": size,
                }
                for path, mode, size in entries
            ],
        }
    )


def _commit():
    return _json(
        {
            "sha": COMMIT,
            "commit": {"tree": {"sha": TREE_SHA}},
        }
    )


def _base_routes(repo="owner/repo", ref="HEAD", tree=None):
    assert tree is not None
    return {
        f"https://api.github.com/repos/{repo}/commits/{ref}": _commit(),
        f"https://api.github.com/repos/{repo}/git/trees/{TREE_SHA}?recursive=1": tree,
    }


def _raw(repo, path, body=b"content"):
    return {
        f"https://raw.githubusercontent.com/{repo}/{COMMIT}/{path}": HttpResponse(
            status=200, body=body, headers={}
        )
    }


def test_resolve_discovers_candidates_and_respects_path_prefix():
    tree = _tree(
        ("SKILL.md", "100644", 10),
        ("README.md", "100644", 10),
        ("skills/a/SKILL.md", "100644", 10),
        ("skills/b/SKILL.md", "100644", 10),
    )
    routes = _base_routes(tree=tree)
    http = FakeHttp(routes)
    fetcher = GitHubSkillFetcher(http, token="secret")

    resolved = fetcher.resolve(GitHubRef(repo="owner/repo"))

    assert resolved.repo == "owner/repo"
    assert resolved.commit == COMMIT
    assert [candidate.path for candidate in resolved.candidates] == [
        "",
        "skills/a",
        "skills/b",
    ]
    assert resolved.candidates[0].name == "repo"
    assert resolved.candidates[1].id == "skills/a"
    commit_call = http.calls[0]
    assert commit_call[1]["Authorization"] == "Bearer secret"

    filtered = GitHubSkillFetcher(
        FakeHttp(_base_routes(tree=tree, ref="main")),
    ).resolve(GitHubRef(repo="owner/repo", path="skills", ref="main"))
    assert [candidate.path for candidate in filtered.candidates] == [
        "skills/a",
        "skills/b",
    ]


def test_resolve_uses_commit_tree_sha():
    tree = _tree(("skills/a/SKILL.md", "100644", 10))
    http = FakeHttp(_base_routes(tree=tree, ref="feature/foo"))
    fetcher = GitHubSkillFetcher(http)

    _ = fetcher.resolve(GitHubRef(repo="owner/repo", ref="feature/foo"))

    assert http.calls[0][0] == (
        "https://api.github.com/repos/owner/repo/commits/feature/foo"
    )


def test_resolve_errors_on_missing_repo_truncated_tree_and_rate_limit():
    http_403 = FakeHttp(
        {
            "https://api.github.com/repos/owner/repo/commits/HEAD": HttpResponse(
                status=403, body=b"", headers={}
            )
        }
    )
    with pytest.raises(RemoteSourceError, match="GITHUB_TOKEN"):
        GitHubSkillFetcher(http_403).resolve(GitHubRef(repo="owner/repo"))

    http_404 = FakeHttp(
        {
            "https://api.github.com/repos/owner/repo/commits/HEAD": HttpResponse(
                status=404, body=b"", headers={}
            )
        }
    )
    with pytest.raises(RemoteSourceError, match="not found"):
        GitHubSkillFetcher(http_404).resolve(GitHubRef(repo="owner/repo"))

    truncated = _json({"sha": TREE_SHA, "truncated": True, "tree": []})
    routes = _base_routes(tree=truncated)
    with pytest.raises(RemoteSourceError, match="truncated"):
        GitHubSkillFetcher(FakeHttp(routes)).resolve(GitHubRef(repo="owner/repo"))

    routes = _base_routes(tree=_tree(("README.md", "100644", 10)))
    with pytest.raises(RemoteSourceError, match="no skills found"):
        GitHubSkillFetcher(FakeHttp(routes)).resolve(GitHubRef(repo="owner/repo"))


def test_fetch_downloads_only_candidate_files_and_returns_origin(tmp_path):
    tree = _tree(
        ("SKILL.md", "100644", 20),
        ("scripts/run.sh", "100755", 6),
        ("skills/other/SKILL.md", "100644", 10),
    )
    routes = _base_routes(tree=tree)
    routes.update(_raw("owner/repo", "SKILL.md", b"# Root skill\n"))
    routes.update(_raw("owner/repo", "scripts/run.sh", b"#!/bin/sh\n"))
    resolved = GitHubSkillFetcher(FakeHttp(routes)).resolve(
        GitHubRef(repo="owner/repo")
    )
    root = next(c for c in resolved.candidates if c.path == "")
    destination = tmp_path / "skill"

    origin = GitHubSkillFetcher(FakeHttp(routes)).fetch(resolved, root, destination)

    assert (destination / "SKILL.md").read_bytes() == b"# Root skill\n"
    script = destination / "scripts" / "run.sh"
    assert script.read_bytes() == b"#!/bin/sh\n"
    assert script.stat().st_mode & stat.S_IXUSR
    assert not (destination / "skills").exists()
    assert origin.kind is SkillOriginKind.GITHUB
    assert origin.repo == "owner/repo"
    assert origin.path is None
    assert origin.ref is None
    assert origin.commit == COMMIT


def test_fetch_rejects_symlinks_unsafe_paths_and_oversized_skills(
    tmp_path, monkeypatch
):
    tree = _tree(("skills/a/SKILL.md", "100644", 10), ("skills/a/link", "120000", 5))
    routes = _base_routes(tree=tree)
    routes.update(_raw("owner/repo", "skills/a/SKILL.md"))
    routes.update(_raw("owner/repo", "skills/a/link"))
    fetcher = GitHubSkillFetcher(FakeHttp(routes))
    resolved = fetcher.resolve(GitHubRef(repo="owner/repo"))
    with pytest.raises(RemoteSourceError, match="symbolic link"):
        fetcher.fetch(resolved, resolved.candidates[0], tmp_path / "a")

    unsafe_tree = _tree(
        ("skills/a/SKILL.md", "100644", 10),
        ("skills/a/../../evil", "100644", 1),
    )
    unsafe_routes = _base_routes(tree=unsafe_tree)
    unsafe_routes.update(_raw("owner/repo", "skills/a/SKILL.md"))
    unsafe_fetcher = GitHubSkillFetcher(FakeHttp(unsafe_routes))
    unsafe_resolved = unsafe_fetcher.resolve(GitHubRef(repo="owner/repo"))
    with pytest.raises(RemoteSourceError, match="unsafe path"):
        unsafe_fetcher.fetch(
            unsafe_resolved, unsafe_resolved.candidates[0], tmp_path / "b"
        )

    big_routes = _base_routes(tree=_tree(("skills/a/SKILL.md", "100644", 100)))
    big_fetcher = GitHubSkillFetcher(FakeHttp(big_routes))
    big_resolved = big_fetcher.resolve(GitHubRef(repo="owner/repo"))
    monkeypatch.setattr(github_source, "_MAX_BYTES", 10)
    with pytest.raises(RemoteSourceError, match="size limit"):
        big_fetcher.fetch(big_resolved, big_resolved.candidates[0], tmp_path / "c")

    many_tree = _tree(
        ("skills/a/SKILL.md", "100644", 1),
        ("skills/a/extra.txt", "100644", 1),
    )
    many_fetcher = GitHubSkillFetcher(FakeHttp(_base_routes(tree=many_tree)))
    many_resolved = many_fetcher.resolve(GitHubRef(repo="owner/repo"))
    monkeypatch.setattr(github_source, "_MAX_FILES", 1)
    with pytest.raises(RemoteSourceError, match="files; limit"):
        many_fetcher.fetch(many_resolved, many_resolved.candidates[0], tmp_path / "d")


def test_fetch_reports_download_failure(tmp_path):
    tree = _tree(("skills/a/SKILL.md", "100644", 10))
    routes = _base_routes(tree=tree)
    routes[
        f"https://raw.githubusercontent.com/owner/repo/{COMMIT}/skills/a/SKILL.md"
    ] = HttpResponse(status=500, body=b"", headers={})
    fetcher = GitHubSkillFetcher(FakeHttp(routes))
    resolved = fetcher.resolve(GitHubRef(repo="owner/repo"))

    with pytest.raises(RemoteSourceError, match="HTTP 500"):
        fetcher.fetch(resolved, resolved.candidates[0], tmp_path / "skill")


def test_fetch_rejects_destination_outside_candidate(tmp_path):
    resolved = ResolvedRemoteSource(
        repo="owner/repo",
        requested_ref=None,
        commit=COMMIT,
        candidates=(RemoteSkillCandidate(path="skills/a", name="a", id="skills/a"),),
        blobs=(),
    )
    fetcher = GitHubSkillFetcher(FakeHttp({}))
    with pytest.raises(RemoteSourceError, match="no files"):
        fetcher.fetch(resolved, resolved.candidates[0], tmp_path / "skill")
