import pytest

from skillctl.domain.errors import InvalidSourceError, UnsupportedSourceError
from skillctl.domain.source_ref import (
    GitHubRef,
    SkillsShRef,
    parse_remote_source,
)


def test_parses_github_prefix_with_path_and_ref():
    result = parse_remote_source("github:owner/repo/skills/demo@v1.2")

    assert result == GitHubRef(repo="owner/repo", path="skills/demo", ref="v1.2")


def test_parses_github_urls():
    assert parse_remote_source("https://github.com/owner/repo") == GitHubRef(
        repo="owner/repo"
    )
    assert parse_remote_source(
        "https://github.com/owner/repo/tree/main/path/to/skill"
    ) == GitHubRef(repo="owner/repo", path="path/to/skill", ref="main")
    assert parse_remote_source(
        "https://github.com/owner/repo/commit/abc123"
    ) == GitHubRef(repo="owner/repo", ref="abc123")


def test_parses_shorthand_and_git_suffix():
    assert parse_remote_source("owner/repo.git") == GitHubRef(repo="owner/repo")
    assert parse_remote_source("owner/repo/skills/demo@main") == GitHubRef(
        repo="owner/repo", path="skills/demo", ref="main"
    )


def test_parses_skills_sh_prefix_and_url():
    assert parse_remote_source("skills.sh:owner/repo/demo") == SkillsShRef(
        id="owner/repo/demo", repo="owner/repo", slug="demo"
    )
    assert parse_remote_source("https://skills.sh/owner/repo/demo") == SkillsShRef(
        id="owner/repo/demo", repo="owner/repo", slug="demo"
    )


@pytest.mark.parametrize(
    "raw",
    [
        "skills.sh:open.feishu.cn/lark-doc",
        "https://skills.sh/open.feishu.cn/lark-doc",
        "open.feishu.cn/lark-doc",
    ],
)
def test_rejects_well_known_sources_clearly(raw):
    with pytest.raises(UnsupportedSourceError, match="well-known"):
        parse_remote_source(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "just-a-name",
        "owner",
        "https://example.com/owner/repo",
        "https://github.com/owner",
        "https://github.com/owner/repo/issues/1",
        "github:owner/repo/../escape",
        "github:owner/repo/..@main",
        "skills.sh:owner/repo",
        "skills.sh:owner/repo/skill/extra",
        "github:owner.dot/repo",
    ],
)
def test_rejects_invalid_remote_sources(raw):
    with pytest.raises(InvalidSourceError):
        parse_remote_source(raw)
