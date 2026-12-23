"""Docu"""

from __future__ import annotations

import datetime
import pathlib

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LanguageRequirement(_vocabulary.BaseModel):
    """Docu"""

    language: _vocabulary.LanguageCode
    level: _vocabulary.CefrLevel | None = pydantic.Field(description="null if the posting names no level")
    is_required: bool = pydantic.Field(description="false for nice-to-have languages")
    evidence: str = pydantic.Field(description="quote from the posting")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LocationFit(_vocabulary.BaseModel):
    """Docu"""

    kind: _vocabulary.LocationFitKind
    evidence: str = pydantic.Field(description="verbatim quote from the job's location or description")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ScoredJob(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    score: _vocabulary.Score
    is_rnd: bool
    region_group: str | None = pydantic.Field(description="null if the job has no country")
    letter_language: _vocabulary.LetterLanguage
    language_requirements: list[LanguageRequirement]
    reasoning: str = pydantic.Field(description="2-3 sentences")
    matching_points: list[str]
    gaps: list[str]
    # Rankings written before the location rule (2026-12-23) have none; verify-ranking requires it.
    location_fit: LocationFit | None = pydantic.Field(
        default=None, description="required for every top and reserve job"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Exclusion(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    reason: _vocabulary.ExclusionReason
    evidence: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AgentScoredJob(ScoredJob):
    """Docu"""

    location_fit: LocationFit


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AgentRanking(_vocabulary.BaseModel):
    """Docu"""

    top: list[AgentScoredJob]
    reserve: list[AgentScoredJob]
    excluded: list[Exclusion]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RankedJob(ScoredJob):
    """Docu"""

    rank: int = pydantic.Field(ge=1)
    slot: _vocabulary.Slot


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Ranking(_vocabulary.BaseModel):
    """Docu"""

    date: datetime.date
    selected: list[RankedJob]
    reserve: list[ScoredJob]
    excluded: list[Exclusion]
    warnings: list[str]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def from_file(*, path: pathlib.Path) -> Ranking:
        """Docu"""
        out: Ranking = Ranking.model_validate_json(path.read_bytes())
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_rank(self, *, rank: int) -> RankedJob:
        """Docu"""
        for ranked_job in self.selected:
            if ranked_job.rank == rank:
                return ranked_job
        raise ValueError(f"no selected job with this rank: {rank=} {self.date=}")
