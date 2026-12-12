"""Interactive enable/disable loop for ``skillctl list``."""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from skillctl.application.disable_skill import DisableSkill
from skillctl.application.enable_skill import EnableSkill
from skillctl.application.list_skills import ListSkills
from skillctl.cli.render import render_table
from skillctl.domain.errors import SkillctlError
from skillctl.domain.skill import SkillStatus, SkillView

InputFn = Callable[[], str]


class ToggleSession:
    """Repeatedly render the listing and toggle skills selected by number."""

    _list_skills: ListSkills
    _enable: EnableSkill
    _disable: DisableSkill
    _input: InputFn
    _output: TextIO
    _color: bool

    def __init__(
        self,
        list_skills: ListSkills,
        enable: EnableSkill,
        disable: DisableSkill,
        *,
        input_fn: InputFn = input,
        output: TextIO = sys.stdout,
        color: bool = False,
    ) -> None:
        self._list_skills = list_skills
        self._enable = enable
        self._disable = disable
        self._input = input_fn
        self._output = output
        self._color = color

    def run(self) -> None:
        while True:
            views = self._list_skills.execute()
            print(
                render_table(views, numbered=True, color=self._color),
                file=self._output,
            )
            raw = self._read()
            if raw is None:
                return
            tokens = raw.split()
            if not tokens:
                return
            for token in tokens:
                self._toggle(token, views)

    def _read(self) -> str | None:
        print(
            "\nToggle [numbers, Enter to quit]: ",
            end="",
            file=self._output,
            flush=True,
        )
        try:
            return self._input()
        except (EOFError, KeyboardInterrupt):
            print(file=self._output)
            return None

    def _toggle(self, token: str, views: Sequence[SkillView]) -> None:
        try:
            index = int(token)
        except ValueError:
            self._warn(f"{token!r} is not a number")
            return
        if not 1 <= index <= len(views):
            self._warn(f"there is no skill number {index}")
            return
        self._apply(views[index - 1])

    def _apply(self, view: SkillView) -> None:
        try:
            self._toggle_use_case(view)
        except SkillctlError as exc:
            self._warn(str(exc))

    def _toggle_use_case(self, view: SkillView) -> None:
        match view.status:
            case SkillStatus.ENABLED:
                _ = self._disable.execute(view.name)
                self._info(f"disabled {view.name}")
            case SkillStatus.DISABLED:
                _ = self._enable.execute(view.name)
                self._info(f"enabled {view.name}")
            case SkillStatus.BROKEN:
                _ = self._disable.execute(view.name)
                self._info(f"disabled broken link {view.name}")
            case SkillStatus.EXTERNAL:
                self._warn("external skills are not managed by skillctl")
            case SkillStatus.CONFLICT:
                self._warn("conflicting entry; reinstall it with --force to repair")
            case SkillStatus.OTHER:
                self._warn("entry is not a managed skill link")

    def _info(self, message: str) -> None:
        print(f"  * {message}", file=self._output)

    def _warn(self, message: str) -> None:
        print(f"  ! {message}", file=self._output)
