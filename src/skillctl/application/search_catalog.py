"""Search the skills.sh catalog."""

from __future__ import annotations

from skillctl.application.ports import CatalogSkill, SkillCatalog


class SearchCatalog:
    """Use case around the skills.sh catalog port."""

    _catalog: SkillCatalog

    def __init__(self, catalog: SkillCatalog) -> None:
        self._catalog = catalog

    def execute(
        self,
        query: str,
        *,
        owner: str | None = None,
        limit: int = 20,
    ) -> list[CatalogSkill]:
        return self._catalog.search(query, owner=owner, limit=limit)
