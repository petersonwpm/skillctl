"""Environment-driven runtime paths."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_STATE_DIR_NAME = "skillctl"


@dataclass(frozen=True, slots=True)
class EnvSettings:
    """Concrete paths derived from SKILL_HOME and the XDG state directory."""

    skill_home: Path
    state_dir: Path

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "EnvSettings":
        env = os.environ if environ is None else environ
        return cls(skill_home=_skill_home(env), state_dir=_state_dir(env))


def _skill_home(env: Mapping[str, str]) -> Path:
    override = _read_path(env, "SKILL_HOME")
    if override is not None:
        return override
    return _home(env) / ".agents" / "skills"


def _state_dir(env: Mapping[str, str]) -> Path:
    override = _read_path(env, "SKILLCTL_STATE_DIR")
    if override is not None:
        return override
    xdg = _read_path(env, "XDG_STATE_HOME")
    if xdg is not None:
        return xdg / _STATE_DIR_NAME
    return _home(env) / ".local" / "state" / _STATE_DIR_NAME


def _home(env: Mapping[str, str]) -> Path:
    raw = env.get("HOME", "").strip()
    if not raw:
        return Path.home()
    return Path(raw).expanduser()


def _read_path(env: Mapping[str, str], key: str) -> Path | None:
    raw = env.get(key, "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()
