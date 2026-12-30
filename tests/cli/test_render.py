import io
import json
from pathlib import Path

from skillctl.cli.render import render_json, render_table, use_color
from skillctl.domain.skill import SkillStatus, SkillView

VIEWS = [
    SkillView("demo", Path("/src/demo"), SkillStatus.ENABLED),
    SkillView("off", None, SkillStatus.DISABLED),
]


def test_table_has_header_and_rows():
    table = render_table(VIEWS)

    assert "STATUS" in table
    assert "SOURCE" in table
    assert "enabled" in table
    assert "demo" in table
    assert "/src/demo" in table
    assert "disabled" in table
    assert "-" in table


def test_numbered_table_starts_with_indexes():
    lines = render_table(VIEWS, numbered=True).splitlines()

    assert lines[0].startswith("#")
    assert lines[1].startswith("1")
    assert lines[2].startswith("2")


def test_empty_table_has_message():
    assert render_table([]) == "No skills found."


def test_json_contains_status_and_source():
    payload = json.loads(render_json(VIEWS))

    assert payload == [
        {
            "name": "demo",
            "status": "enabled",
            "source": "/src/demo",
            "description": None,
            "security": None,
        },
        {
            "name": "off",
            "status": "disabled",
            "source": None,
            "description": None,
            "security": None,
        },
    ]


def test_colors_are_emitted_when_requested():
    assert "\x1b[32m" in render_table(VIEWS, color=True)


def test_use_color_honors_terminal_and_no_color(monkeypatch):
    class FakeTty(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.delenv("NO_COLOR", raising=False)
    assert use_color(FakeTty()) is True

    monkeypatch.setenv("NO_COLOR", "1")
    assert use_color(FakeTty()) is False

    monkeypatch.delenv("NO_COLOR")
    assert use_color(FakeTty(), disabled=True) is False
