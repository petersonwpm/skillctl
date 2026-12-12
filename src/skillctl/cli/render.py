"""Plain-text and JSON rendering for skill listings."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import TextIO

from skillctl.domain.skill import SkillStatus, SkillView

_COLORS = {
    SkillStatus.ENABLED: "32",
    SkillStatus.DISABLED: "33",
    SkillStatus.BROKEN: "31",
    SkillStatus.CONFLICT: "31",
    SkillStatus.EXTERNAL: "2",
    SkillStatus.OTHER: "2",
}


def use_color(stream: TextIO, disabled: bool = False) -> bool:
    """Decide whether ANSI colors are appropriate for a stream."""
    if disabled:
        return False
    if os.environ.get("NO_COLOR"):
        return False
    return stream.isatty()


def render_table(
    views: Sequence[SkillView],
    *,
    numbered: bool = False,
    color: bool = False,
) -> str:
    """Render skills as an aligned table."""
    if not views:
        return "No skills found."
    status_width = max(len(view.status.value) for view in views)
    name_width = max(len(view.name) for view in views)
    index_width = len(str(len(views)))
    header = f"{'STATUS':<{status_width}}  {'NAME':<{name_width}}  SOURCE"
    lines = [f"{'#':>{index_width}}  {header}" if numbered else header]
    for index, view in enumerate(views, start=1):
        status = _paint(
            f"{view.status.value:<{status_width}}",
            _COLORS[view.status],
            color,
        )
        source = "-" if view.source is None else str(view.source)
        row = f"{status}  {view.name:<{name_width}}  {source}"
        lines.append(f"{index:>{index_width}}  {row}" if numbered else row)
    return "\n".join(lines)


def render_json(views: Sequence[SkillView]) -> str:
    """Render skills as a stable JSON array."""
    payload = [
        {
            "name": view.name,
            "status": view.status.value,
            "source": None if view.source is None else str(view.source),
        }
        for view in views
    ]
    return json.dumps(payload, indent=2)


def _paint(text: str, code: str, enabled: bool) -> str:
    if not enabled:
        return text
    return f"\x1b[{code}m{text}\x1b[0m"
