"""Small parser for the YAML-ish frontmatter used by ``SKILL.md`` files."""

from __future__ import annotations

import re
from dataclasses import dataclass

from skillctl.domain.skill import SkillMetadata

_KEY = re.compile(r"^([A-Za-z0-9_-]+):(?:\s*(.*))?$")
_CHILD_KEY = re.compile(r"^([A-Za-z0-9_.-]+):\s*(.*)$")
_TOOL_TOKEN = re.compile(r"[^\s,()]+(?:\([^)]*\))?")


@dataclass(frozen=True, slots=True)
class Frontmatter:
    """Parsed frontmatter fields, nested metadata and remaining body."""

    values: dict[str, str]
    metadata: dict[str, str]
    body: str


def parse_frontmatter(text: str) -> Frontmatter:
    """Split ``text`` into frontmatter fields and markdown body."""
    cleaned = text.lstrip("\ufeff")
    lines = cleaned.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return Frontmatter(values={}, metadata={}, body=cleaned)
    closing: int | None = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            closing = index
            break
    if closing is None:
        return Frontmatter(values={}, metadata={}, body=cleaned)
    header = [line.rstrip("\r\n") for line in lines[1:closing]]
    body = "".join(lines[closing + 1 :]).lstrip("\r\n")
    values: dict[str, str] = {}
    metadata: dict[str, str] = {}
    index = 0
    while index < len(header):
        line = header[index]
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        if line[0] in " \t":
            index += 1
            continue
        match = _KEY.match(line)
        if match is None:
            index += 1
            continue
        key = match.group(1)
        raw_value = (match.group(2) or "").strip()
        index += 1
        if raw_value in {"|", ">", "|-", ">-", "|+", ">+"}:
            block, index = _collect_indented(header, index)
            values[key] = _render_block(block, folded=raw_value.startswith(">"))
            continue
        if raw_value:
            values[key] = _unquote(raw_value)
            continue
        children, index = _collect_indented(header, index)
        if key == "metadata":
            for child in children:
                stripped = child.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                child_match = _CHILD_KEY.match(stripped)
                if child_match is not None:
                    metadata[child_match.group(1)] = _unquote(
                        child_match.group(2).strip()
                    )
            continue
        items: list[str] = []
        for child in children:
            stripped = child.strip()
            if stripped == "-":
                items.append("")
            elif stripped.startswith("- "):
                items.append(_unquote(stripped[2:].strip()))
        if items:
            values[key] = ", ".join(items)
    return Frontmatter(values=values, metadata=metadata, body=body)


def metadata_from_frontmatter(document: Frontmatter) -> SkillMetadata:
    """Build the domain metadata projection from parsed frontmatter."""
    allowed_raw = document.values.get("allowed-tools") or document.values.get(
        "allowed_tools"
    )
    return SkillMetadata(
        description=_optional(document.values.get("description")),
        license=_optional(document.values.get("license")),
        compatibility=_optional(document.values.get("compatibility")),
        allowed_tools=parse_allowed_tools(allowed_raw),
        metadata=tuple(document.metadata.items()),
    )


def parse_allowed_tools(raw: str | None) -> tuple[str, ...]:
    """Parse inline lists or whitespace/comma separated tool names."""
    if raw is None:
        return ()
    value = raw.strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    return tuple(
        token
        for match in _TOOL_TOKEN.finditer(value)
        if (token := match.group(0).strip("\"'"))
    )


def _collect_indented(lines: list[str], start: int) -> tuple[list[str], int]:
    collected: list[str] = []
    index = start
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            collected.append("")
            index += 1
            continue
        if line[0] in " \t":
            collected.append(line)
            index += 1
            continue
        break
    return collected, index


def _render_block(lines: list[str], *, folded: bool) -> str:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return ""
    indent = min(len(line) - len(line.lstrip()) for line in non_empty)
    stripped = [line[indent:] if len(line) >= indent else "" for line in lines]
    if folded:
        return " ".join(part.strip() for part in stripped if part.strip())
    return "\n".join(stripped).strip()


def _unquote(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1]
    return text


def _optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
