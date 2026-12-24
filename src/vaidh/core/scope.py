"""Who may see what. A Scope is built from trusted scenario data, never from model output."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

# Strictest last. A derived record takes the strictest visibility of its parents.
VISIBILITY_ORDER = ("public", "matter_shared", "team_internal", "lawyer_private")
DEFAULT_VISIBILITY = "matter_shared"


class Scope(BaseModel):
    model_config = ConfigDict(frozen=True)

    actor_id: str
    org: str
    matter: str
    matters: frozenset[str]
    visibilities: frozenset[str] = frozenset({"public", DEFAULT_VISIBILITY})
    may_execute: bool = False

    @property
    def work_class(self) -> str:
        """Lowest class for what this person's requests produce. Team work is not client-facing."""
        return "team_internal" if "team_internal" in self.visibilities else DEFAULT_VISIBILITY

    def permits(self, org: str | None, matter: str | None, visibility: str) -> bool:
        return org == self.org and matter in self.matters and visibility in self.visibilities

    def where(self) -> tuple[str, list[str]]:
        """SQL condition applied to every scoped read, so filtering happens before ranking."""
        matters, visibilities = sorted(self.matters), sorted(self.visibilities)
        clause = f"(org = ? AND matter IN ({_marks(matters)}) AND visibility IN ({_marks(visibilities)}))"
        return clause, [self.org, *matters, *visibilities]


def _marks(values: list[str]) -> str:
    # "NULL" matches nothing, so an actor with no matters or classes sees nothing.
    return ", ".join("?" for _ in values) or "NULL"


def strictest(visibilities: list[str]) -> str:
    """Strictest class in the list. An unknown class is treated as the strictest of all."""
    if not visibilities:
        return DEFAULT_VISIBILITY
    for visibility in visibilities:
        if visibility not in VISIBILITY_ORDER:
            return visibility
    return max(visibilities, key=VISIBILITY_ORDER.index)
