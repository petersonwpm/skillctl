"""Heuristic static analysis of a skill directory."""

from __future__ import annotations

import os
import re
from pathlib import Path

from skillctl.domain.security import (
    LocalScanResult,
    SecurityFinding,
    SecurityLevel,
    worst_level,
)

_IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
}
_SCRIPT_SUFFIXES = {
    ".sh",
    ".bash",
    ".zsh",
    ".fish",
    ".ps1",
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".rb",
    ".pl",
}
_MAX_FILES = 2000
_MAX_TEXT_BYTES = 512 * 1024
_MAX_LARGE_FILE_BYTES = 1024 * 1024
_MAX_FINDINGS = 100
_MAX_LINE_LENGTH = 20_000

_HIDDEN_RANGES = (
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x2069),
    (0xFEFF, 0xFEFF),
    (0xE0000, 0xE007F),
)

_PATTERNS: tuple[tuple[str, SecurityLevel, re.Pattern[str], str], ...] = (
    (
        "remote-code-execution",
        SecurityLevel.HIGH,
        re.compile(r"(?i)\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:ba)?sh\b"),
        "downloads and executes remote code",
    ),
    (
        "remote-code-execution",
        SecurityLevel.HIGH,
        re.compile(r"(?i)\b(?:ba)?sh\s+<\(\s*(?:curl|wget)\b"),
        "executes output from a remote download",
    ),
    (
        "destructive-command",
        SecurityLevel.CRITICAL,
        re.compile(
            r"(?i)\brm\s+-[a-z]*(?:r[a-z]*f|f[a-z]*r)[a-z]*\s+"
            + r"(?:/(?:\*|\s|$)|\*|~(?:\s|/|$)|\$HOME\b)"
        ),
        "destructive recursive delete of a top-level path",
    ),
    (
        "destructive-command",
        SecurityLevel.CRITICAL,
        re.compile(r"(?i)\bmkfs(?:\.[a-z0-9]+)?\b"),
        "formats a filesystem",
    ),
    (
        "privilege-escalation",
        SecurityLevel.MEDIUM,
        re.compile(r"(?i)\bsudo\b|\bchmod\s+777\b"),
        "requests elevated privileges or unsafe permissions",
    ),
    (
        "credential-access",
        SecurityLevel.MEDIUM,
        re.compile(
            r"(?i)(?:~|\$HOME)/\.ssh\b|id_rsa\b|\.aws/credentials\b|"
            + r"AWS_SECRET_ACCESS_KEY\b|GITHUB_TOKEN\b|GH_TOKEN\b|"
            + r"\bgh\s+auth\s+token\b|(?<![\w.])\.env\b"
        ),
        "references credentials or secret stores",
    ),
    (
        "prompt-override",
        SecurityLevel.MEDIUM,
        re.compile(
            r"(?i)\b(?:ignore|disregard)\s+(?:all\s+)?(?:previous|prior)\s+instructions\b"
        ),
        "asks an agent to ignore previous instructions",
    ),
    (
        "network-access",
        SecurityLevel.LOW,
        re.compile(
            r"(?i)\b(?:curl|wget|Invoke-WebRequest)\b|\bfetch\s*\(|"
            + r"\brequests\.(?:get|post)\b|\burllib\b"
        ),
        "accesses the network",
    ),
    (
        "package-install",
        SecurityLevel.LOW,
        re.compile(
            r"(?i)\b(?:npm\s+(?:install|i)\s+-g|pnpm\s+add\s+-g|"
            + r"pip\s+install|brew\s+install)\b"
        ),
        "installs packages",
    ),
)


class HeuristicSkillScanner:
    """Scan a skill for common risk indicators without executing anything."""

    def scan(self, path: Path) -> LocalScanResult:
        root = Path(path).expanduser().resolve()
        findings: list[SecurityFinding] = []
        seen: set[tuple[str, str, str | None]] = set()
        file_count = 0
        stack: list[Path] = [root]
        while stack and len(findings) < _MAX_FINDINGS:
            directory = stack.pop()
            try:
                with os.scandir(directory) as iterator:
                    children = sorted(iterator, key=lambda entry: entry.name)
            except OSError:
                continue
            for child in children:
                if len(findings) >= _MAX_FINDINGS:
                    break
                try:
                    if child.is_symlink():
                        _check_symlink(root, Path(child.path), findings, seen)
                        continue
                    if child.is_dir(follow_symlinks=False):
                        if child.name not in _IGNORED_DIRS:
                            stack.append(Path(child.path))
                        continue
                    if not child.is_file(follow_symlinks=False):
                        continue
                    file_count += 1
                    if file_count > _MAX_FILES:
                        _add(
                            findings,
                            seen,
                            SecurityFinding(
                                rule="too-many-files",
                                severity=SecurityLevel.LOW,
                                message=f"skill has more than {_MAX_FILES} files; scan truncated",
                            ),
                        )
                        stack.clear()
                        break
                    _scan_file(root, Path(child.path), findings, seen)
                except OSError:
                    continue
        level = (
            worst_level(*(finding.severity for finding in findings))
            if findings
            else SecurityLevel.SAFE
        )
        return LocalScanResult(level=level, findings=tuple(findings[:_MAX_FINDINGS]))


