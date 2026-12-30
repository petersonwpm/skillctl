"""Typed command requests translated from argparse namespaces."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import cast


@dataclass(frozen=True, slots=True)
class InstallRequest:
    """Arguments for the ``install`` command."""

    source: str
    name: str | None
    force: bool
    preview: bool
    as_json: bool
    skill: str | None
    all_skills: bool
    allow_risky: bool
    no_audit: bool


@dataclass(frozen=True, slots=True)
class EnableRequest:
    """Arguments for the ``enable`` command."""

    name: str


@dataclass(frozen=True, slots=True)
class DisableRequest:
    """Arguments for the ``disable`` command."""

    name: str


@dataclass(frozen=True, slots=True)
class ListRequest:
    """Arguments for the ``list`` command."""

    as_json: bool
    no_interactive: bool
    no_color: bool
    enabled: bool
    disabled: bool


@dataclass(frozen=True, slots=True)
class ShowRequest:
    """Arguments for the ``show`` command."""

    target: str
    full: bool
    as_json: bool
    skill: str | None


@dataclass(frozen=True, slots=True)
class SearchRequest:
    """Arguments for the ``search`` command."""

    query: str
    owner: str | None
    as_json: bool
    limit: int


@dataclass(frozen=True, slots=True)
class AuditRequest:
    """Arguments for the ``audit`` command."""

    target: str | None
    refresh: bool
    as_json: bool
    skill: str | None


Request = (
    InstallRequest
    | EnableRequest
    | DisableRequest
    | ListRequest
    | ShowRequest
    | SearchRequest
    | AuditRequest
)


def parse_request(args: argparse.Namespace) -> Request:
    """Translate the untyped argparse result into a typed request."""
    command = cast(str, args.command)
    match command:
        case "install":
            return _install_request(args)
        case "enable":
            return EnableRequest(name=cast(str, args.name))
        case "disable":
            return DisableRequest(name=cast(str, args.name))
        case "list":
            return _list_request(args)
        case "show":
            return _show_request(args)
        case "search":
            return _search_request(args)
        case "audit":
            return _audit_request(args)
        case _:
            raise ValueError(f"unknown command: {command}")


def _install_request(args: argparse.Namespace) -> InstallRequest:
    return InstallRequest(
        source=cast(str, args.source),
        name=cast(str | None, args.name),
        force=cast(bool, args.force),
        preview=cast(bool, args.preview),
        as_json=cast(bool, args.json),
        skill=cast(str | None, args.skill),
        all_skills=cast(bool, args.all_skills),
        allow_risky=cast(bool, args.allow_risky),
        no_audit=cast(bool, args.no_audit),
    )


def _list_request(args: argparse.Namespace) -> ListRequest:
    return ListRequest(
        as_json=cast(bool, args.json),
        no_interactive=cast(bool, args.no_interactive),
        no_color=cast(bool, args.no_color),
        enabled=cast(bool, args.enabled),
        disabled=cast(bool, args.disabled),
    )


def _show_request(args: argparse.Namespace) -> ShowRequest:
    return ShowRequest(
        target=cast(str, args.target),
        full=cast(bool, args.full),
        as_json=cast(bool, args.json),
        skill=cast(str | None, args.skill),
    )


def _search_request(args: argparse.Namespace) -> SearchRequest:
    return SearchRequest(
        query=cast(str, args.query),
        owner=cast(str | None, args.owner),
        as_json=cast(bool, args.json),
        limit=cast(int, args.limit),
    )


def _audit_request(args: argparse.Namespace) -> AuditRequest:
    return AuditRequest(
        target=cast(str | None, args.target),
        refresh=cast(bool, args.refresh),
        as_json=cast(bool, args.json),
        skill=cast(str | None, args.skill),
    )
