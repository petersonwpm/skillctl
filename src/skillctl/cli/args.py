"""Typed command requests translated from argparse namespaces."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import cast


@dataclass(frozen=True, slots=True)
class InstallRequest:
    """Arguments for the ``install`` command."""

    path: str
    name: str | None
    force: bool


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


Request = InstallRequest | EnableRequest | DisableRequest | ListRequest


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
        case _:
            raise ValueError(f"unknown command: {command}")


def _install_request(args: argparse.Namespace) -> InstallRequest:
    return InstallRequest(
        path=cast(str, args.path),
        name=cast(str | None, args.name),
        force=cast(bool, args.force),
    )


def _list_request(args: argparse.Namespace) -> ListRequest:
    return ListRequest(
        as_json=cast(bool, args.json),
        no_interactive=cast(bool, args.no_interactive),
        no_color=cast(bool, args.no_color),
        enabled=cast(bool, args.enabled),
        disabled=cast(bool, args.disabled),
    )
