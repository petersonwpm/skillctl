"""Errors raised by the skill domain and its use cases."""

from __future__ import annotations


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
