"""Ports that use cases depend on, implemented by infrastructure adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Protocol

from skillctl.domain.security import (
    LocalScanResult,
    RemoteAudit,
)
from skillctl.domain.skill import (
    SkillDocument,
    SkillOrigin,
    SkillSource,
)
from skillctl.domain.skill_name import SkillName
from skillctl.domain.source_ref import GitHubRef


class Settings(Protocol):
    """Runtime paths resolved from the environment."""

    @property
    def skill_home(self) -> Path: ...

    @property
    def state_dir(self) -> Path: ...


class HomeEntryKind(Enum):
    """Kind of filesystem entry found in the skill home."""

    SYMLINK = "symlink"
    DIRECTORY = "directory"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class HomeEntry:
    """A single entry discovered in the skill home."""

    name: str
    path: Path
    kind: HomeEntryKind
    target: Path | None
    target_exists: bool


class SkillHome(Protocol):
    """The directory agents scan for skills."""

    @property
    def path(self) -> Path: ...

    def scan(self) -> list[HomeEntry]: ...

    def get(self, name: str) -> HomeEntry | None: ...

    def link(self, name: str, source: Path) -> None: ...

    def unlink(self, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class RegisteredSkill:
    """A skill source remembered by the registry."""

    name: SkillName
    source: Path
    installed_at: datetime | None = None
    updated_at: datetime | None = None
    origin: SkillOrigin = field(default_factory=SkillOrigin.local)


class Registry(Protocol):
    """Persistent memory of skill sources, independent of their links."""

    def get(self, name: SkillName) -> RegisteredSkill | None: ...

    def all(self) -> list[RegisteredSkill]: ...

    def upsert(
        self,
        name: SkillName,
        source: Path,
        origin: SkillOrigin | None = None,
    ) -> RegisteredSkill: ...


class OriginLookup(Protocol):
    """Best-effort lookup of origins for unmanaged skills."""

    def get(self, name: str) -> SkillOrigin | None: ...


class SourceInspector(Protocol):
    """Validates a local directory as an Agent Skill."""

    def inspect(self, path: Path) -> SkillSource: ...


class SkillPreviewer(Protocol):
    """Reads metadata, manifest body and file inventory for a skill."""

    def read(self, path: Path) -> SkillDocument: ...


@dataclass(frozen=True, slots=True)
class RemoteSkillCandidate:
    """One skill directory discovered inside a remote repository."""

    path: str
    name: str
    id: str


@dataclass(frozen=True, slots=True)
class RemoteBlob:
    """A blob entry in a remote repository tree."""

    path: str
    sha: str
    size: int | None = None
    mode: str = "100644"


@dataclass(frozen=True, slots=True)
class ResolvedRemoteSource:
    """A resolved remote repository snapshot and its skill candidates."""

    repo: str
    requested_ref: str | None
    commit: str
    candidates: tuple[RemoteSkillCandidate, ...]
    blobs: tuple[RemoteBlob, ...] = ()


class RemoteSkillFetcher(Protocol):
    """Resolves remote repositories and downloads selected skill directories."""

    def resolve(self, ref: GitHubRef) -> ResolvedRemoteSource: ...

    def fetch(
        self,
        resolved: ResolvedRemoteSource,
        candidate: RemoteSkillCandidate,
        destination: Path,
    ) -> SkillOrigin: ...


class SourceStore(Protocol):
    """Managed directory for downloaded skill sources."""

    def create_staging(self) -> Path: ...

    def target(self, name: SkillName) -> Path: ...

    def commit(self, name: SkillName, staged: Path) -> Path: ...

    def discard(self, staged: Path) -> None: ...


class SecurityAuditor(Protocol):
    """Fetches and caches remote security audits for skills.sh ids."""

    def cached(self, source_id: str) -> RemoteAudit | None: ...

    def fetch(self, source_id: str, *, refresh: bool = False) -> RemoteAudit: ...


class LocalSkillScanner(Protocol):
    """Runs heuristic static analysis on a skill directory."""

    def scan(self, path: Path) -> LocalScanResult: ...


@dataclass(frozen=True, slots=True)
class CatalogSkill:
    """A skill entry returned by the skills.sh catalog."""

    id: str
    name: str
    source: str
    installs: int
    url: str


class SkillCatalog(Protocol):
    """Search interface for the skills.sh catalog."""

    def search(
        self,
        query: str,
        *,
        owner: str | None = None,
        limit: int = 20,
    ) -> list[CatalogSkill]: ...
