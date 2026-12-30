"""Preview an installed, local or remote skill without installing it."""

from __future__ import annotations

from skillctl.application.ports import SkillPreviewer
from skillctl.application.resolve import SkillTargetResolver
from skillctl.application.security_service import SecurityService
from skillctl.domain.skill import SkillDetails


class ShowSkill:
    """Build a full preview including metadata, files and security report."""

    _resolver: SkillTargetResolver
    _previewer: SkillPreviewer
    _security: SecurityService

    def __init__(
        self,
        resolver: SkillTargetResolver,
        previewer: SkillPreviewer,
        security: SecurityService,
    ) -> None:
        self._resolver = resolver
        self._previewer = previewer
        self._security = security

    def execute(
        self,
        target: str,
        *,
        skill: str | None = None,
        refresh: bool = False,
        enable_remote: bool = True,
    ) -> SkillDetails:
        with self._resolver.open(target, skill=skill) as resolved:
            document = self._previewer.read(resolved.path)
            name = str(document.source.name)
            report = self._security.evaluate(
                name=name,
                path=resolved.path,
                origin=resolved.origin,
                refresh=refresh,
                enable_remote=enable_remote,
            )
            return SkillDetails(
                name=name,
                status=resolved.status,
                source=document.source,
                origin=resolved.origin,
                body=document.body,
                files=document.files,
                security=report,
            )
