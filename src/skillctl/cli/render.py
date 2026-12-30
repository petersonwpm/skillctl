"""Plain-text and JSON rendering for skill listings, previews and audits."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import TextIO

from skillctl.application.audit_skill import AuditResult
from skillctl.application.install_source import SourceInstallResult
from skillctl.application.ports import CatalogSkill
from skillctl.domain.security import (
    ProviderAudit,
    SecurityFinding,
    SecurityLevel,
    SecurityReport,
)
from skillctl.domain.skill import (
    SkillDetails,
    SkillOrigin,
    SkillStatus,
    SkillView,
)

_COLORS = {
    SkillStatus.ENABLED: "32",
    SkillStatus.DISABLED: "33",
    SkillStatus.BROKEN: "31",
    SkillStatus.CONFLICT: "31",
    SkillStatus.EXTERNAL: "2",
    SkillStatus.OTHER: "2",
}

_LEVEL_COLORS = {
    SecurityLevel.SAFE: "32",
    SecurityLevel.LOW: "36",
    SecurityLevel.MEDIUM: "33",
    SecurityLevel.HIGH: "31",
    SecurityLevel.CRITICAL: "1;31",
    SecurityLevel.UNKNOWN: "2",
    SecurityLevel.PENDING: "2",
}

_DEFAULT_BODY_LINES = 60
_DEFAULT_FINDING_LINES = 20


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
    status_width = max([len("STATUS"), *(len(view.status.value) for view in views)])
    name_width = max([len("NAME"), *(len(view.name) for view in views)])
    security_values = [_security_label(view) for view in views]
    security_width = max([len("SECURITY"), *(len(value) for value in security_values)])
    index_width = len(str(len(views)))
    header = (
        f"{'STATUS':<{status_width}}  {'NAME':<{name_width}}  "
        + f"{'SECURITY':<{security_width}}  SOURCE"
    )
    lines = [f"{'#':>{index_width}}  {header}" if numbered else header]
    for index, view in enumerate(views, start=1):
        status = _paint(
            f"{view.status.value:<{status_width}}",
            _COLORS[view.status],
            color,
        )
        security = _paint_security(
            security_values[index - 1],
            view.security.overall if view.security is not None else None,
            security_width,
            color,
        )
        source = "-" if view.source is None else str(view.source)
        row = f"{status}  {view.name:<{name_width}}  {security}  {source}"
        lines.append(f"{index:>{index_width}}  {row}" if numbered else row)
    return "\n".join(lines)


def render_json(views: Sequence[SkillView]) -> str:
    """Render skills as a stable JSON array."""
    payload = [
        {
            "name": view.name,
            "status": view.status.value,
            "source": None if view.source is None else str(view.source),
            "description": view.description,
            "security": (None if view.security is None else view.security.to_dict()),
        }
        for view in views
    ]
    return json.dumps(payload, indent=2)


def render_details_json(details: SkillDetails) -> str:
    """Render a skill preview as JSON."""
    return json.dumps(skill_details_payload(details), indent=2)


def skill_details_payload(details: SkillDetails) -> dict[str, object]:
    """Convert a skill preview into a JSON-serializable mapping."""
    metadata = details.source.metadata
    return {
        "name": details.name,
        "status": (details.status.value if details.status is not None else None),
        "source": str(details.source.path),
        "origin": origin_payload(details.origin),
        "description": metadata.description,
        "license": metadata.license,
        "compatibility": metadata.compatibility,
        "allowed_tools": list(metadata.allowed_tools),
        "metadata": dict(metadata.metadata),
        "files": [
            {
                "path": entry.path,
                "size": entry.size,
                "symlink": entry.is_symlink,
            }
            for entry in details.files
        ],
        "security": security_report_payload(details.security),
        "body": details.body,
    }


def render_details(
    details: SkillDetails,
    *,
    full: bool = False,
    color: bool = False,
) -> str:
    """Render a human-readable preview of a skill."""
    metadata = details.source.metadata
    status = details.status.value if details.status is not None else "not installed"
    lines = [
        f"Name: {details.name}",
        f"Status: {status}",
        f"Source: {details.source.path}",
        f"Origin: {details.origin.describe()}",
    ]
    if metadata.description:
        lines.append(f"Description: {metadata.description}")
    if metadata.license:
        lines.append(f"License: {metadata.license}")
    if metadata.compatibility:
        lines.append(f"Compatibility: {metadata.compatibility}")
    if metadata.allowed_tools:
        lines.append("Allowed tools: " + ", ".join(metadata.allowed_tools))
    if metadata.metadata:
        lines.append(
            "Metadata: "
            + ", ".join(f"{key}={value}" for key, value in metadata.metadata)
        )
    lines.append("")
    lines.extend(render_security_block(details.security, color=color, full=full))
    lines.append("")
    lines.append(f"Files ({len(details.files)}):")
    if details.files:
        for entry in details.files:
            suffix = " (symlink)" if entry.is_symlink else ""
            lines.append(f"  - {entry.path} ({entry.size} bytes){suffix}")
    else:
        lines.append("  (none)")
    lines.append("")
    lines.append("SKILL.md:")
    body_lines = details.body.rstrip("\n").splitlines()
    if not body_lines:
        lines.append("(empty)")
    elif full or len(body_lines) <= _DEFAULT_BODY_LINES:
        lines.extend(body_lines)
    else:
        lines.extend(body_lines[:_DEFAULT_BODY_LINES])
        remaining = len(body_lines) - _DEFAULT_BODY_LINES
        lines.append(f"... ({remaining} more lines; use --full to show everything)")
    return "\n".join(lines)


def render_security_block(
    report: SecurityReport,
    *,
    color: bool = False,
    full: bool = False,
) -> list[str]:
    """Render the security portion shared by preview and audit output."""
    overall = _paint_level(report.overall, color)
    lines = [
        f"Security: {overall} "
        + f"(remote: {report.remote.value}, local: {report.local.value})"
    ]
    if report.reference:
        lines.append(f"  Reference: {report.reference}")
    if report.audited_at:
        lines.append(f"  Audited at: {report.audited_at}")
    if report.providers:
        lines.append("  Providers:")
        for provider in report.providers:
            lines.append("    - " + _provider_line(provider, color))
    else:
        lines.append("  Providers: none")
    if report.findings:
        lines.append("  Findings:")
        shown = (
            report.findings
            if full or len(report.findings) <= _DEFAULT_FINDING_LINES
            else report.findings[:_DEFAULT_FINDING_LINES]
        )
        for finding in shown:
            lines.append("    - " + _finding_line(finding, color))
        if len(shown) < len(report.findings):
            lines.append(f"    ... ({len(report.findings) - len(shown)} more findings)")
    else:
        lines.append("  Findings: none")
    return lines


def render_audit_report(result: AuditResult, *, color: bool = False) -> str:
    """Render a detailed security report for one skill."""
    lines = [
        f"Name: {result.name}",
        f"Source: {result.source}",
        f"Origin: {result.origin.describe()}",
        "",
    ]
    lines.extend(render_security_block(result.security, color=color, full=True))
    return "\n".join(lines)


def render_audit_json(result: AuditResult) -> str:
    """Render one audit result as JSON."""
    return json.dumps(audit_result_payload(result), indent=2)


def audit_result_payload(result: AuditResult) -> dict[str, object]:
    """Convert an audit result into a JSON-serializable mapping."""
    return {
        "name": result.name,
        "source": str(result.source),
        "origin": origin_payload(result.origin),
        "security": security_report_payload(result.security),
    }


def render_audit_table(
    results: Sequence[AuditResult],
    *,
    color: bool = False,
) -> str:
    """Render a compact table of audit summaries."""
    if not results:
        return "No skills found."
    name_width = max([len("NAME"), *(len(result.name) for result in results)])
    header = (
        f"{'NAME':<{name_width}}  {'OVERALL':<8}  {'REMOTE':<8}  "
        + f"{'LOCAL':<8}  FINDINGS"
    )
    lines = [header]
    for result in results:
        report = result.security
        lines.append(
            f"{result.name:<{name_width}}  "
            + f"{_paint_security_text(report.overall.value, report.overall, 8, color)}  "
            + f"{_paint_security_text(report.remote.value, report.remote, 8, color)}  "
            + f"{_paint_security_text(report.local.value, report.local, 8, color)}  "
            + f"{len(report.findings)}"
        )
    return "\n".join(lines)


def audit_results_json(results: Sequence[AuditResult]) -> str:
    """Render audit results as a JSON array."""
    return json.dumps([audit_result_payload(result) for result in results], indent=2)


def render_search_table(
    results: Sequence[CatalogSkill],
    *,
    color: bool = False,
) -> str:
    """Render skills.sh search results as a table."""
    if not results:
        return "No skills found."
    installs = [str(result.installs) for result in results]
    installs_width = max([len("INSTALLS"), *(len(value) for value in installs)])
    name_width = max([len("NAME"), *(len(result.name) for result in results)])
    header = f"{'INSTALLS':>{installs_width}}  {'NAME':<{name_width}}  ID"
    lines = [header]
    for result, count in zip(results, installs, strict=True):
        name = _paint(result.name, "36", color) if color else result.name
        padding = " " * max(0, name_width - len(result.name))
        lines.append(f"{count:>{installs_width}}  {name}{padding}  {result.id}")
    return "\n".join(lines)


def render_search_json(results: Sequence[CatalogSkill]) -> str:
    """Render search results as JSON."""
    payload = [
        {
            "id": result.id,
            "name": result.name,
            "source": result.source,
            "installs": result.installs,
            "url": result.url,
        }
        for result in results
    ]
    return json.dumps(payload, indent=2)


def install_results_json(results: Sequence[SourceInstallResult]) -> str:
    """Render normal install outcomes as JSON."""
    payload = [
        {
            "name": result.skill.name.value,
            "source": str(result.skill.source),
            "origin": origin_payload(result.origin),
            "created": result.created,
            "preview": result.preview,
            "security": security_report_payload(result.security),
        }
        for result in results
    ]
    return json.dumps(payload, indent=2)


def origin_payload(origin: SkillOrigin) -> dict[str, object]:
    """Serialize a skill origin with all fields present."""
    return {
        "kind": origin.kind.value,
        "repo": origin.repo,
        "path": origin.path,
        "ref": origin.ref,
        "commit": origin.commit,
        "skills_sh_id": origin.skills_sh_id,
        "url": origin.url,
        "label": origin.describe(),
    }


def security_report_payload(report: SecurityReport) -> dict[str, object]:
    """Serialize a full security report."""
    return {
        "overall": report.overall.value,
        "remote": report.remote.value,
        "local": report.local.value,
        "reference": report.reference,
        "audited_at": report.audited_at,
        "providers": [provider_payload(provider) for provider in report.providers],
        "findings": [finding_payload(finding) for finding in report.findings],
    }


def provider_payload(provider: ProviderAudit) -> dict[str, object]:
    """Serialize one provider audit."""
    return {
        "provider": provider.provider,
        "slug": provider.slug,
        "status": provider.status,
        "level": provider.level.value,
        "risk_level": (
            provider.risk_level.value if provider.risk_level is not None else None
        ),
        "summary": provider.summary,
        "categories": list(provider.categories),
        "audited_at": provider.audited_at,
        "url": provider.url,
    }


def finding_payload(finding: SecurityFinding) -> dict[str, object]:
    """Serialize one local security finding."""
    return {
        "rule": finding.rule,
        "severity": finding.severity.value,
        "message": finding.message,
        "location": finding.location,
    }


def _security_label(view: SkillView) -> str:
    if view.security is None:
        return "-"
    return view.security.overall.value


def _provider_line(provider: ProviderAudit, color: bool) -> str:
    level = _paint_level(provider.level, color)
    risk = f" [{provider.risk_level.value}]" if provider.risk_level is not None else ""
    line = f"{provider.provider}: {provider.status} ({level}){risk}"
    if provider.summary:
        line += f" - {provider.summary}"
    if provider.categories:
        line += f" [{', '.join(provider.categories)}]"
    if provider.url:
        line += f" ({provider.url})"
    return line


def _finding_line(finding: SecurityFinding, color: bool) -> str:
    severity = _paint_level(finding.severity, color)
    location = f" {finding.location}:" if finding.location else ""
    return f"[{severity}]{location} {finding.rule} - {finding.message}"


def _paint(text: str, code: str, enabled: bool) -> str:
    if not enabled:
        return text
    return f"\x1b[{code}m{text}\x1b[0m"


def _paint_level(level: SecurityLevel, enabled: bool) -> str:
    return _paint(level.value, _LEVEL_COLORS[level], enabled)


def _paint_security(
    text: str,
    level: SecurityLevel | None,
    width: int,
    color: bool,
) -> str:
    padded = f"{text:<{width}}"
    if not color or level is None:
        return padded
    return _paint(padded, _LEVEL_COLORS[level], True)


def _paint_security_text(
    text: str,
    level: SecurityLevel,
    width: int,
    color: bool,
) -> str:
    if not color:
        return f"{text:<{width}}"
    return _paint(
        f"{text:<{width}}",
        _LEVEL_COLORS[level],
        True,
    )