def _check_symlink(
    root: Path,
    path: Path,
    findings: list[SecurityFinding],
    seen: set[tuple[str, str, str | None]],
) -> None:
    try:
        target = path.resolve()
    except OSError:
        target = path
    if not target.is_relative_to(root):
        _add(
            findings,
            seen,
            SecurityFinding(
                rule="symlink-escape",
                severity=SecurityLevel.HIGH,
                message=f"symlink points outside the skill directory ({target})",
                location=path.relative_to(root).as_posix(),
            ),
        )


def _scan_file(
    root: Path,
    path: Path,
    findings: list[SecurityFinding],
    seen: set[tuple[str, str, str | None]],
) -> None:
    relative = path.relative_to(root).as_posix()
    try:
        stat = path.stat()
    except OSError:
        return
    if stat.st_size > _MAX_LARGE_FILE_BYTES:
        _add(
            findings,
            seen,
            SecurityFinding(
                rule="large-file",
                severity=SecurityLevel.LOW,
                message=f"file is larger than 1 MiB ({stat.st_size} bytes)",
                location=relative,
            ),
        )
    is_script = path.suffix.lower() in _SCRIPT_SUFFIXES
    if is_script or (stat.st_mode & 0o111):
        _add(
            findings,
            seen,
            SecurityFinding(
                rule="executable-file",
                severity=SecurityLevel.LOW,
                message="skill includes an executable file",
                location=relative,
            ),
        )
    if stat.st_size > _MAX_TEXT_BYTES:
        return
    try:
        data = path.read_bytes()
    except OSError:
        return
    if b"\x00" in data:
        _add(
            findings,
            seen,
            SecurityFinding(
                rule="binary-file",
                severity=SecurityLevel.LOW,
                message="file contains binary data",
                location=relative,
            ),
        )
        return
    text = data.decode("utf-8", errors="replace")
    _scan_text(relative, text, findings, seen)


def _scan_text(
    relative: str,
    text: str,
    findings: list[SecurityFinding],
    seen: set[tuple[str, str, str | None]],
) -> None:
    hidden_index = _find_hidden_character(text)
    if hidden_index is not None:
        codepoint = ord(text[hidden_index])
        line = text.count("\n", 0, hidden_index) + 1
        _add(
            findings,
            seen,
            SecurityFinding(
                rule="hidden-unicode",
                severity=SecurityLevel.HIGH,
                message=f"contains hidden or bidirectional Unicode character U+{codepoint:04X}",
                location=f"{relative}:{line}",
            ),
        )
    for line_number, line in enumerate(text.splitlines(), start=1):
        if len(line) > _MAX_LINE_LENGTH:
            line = line[:_MAX_LINE_LENGTH]
        for rule, severity, pattern, message in _PATTERNS:
            if pattern.search(line) is None:
                continue
            _add(
                findings,
                seen,
                SecurityFinding(
                    rule=rule,
                    severity=severity,
                    message=message,
                    location=f"{relative}:{line_number}",
                ),
            )


def _find_hidden_character(text: str) -> int | None:
    for index, character in enumerate(text):
        codepoint = ord(character)
        if _in_hidden_range(codepoint):
            if codepoint == 0xFEFF and index == 0:
                continue
            return index
    return None


def _in_hidden_range(codepoint: int) -> bool:
    return any(start <= codepoint <= end for start, end in _HIDDEN_RANGES)


def _add(
    findings: list[SecurityFinding],
    seen: set[tuple[str, str, str | None]],
    finding: SecurityFinding,
) -> None:
    if len(findings) >= _MAX_FINDINGS:
        return
    key = (finding.rule, finding.severity.value, finding.location)
    if key in seen:
        return
    seen.add(key)
    findings.append(finding)
