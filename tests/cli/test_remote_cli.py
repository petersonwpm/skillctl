"""End-to-end CLI tests using an in-memory fake HTTP client."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping

import pytest

from skillctl.adapters.http import HttpError, HttpResponse
from skillctl.adapters.settings import EnvSettings
from skillctl.cli import main

COMMIT = "a" * 40
TREE_SHA = "b" * 40


class FakeHttp:
    def __init__(
        self,
        routes: Mapping[str, HttpResponse | Exception] | None = None,
        *,
        forbid_network: bool = False,
    ) -> None:
        self.routes = dict(routes or {})
        self.forbid_network = forbid_network
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> HttpResponse:
        self.calls.append((url, dict(headers or {})))
        if self.forbid_network:
            raise AssertionError(f"unexpected network request: {url}")
        value = self.routes.get(url)
        if value is None:
            raise HttpError(f"unexpected URL: {url}")
        if isinstance(value, Exception):
            raise value
        return value


class TTY(io.StringIO):
    def isatty(self) -> bool:
        return True


def _json(payload: object, status: int = 200) -> HttpResponse:
    return HttpResponse(
        status=status,
        body=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )


def _text(body: str) -> HttpResponse:
    return HttpResponse(status=200, body=body.encode(), headers={})


def _github_routes(
    *,
    repo: str = "owner/repo",
    ref: str = "HEAD",
    skills: Mapping[str, str] | None = None,
    extra_paths: Mapping[str, bytes] | None = None,
) -> dict[str, HttpResponse | Exception]:
    skill_files = skills or {"skills/demo": "demo"}
    tree = []
    routes: dict[str, HttpResponse | Exception] = {}
    for directory, name in skill_files.items():
        manifest = f"{directory}/SKILL.md"
        tree.append(
            {
                "path": manifest,
                "mode": "100644",
                "type": "blob",
                "sha": "c" * 40,
                "size": 100,
            }
        )
        routes[f"https://raw.githubusercontent.com/{repo}/{COMMIT}/{manifest}"] = _text(
            f"---\nname: {name}\ndescription: {name} skill.\n---\n\n"
            + f"# {name}\n\nBody for {name}.\n"
        )
    for path, content in (extra_paths or {}).items():
        tree.append(
            {
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": "d" * 40,
                "size": len(content),
            }
        )
        routes[f"https://raw.githubusercontent.com/{repo}/{COMMIT}/{path}"] = (
            HttpResponse(status=200, body=content, headers={})
        )
    routes[f"https://api.github.com/repos/{repo}/commits/{ref}"] = _json(
        {
            "sha": COMMIT,
            "commit": {"tree": {"sha": TREE_SHA}},
        }
    )
    routes[f"https://api.github.com/repos/{repo}/git/trees/{TREE_SHA}?recursive=1"] = (
        _json({"sha": TREE_SHA, "truncated": False, "tree": tree})
    )
    return routes


def _audit_response(
    source_id: str,
    *,
    status: str = "warn",
    risk: str = "MEDIUM",
) -> HttpResponse:
    return _json(
        {
            "id": source_id,
            "audits": [
                {
                    "provider": "Snyk",
                    "slug": "snyk",
                    "status": status,
                    "summary": "Example audit",
                    "riskLevel": risk,
                    "auditedAt": "2026-01-01T00:00:00Z",
                }
            ],
        }
    )


def _settings(tmp_path) -> EnvSettings:
    return EnvSettings(skill_home=tmp_path / "home", state_dir=tmp_path / "state")


def _install_http(monkeypatch, http: FakeHttp) -> None:
    monkeypatch.setattr(main, "UrllibHttpClient", lambda: http)


def test_search_command_json_and_table(tmp_path, monkeypatch, capsys):
    http = FakeHttp(
        {
            "https://skills.sh/api/search?q=find&owner=vercel-labs": _json(
                {
                    "skills": [
                        {
                            "id": "vercel-labs/skills/find-skills",
                            "name": "find-skills",
                            "source": "vercel-labs/skills",
                            "installs": 1234,
                        }
                    ]
                }
            )
        }
    )
    _install_http(monkeypatch, http)
    settings = _settings(tmp_path)

    assert (
        main.run(
            ["search", "find", "--owner", "vercel-labs", "--json"],
            settings=settings,
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload == [
        {
            "id": "vercel-labs/skills/find-skills",
            "name": "find-skills",
            "source": "vercel-labs/skills",
            "installs": 1234,
            "url": "https://skills.sh/vercel-labs/skills/find-skills",
        }
    ]

    assert (
        main.run(["search", "find", "--owner", "vercel-labs"], settings=settings) == 0
    )
    out = capsys.readouterr().out
    assert "find-skills" in out
    assert "vercel-labs/skills/find-skills" in out


def test_show_remote_json_populates_audit_cache(tmp_path, monkeypatch, capsys):
    routes = _github_routes()
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/demo"] = _audit_response(
        "owner/repo/demo"
    )
    http = FakeHttp(routes)
    _install_http(monkeypatch, http)
    settings = _settings(tmp_path)

    assert (
        main.run(
            ["show", "github:owner/repo", "--skill", "demo", "--json"],
            settings=settings,
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "demo"
    assert payload["status"] is None
    assert payload["description"] == "demo skill."
    assert payload["origin"]["kind"] == "github"
    assert payload["origin"]["repo"] == "owner/repo"
    assert payload["origin"]["path"] == "skills/demo"
    assert payload["origin"]["commit"] == COMMIT
    assert payload["security"]["remote"] == "medium"
    assert payload["security"]["overall"] == "medium"
    assert payload["security"]["local"] == "safe"
    assert payload["files"][0]["path"] == "SKILL.md"
    assert "# demo" in payload["body"]
    cache = settings.state_dir / "audits.json"
    assert cache.is_file()

    def audit_calls() -> int:
        return sum(1 for url, _ in http.calls if "/api/v1/skills/audit/" in url)

    calls_after_show = audit_calls()
    assert calls_after_show == 1
    assert (
        main.run(
            ["audit", "github:owner/repo", "--skill", "demo", "--json"],
            settings=settings,
        )
        == 0
    )
    audit_payload = json.loads(capsys.readouterr().out)
    assert audit_payload["security"]["overall"] == "medium"
    assert audit_calls() == calls_after_show

    assert (
        main.run(
            [
                "audit",
                "github:owner/repo",
                "--skill",
                "demo",
                "--refresh",
                "--json",
            ],
            settings=settings,
        )
        == 0
    )
    capsys.readouterr()
    assert audit_calls() == calls_after_show + 1


def test_install_remote_url_non_tty_gating_and_allow_risky(
    tmp_path, monkeypatch, capsys
):
    routes = _github_routes(ref="main")
    routes["https://api.github.com/repos/owner/repo/commits/HEAD"] = routes[
        "https://api.github.com/repos/owner/repo/commits/main"
    ]
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/demo"] = _audit_response(
        "owner/repo/demo"
    )
    http = FakeHttp(routes)
    _install_http(monkeypatch, http)
    settings = _settings(tmp_path)

    code = main.run(
        [
            "install",
            "https://github.com/owner/repo/tree/main/skills/demo",
        ],
        settings=settings,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "medium" in captured.err
    assert "--allow-risky" in captured.err
    assert not (settings.skill_home / "demo").exists()

    code = main.run(
        [
            "install",
            "github:owner/repo/skills/demo",
            "--allow-risky",
        ],
        settings=settings,
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "installed: demo" in captured.out
    assert "security: medium" in captured.out
    target = (settings.state_dir / "sources" / "demo").resolve()
    assert (settings.skill_home / "demo").is_symlink()
    assert (settings.skill_home / "demo").resolve() == target
    assert (target / "SKILL.md").is_file()
    registry = json.loads(
        (settings.state_dir / "registry.json").read_text(encoding="utf-8")
    )
    assert registry["version"] == 2
    assert registry["skills"]["demo"]["origin"]["repo"] == "owner/repo"
    assert registry["skills"]["demo"]["origin"]["path"] == "skills/demo"
    assert registry["skills"]["demo"]["origin"]["commit"] == COMMIT


def test_install_no_audit_and_preview_json(tmp_path, monkeypatch, capsys):
    routes = _github_routes()
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/demo"] = _audit_response(
        "owner/repo/demo"
    )
    http = FakeHttp(routes)
    _install_http(monkeypatch, http)
    settings = _settings(tmp_path)

    assert (
        main.run(
            ["install", "github:owner/repo", "--preview", "--json"],
            settings=settings,
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "demo"
    assert payload["status"] is None
    assert payload["origin"]["kind"] == "github"
    assert payload["security"]["remote"] == "medium"
    assert not (settings.skill_home / "demo").exists()
    assert list((settings.state_dir / "sources").iterdir()) == []

    code = main.run(
        ["install", "github:owner/repo", "--no-audit"],
        settings=settings,
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "remote: unknown" in captured.out


def test_list_uses_cached_audit_without_network(tmp_path, monkeypatch, capsys):
    routes = _github_routes()
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/demo"] = _audit_response(
        "owner/repo/demo"
    )
    _install_http(monkeypatch, FakeHttp(routes))
    settings = _settings(tmp_path)
    assert (
        main.run(
            ["install", "github:owner/repo", "--allow-risky"],
            settings=settings,
        )
        == 0
    )
    capsys.readouterr()

    forbidden = FakeHttp(forbid_network=True)
    _install_http(monkeypatch, forbidden)

    assert main.run(["list", "--json"], settings=settings) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["security"] == {
        "overall": "medium",
        "remote": "medium",
        "local": "safe",
    }
    assert forbidden.calls == []


def test_install_multi_skill_non_tty_requires_selection(tmp_path, monkeypatch, capsys):
    routes = _github_routes(skills={"skills/alpha": "alpha", "skills/beta": "beta"})
    http = FakeHttp(routes)
    _install_http(monkeypatch, http)
    settings = _settings(tmp_path)

    code = main.run(
        ["install", "github:owner/repo", "--no-audit"],
        settings=settings,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "--skill" in captured.err

    code = main.run(
        ["install", "github:owner/repo", "--skill", "beta", "--no-audit"],
        settings=settings,
    )
    assert code == 0
    assert "installed: beta" in capsys.readouterr().out
    assert (settings.skill_home / "beta").is_symlink()
    assert not (settings.skill_home / "alpha").exists()


def test_install_tty_chooser_and_risk_confirmation(tmp_path, monkeypatch):
    routes = _github_routes(skills={"skills/alpha": "alpha", "skills/beta": "beta"})
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/beta"] = _audit_response(
        "owner/repo/beta"
    )
    _install_http(monkeypatch, FakeHttp(routes))
    settings = _settings(tmp_path)
    stdin = TTY("2\ny\n")
    stdout = TTY()
    stderr = TTY()
    monkeypatch.setattr(main.sys, "stdin", stdin)
    monkeypatch.setattr(main.sys, "stdout", stdout)
    monkeypatch.setattr(main.sys, "stderr", stderr)
    answers = iter(["2", "y"])
    monkeypatch.setattr("builtins.input", lambda: next(answers))

    code = main.run(["install", "github:owner/repo"], settings=settings)

    assert code == 0
    assert "installed: beta" in stdout.getvalue()
    assert "Available skills:" in stderr.getvalue()
    assert "Security level is medium" in stderr.getvalue()
    assert (settings.skill_home / "beta").is_symlink()
    assert not (settings.skill_home / "alpha").exists()


def test_install_tty_risk_confirmation_can_decline(tmp_path, monkeypatch):
    routes = _github_routes()
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/demo"] = _audit_response(
        "owner/repo/demo"
    )
    _install_http(monkeypatch, FakeHttp(routes))
    settings = _settings(tmp_path)
    monkeypatch.setattr(main.sys, "stdin", TTY())
    monkeypatch.setattr(main.sys, "stdout", TTY())
    stderr = TTY()
    monkeypatch.setattr(main.sys, "stderr", stderr)
    monkeypatch.setattr("builtins.input", lambda: "n")

    code = main.run(["install", "github:owner/repo"], settings=settings)

    assert code == 1
    assert "cancelled" in stderr.getvalue()
    assert not (settings.skill_home / "demo").exists()


def test_install_critical_refuses_even_in_tty_without_allow_risky(
    tmp_path, monkeypatch
):
    routes = _github_routes()
    routes["https://skills.sh/api/v1/skills/audit/owner/repo/demo"] = _json(
        {
            "audits": [
                {
                    "provider": "Test",
                    "slug": "test",
                    "status": "fail",
                    "summary": "failed",
                }
            ]
        }
    )
    _install_http(monkeypatch, FakeHttp(routes))
    settings = _settings(tmp_path)
    monkeypatch.setattr(main.sys, "stdin", TTY())
    monkeypatch.setattr(main.sys, "stdout", TTY())
    stderr = TTY()
    monkeypatch.setattr(main.sys, "stderr", stderr)
    monkeypatch.setattr("builtins.input", lambda: "y")

    code = main.run(["install", "github:owner/repo"], settings=settings)

    assert code == 1
    assert "critical" in stderr.getvalue()
    assert "--allow-risky" in stderr.getvalue()
    assert not (settings.skill_home / "demo").exists()


def test_show_local_human_and_full_truncation(tmp_path, capsys):
    root = tmp_path / "local" / "long"
    root.mkdir(parents=True)
    body = "\n".join(f"line {index}" for index in range(1, 71))
    (root / "SKILL.md").write_text(
        "---\nname: long\ndescription: Long skill.\n---\n\n" + body + "\n",
        encoding="utf-8",
    )
    settings = _settings(tmp_path)

    assert main.run(["show", str(root)], settings=settings) == 0
    output = capsys.readouterr().out
    assert "Name: long" in output
    assert "Status: not installed" in output
    assert "Description: Long skill." in output
    assert "more lines; use --full" in output
    assert "line 70" not in output

    assert main.run(["show", str(root), "--full"], settings=settings) == 0
    full_output = capsys.readouterr().out
    assert "more lines" not in full_output
    assert "line 70" in full_output


def test_audit_single_and_all_installed(tmp_path, monkeypatch, capsys):
    _install_http(monkeypatch, FakeHttp(forbid_network=True))
    settings = _settings(tmp_path)
    root = tmp_path / "local" / "demo"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Demo.\n---\n\n# demo\n",
        encoding="utf-8",
    )
    assert main.run(["install", str(root)], settings=settings) == 0
    capsys.readouterr()

    assert main.run(["audit", "demo", "--json"], settings=settings) == 0
    single = json.loads(capsys.readouterr().out)
    assert single["name"] == "demo"
    assert single["security"]["overall"] == "safe"
    assert single["origin"]["kind"] == "local"

    assert main.run(["audit", "--json"], settings=settings) == 0
    batch = json.loads(capsys.readouterr().out)
    assert [item["name"] for item in batch] == ["demo"]

    assert main.run(["audit"], settings=settings) == 0
    assert "demo" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    [
        ["install", "skills.sh:open.feishu.cn/lark-doc"],
        ["show", "skills.sh:open.feishu.cn/lark-doc"],
        ["install", "open.feishu.cn/lark-doc"],
    ],
)
def test_well_known_sources_fail_clearly(tmp_path, monkeypatch, capsys, args):
    _install_http(monkeypatch, FakeHttp(forbid_network=True))

    code = main.run(args, settings=_settings(tmp_path))

    captured = capsys.readouterr()
    assert code == 1
    assert "well-known" in captured.err


def test_install_invalid_explicit_remote_reports_source_error(
    tmp_path, monkeypatch, capsys
):
    _install_http(monkeypatch, FakeHttp(forbid_network=True))

    code = main.run(
        ["install", "https://example.com/owner/repo"],
        settings=_settings(tmp_path),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "unsupported source URL host" in captured.err
