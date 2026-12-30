"""Command line entry point and composition root."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from skillctl.adapters.audit_cache import JsonAuditCache
from skillctl.adapters.filesystem_home import FileSystemSkillHome
from skillctl.adapters.github_source import GitHubSkillFetcher
from skillctl.adapters.http import UrllibHttpClient
from skillctl.adapters.json_registry import JsonRegistry
from skillctl.adapters.local_scanner import HeuristicSkillScanner
from skillctl.adapters.settings import EnvSettings
from skillctl.adapters.skill_lock import SkillLockOrigins
from skillctl.adapters.skill_preview import MarkdownSkillPreviewer
from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.adapters.skills_sh import SkillsShAuditor, SkillsShCatalog
from skillctl.adapters.source_store import FileSystemSourceStore
from skillctl.application.audit_skill import AuditResult, AuditSkill
from skillctl.application.disable_skill import DisableSkill
from skillctl.application.enable_skill import EnableSkill
from skillctl.application.install_skill import InstallSkill
from skillctl.application.install_source import InstallSource
from skillctl.application.list_skills import ListSkills
from skillctl.application.ports import RemoteSkillCandidate
from skillctl.application.resolve import SkillTargetResolver
from skillctl.application.search_catalog import SearchCatalog
from skillctl.application.security_service import SecurityService
from skillctl.application.show_skill import ShowSkill
from skillctl.cli.args import (
    AuditRequest,
    DisableRequest,
    EnableRequest,
    InstallRequest,
    ListRequest,
    Request,
    SearchRequest,
    ShowRequest,
    parse_request,
)
from skillctl.cli.interactive import ToggleSession
from skillctl.cli.render import (
    audit_results_json,
    install_results_json,
    render_audit_json,
    render_audit_report,
    render_audit_table,
    render_details,
    render_details_json,
    render_json,
    render_search_json,
    render_search_table,
    render_security_block,
    render_table,
    skill_details_payload,
    use_color,
)
from skillctl.domain.errors import InvalidSkillNameError, SkillctlError
from skillctl.domain.security import SecurityReport
from skillctl.domain.skill import SkillStatus, SkillView
from skillctl.domain.skill_name import SkillName


@dataclass(frozen=True, slots=True)
class Services:
    install: InstallSource
    enable: EnableSkill
    disable: DisableSkill
    list_skills: ListSkills
    show_skill: ShowSkill
    audit_skill: AuditSkill
    search_catalog: SearchCatalog


def build_services(settings: EnvSettings) -> Services:
    http = UrllibHttpClient()
    home = FileSystemSkillHome(settings.skill_home)
    registry = JsonRegistry(settings.state_dir / "registry.json")
    inspector = MarkdownSkillSourceInspector()
    previewer = MarkdownSkillPreviewer(inspector)
    store = FileSystemSourceStore(settings.state_dir / "sources")
    cache = JsonAuditCache(settings.state_dir / "audits.json")
    auditor = SkillsShAuditor(http, cache)
    scanner = HeuristicSkillScanner()
    security = SecurityService(scanner, auditor)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    fetcher = GitHubSkillFetcher(http, token=token)
    origins = SkillLockOrigins(settings.skill_home.parent / ".skill-lock.json")
    resolver = SkillTargetResolver(home, registry, fetcher, origins)
    install_skill = InstallSkill(home, registry, inspector)
    return Services(
        install=InstallSource(
            home,
            registry,
            inspector,
            previewer,
            install_skill,
            store,
            fetcher,
            security,
        ),
        enable=EnableSkill(home, registry, inspector),
        disable=DisableSkill(home, registry),
        list_skills=ListSkills(
            home,
            registry,
            inspector,
            scanner,
            auditor,
            origins,
        ),
        show_skill=ShowSkill(resolver, previewer, security),
        audit_skill=AuditSkill(resolver, inspector, security),
        search_catalog=SearchCatalog(SkillsShCatalog(http)),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skillctl",
        description="Manage Agent Skills through symlinks in a skill home.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    install = subparsers.add_parser(
        "install",
        help="Install a local, GitHub or skills.sh skill.",
    )
    _ = install.add_argument(
        "source",
        metavar="SOURCE",
        help=(
            "Local skill path, github:owner/repo[/path][@ref], GitHub URL, "
            + "owner/repo[/path][@ref], or skills.sh:owner/repo/skill."
        ),
    )
    _ = install.add_argument(
        "--name",
        help="Override the skill name (default: SKILL.md frontmatter or directory name).",
    )
    _ = install.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing install of the same name.",
    )
    _ = install.add_argument(
        "--preview",
        action="store_true",
        help="Show metadata, SKILL.md and security without installing.",
    )
    _ = install.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON.",
    )
    _ = install.add_argument(
        "--skill",
        help="Select one skill from a repository that contains several.",
    )
    _ = install.add_argument(
        "--all",
        dest="all_skills",
        action="store_true",
        help="Install all skills found in the repository.",
    )
    _ = install.add_argument(
        "--allow-risky",
        action="store_true",
        help="Install even when the security level is medium or higher.",
    )
    _ = install.add_argument(
        "--no-audit",
        action="store_true",
        help="Skip the remote security audit during install.",
    )

    enable = subparsers.add_parser("enable", help="Enable an installed skill.")
    _ = enable.add_argument("name", help="Skill name.")

    disable = subparsers.add_parser("disable", help="Disable an installed skill.")
    _ = disable.add_argument("name", help="Skill name.")

    listing = subparsers.add_parser(
        "list",
        help="List skills and optionally toggle them interactively.",
    )
    _ = listing.add_argument(
        "--json",
        action="store_true",
        help="Print JSON and disable interaction.",
    )
    _ = listing.add_argument(
        "--no-interactive",
        action="store_true",
        help="Print the table without prompting.",
    )
    _ = listing.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colors.",
    )
    filters = listing.add_mutually_exclusive_group()
    _ = filters.add_argument(
        "--enabled",
        action="store_true",
        help="Show only enabled skills.",
    )
    _ = filters.add_argument(
        "--disabled",
        action="store_true",
        help="Show only disabled skills.",
    )

    show = subparsers.add_parser(
        "show",
        help="Preview a skill by name, path or remote source.",
    )
    _ = show.add_argument(
        "target",
        help="Installed name, local path, GitHub or skills.sh source.",
    )
    _ = show.add_argument(
        "--skill",
        help="Select one skill from a multi-skill remote source.",
    )
    _ = show.add_argument(
        "--full",
        action="store_true",
        help="Show the complete SKILL.md body and all findings.",
    )
    _ = show.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON.",
    )

    search = subparsers.add_parser(
        "search",
        help="Search the skills.sh catalog.",
    )
    _ = search.add_argument("query", help="Search terms.")
    _ = search.add_argument(
        "--owner",
        help="Restrict results to a GitHub owner or organization.",
    )
    _ = search.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum number of results (default: 20).",
    )
    _ = search.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON.",
    )

    audit = subparsers.add_parser(
        "audit",
        help="Run the local scanner and remote security audit.",
    )
    _ = audit.add_argument(
        "target",
        nargs="?",
        help="Skill name, path or remote source (default: all installed).",
    )
    _ = audit.add_argument(
        "--skill",
        help="Select one skill from a multi-skill remote source.",
    )
    _ = audit.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore the cached remote audit and fetch a fresh one.",
    )
    _ = audit.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON.",
    )
    return parser


def run(
    argv: Sequence[str] | None = None,
    settings: EnvSettings | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    request = parse_request(args)
    services = build_services(
        settings if settings is not None else EnvSettings.from_env()
    )
    try:
        return dispatch(request, services)
    except (SkillctlError, OSError) as exc:
        print(f"skillctl: error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def dispatch(request: Request, services: Services) -> int:
    """Route a typed request to its command handler."""
    match request:
        case InstallRequest():
            return _cmd_install(request, services)
        case EnableRequest():
            return _cmd_enable(request, services)
        case DisableRequest():
            return _cmd_disable(request, services)
        case ListRequest():
            return _cmd_list(request, services)
        case ShowRequest():
            return _cmd_show(request, services)
        case SearchRequest():
            return _cmd_search(request, services)
        case AuditRequest():
            return _cmd_audit(request, services)


def _cmd_install(request: InstallRequest, services: Services) -> int:
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    results = services.install.execute(
        request.source,
        name=request.name,
        force=request.force,
        skill=request.skill,
        all_skills=request.all_skills,
        preview=request.preview,
        allow_risky=request.allow_risky,
        enable_audit=not request.no_audit,
        chooser=_interactive_chooser if interactive else None,
        confirm=_confirm_risk if interactive else None,
    )
    if request.preview:
        if request.as_json:
            if len(results) == 1 and results[0].details is not None:
                print(render_details_json(results[0].details))
            else:
                payload = [
                    skill_details_payload(result.details)
                    for result in results
                    if result.details is not None
                ]
                print(json.dumps(payload, indent=2))
            return 0
        rendered = [
            render_details(result.details)
            for result in results
            if result.details is not None
        ]
        if rendered:
            print("\n\n".join(rendered))
        return 0
    if request.as_json:
        print(install_results_json(results))
        return 0
    for result in results:
        verb = "installed" if result.created else "already installed"
        print(f"{verb}: {result.skill.name} -> {result.skill.source}")
        security = result.security
        print(
            f"  security: {security.overall.value} "
            + f"(remote: {security.remote.value}, "
            + f"local: {security.local.value})"
        )
    return 0


def _cmd_enable(request: EnableRequest, services: Services) -> int:
    result = services.enable.execute(request.name)
    if not result.changed:
        print(f"{result.skill.name} is already enabled")
        return 0
    print(f"enabled: {result.skill.name} -> {result.skill.source}")
    return 0


def _cmd_disable(request: DisableRequest, services: Services) -> int:
    result = services.disable.execute(request.name)
    if not result.changed:
        print(f"{result.skill.name} is already disabled")
        return 0
    print(f"disabled: {result.skill.name} (source kept at {result.skill.source})")
    return 0


def _cmd_list(request: ListRequest, services: Services) -> int:
    views = services.list_skills.execute()
    selected = _select(views, request)
    if request.as_json:
        print(render_json(selected))
        return 0
    color = use_color(sys.stdout, request.no_color)
    if _can_interact(request, selected):
        ToggleSession(
            services.list_skills,
            services.enable,
            services.disable,
            color=color,
        ).run()
        return 0
    print(render_table(selected, numbered=False, color=color))
    return 0


def _cmd_show(request: ShowRequest, services: Services) -> int:
    details = services.show_skill.execute(
        request.target,
        skill=request.skill,
    )
    if request.as_json:
        print(render_details_json(details))
        return 0
    color = use_color(sys.stdout)
    print(render_details(details, full=request.full, color=color))
    return 0


def _cmd_search(request: SearchRequest, services: Services) -> int:
    results = services.search_catalog.execute(
        request.query,
        owner=request.owner,
        limit=request.limit,
    )
    if request.as_json:
        print(render_search_json(results))
        return 0
    color = use_color(sys.stdout)
    print(render_search_table(results, color=color))
    return 0


def _cmd_audit(request: AuditRequest, services: Services) -> int:
    if request.target is not None:
        result = services.audit_skill.execute(
            request.target,
            skill=request.skill,
            refresh=request.refresh,
        )
        if request.as_json:
            print(render_audit_json(result))
        else:
            color = use_color(sys.stdout)
            print(render_audit_report(result, color=color))
        return 0
    views = services.list_skills.execute()
    results: list[AuditResult] = []
    failures: list[str] = []
    for view in views:
        if view.source is None or not view.source.is_dir():
            continue
        if not _is_valid_skill_name(view.name):
            continue
        try:
            results.append(
                services.audit_skill.execute(
                    view.name,
                    refresh=request.refresh,
                )
            )
        except SkillctlError as exc:
            failures.append(f"{view.name}: {exc}")
    for failure in failures:
        print(f"skillctl: warning: {failure}", file=sys.stderr)
    if request.as_json:
        print(audit_results_json(results))
    else:
        color = use_color(sys.stdout)
        print(render_audit_table(results, color=color))
    return 1 if failures else 0


def _select(
    views: Sequence[SkillView],
    request: ListRequest,
) -> list[SkillView]:
    if request.enabled:
        return [view for view in views if view.status is SkillStatus.ENABLED]
    if request.disabled:
        return [view for view in views if view.status is SkillStatus.DISABLED]
    return list(views)


def _can_interact(
    request: ListRequest,
    views: Sequence[SkillView],
) -> bool:
    if request.as_json or request.no_interactive:
        return False
    if request.enabled or request.disabled:
        return False
    if not views:
        return False
    return sys.stdin.isatty() and sys.stdout.isatty()


def _is_valid_skill_name(raw: str) -> bool:
    try:
        _ = SkillName.parse(raw)
    except InvalidSkillNameError:
        return False
    return True


def _interactive_chooser(
    candidates: Sequence[RemoteSkillCandidate],
) -> list[RemoteSkillCandidate]:
    """Prompt the user to select one or more skills from a repository."""
    while True:
        print("Available skills:", file=sys.stderr)
        for index, candidate in enumerate(candidates, start=1):
            print(
                f"  {index}. {candidate.name} ({candidate.id})",
                file=sys.stderr,
            )
        print(
            "Select skills [numbers, 'all', Enter to cancel]: ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        try:
            raw = input()
        except (EOFError, KeyboardInterrupt):
            print(file=sys.stderr)
            return []
        tokens = [token for token in raw.replace(",", " ").split() if token]
        if not tokens:
            return []
        if len(tokens) == 1 and tokens[0].lower() == "all":
            return list(candidates)
        selected: list[RemoteSkillCandidate] = []
        valid = True
        for token in tokens:
            try:
                index = int(token)
            except ValueError:
                print(f"Invalid selection: {token!r}", file=sys.stderr)
                valid = False
                break
            if not 1 <= index <= len(candidates):
                print(
                    f"There is no skill number {index}",
                    file=sys.stderr,
                )
                valid = False
                break
            candidate = candidates[index - 1]
            if candidate not in selected:
                selected.append(candidate)
        if valid:
            return selected


def _confirm_risk(report: SecurityReport) -> bool:
    """Show the security report and ask whether to install anyway."""
    print(file=sys.stderr)
    for line in render_security_block(report, color=False, full=False):
        print(line, file=sys.stderr)
    print(
        f"Security level is {report.overall.value}. Install anyway? [y/N]: ",
        end="",
        file=sys.stderr,
        flush=True,
    )
    try:
        answer = input()
    except (EOFError, KeyboardInterrupt):
        print(file=sys.stderr)
        return False
    return answer.strip().lower() in {"y", "yes"}
