"""Command line entry point and composition root."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from skillctl.adapters.filesystem_home import FileSystemSkillHome
from skillctl.adapters.json_registry import JsonRegistry
from skillctl.adapters.settings import EnvSettings
from skillctl.adapters.skill_source import MarkdownSkillSourceInspector
from skillctl.application.disable_skill import DisableSkill
from skillctl.application.enable_skill import EnableSkill
from skillctl.application.install_skill import InstallSkill
from skillctl.application.list_skills import ListSkills
from skillctl.cli.args import (
    DisableRequest,
    EnableRequest,
    InstallRequest,
    ListRequest,
    Request,
    parse_request,
)
from skillctl.cli.interactive import ToggleSession
from skillctl.cli.render import render_json, render_table, use_color
from skillctl.domain.errors import SkillctlError
from skillctl.domain.skill import SkillStatus, SkillView


@dataclass(frozen=True, slots=True)
class Services:
    install: InstallSkill
    enable: EnableSkill
    disable: DisableSkill
    list_skills: ListSkills


def build_services(settings: EnvSettings) -> Services:
    home = FileSystemSkillHome(settings.skill_home)
    registry = JsonRegistry(settings.state_dir / "registry.json")
    inspector = MarkdownSkillSourceInspector()
    return Services(
        install=InstallSkill(home, registry, inspector),
        enable=EnableSkill(home, registry, inspector),
        disable=DisableSkill(home, registry),
        list_skills=ListSkills(home, registry),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skillctl",
        description="Manage Agent Skills through symlinks in a skill home.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    install = subparsers.add_parser(
        "install",
        help="Link a local skill directory into the skill home.",
    )
    _ = install.add_argument("path", help="Path to the skill directory.")
    _ = install.add_argument(
        "--name",
        help="Override the skill name (default: SKILL.md frontmatter or directory name).",
    )
    _ = install.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing link with the same name.",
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


def _cmd_install(request: InstallRequest, services: Services) -> int:
    result = services.install.execute(
        request.path,
        name=request.name,
        force=request.force,
    )
    verb = "installed" if result.created else "already installed"
    print(f"{verb}: {result.skill.name} -> {result.skill.source}")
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
