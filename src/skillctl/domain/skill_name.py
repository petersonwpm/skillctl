"""Validated names for Agent Skills."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import override

from skillctl.domain.errors import InvalidSkillNameError

# One leading alphanumeric, one trailing alphanumeric, up to 64 characters total.
_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?$")


@dataclass(frozen=True, slots=True, order=True)
class SkillName:
    """A portable, filesystem-safe Agent Skill name."""

    value: str

    def __post_init__(self) -> None:
        candidate = self.value.strip()
        if not candidate:
            raise InvalidSkillNameError("skill name must not be empty")
        if _PATTERN.fullmatch(candidate) is None:
            raise InvalidSkillNameError(
                f"invalid skill name {self.value!r}: use lowercase letters, digits, "
                + "dots, underscores or hyphens, starting and ending with a letter or digit"
            )
        if candidate != self.value:
            object.__setattr__(self, "value", candidate)

    @classmethod
    def parse(cls, raw: str) -> SkillName:
        """Build a name from user input, trimming surrounding whitespace."""
        return cls(raw)

    @override
    def __str__(self) -> str:
        return self.value
