"""Errors raised by the skill domain and its use cases."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from skillctl.domain.security import SecurityReport


class SkillctlError(Exception):
    """Base class for expected skillctl failures."""


class InvalidSkillNameError(SkillctlError):
    """Raised when a skill name is not a safe, portable directory name."""


class InvalidSkillError(SkillctlError):
    """Raised when a source directory is not a valid Agent Skill."""


class SkillNotFoundError(SkillctlError):
    """Raised when a skill is unknown to both the registry and the skill home."""


class SkillConflictError(SkillctlError):
    """Raised when an operation would overwrite a different skill entry."""


class ExternalSkillError(SkillctlError):
    """Raised when an operation targets an entry skillctl does not manage."""


class RegistryError(SkillctlError):
    """Raised when the registry cannot be read or written safely."""


class InvalidSourceError(SkillctlError):
    """Raised when a skill source specification cannot be parsed."""


class UnsupportedSourceError(SkillctlError):
    """Raised for source kinds that skillctl cannot install yet."""


class RemoteSourceError(SkillctlError):
    """Raised when a remote skill cannot be resolved or downloaded."""


class CatalogError(SkillctlError):
    """Raised when the skills.sh catalog cannot be queried."""


class AmbiguousSkillError(SkillctlError):
    """Raised when a source contains several skills and none was selected."""

    candidates: tuple[str, ...]

    def __init__(self, message: str, candidates: Sequence[str]) -> None:
        super().__init__(message)
        self.candidates = tuple(candidates)


class RiskySkillError(SkillctlError):
    """Raised when a skill's security level blocks installation."""

    report: SecurityReport

    def __init__(self, message: str, report: SecurityReport) -> None:
        super().__init__(message)
        self.report = report
