"""Docu"""

from __future__ import annotations

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CVChange(_vocabulary.BaseModel, str_strip_whitespace=True):
    """Docu"""

    action: _vocabulary.CVChangeAction
    term: str = pydantic.Field(description="the skill term as plain text, e.g. 'Apache Airflow'")
    group: str = pydantic.Field(
        description="the \\cvlead group of the Master CV's skills section, as plain text"
    )
    evidence: str | None = pydantic.Field(
        description="for add: a verbatim quote from data/profile.md that backs the term; null for remove"
    )
    # Only the Master CV review asks for it (master-cv-review); Job CV removals need none.
    reason: str | None = pydantic.Field(
        default=None, description="Master CV only, for remove: why the term is clearly wrong or outdated"
    )

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_evidence_matches_action(self) -> CVChange:
        """Docu"""
        if self.action == _vocabulary.CVChangeAction.add and not self.evidence:
            raise ValueError(f"an added term needs evidence, a quote from data/profile.md: {self.term=}")
        if self.action == _vocabulary.CVChangeAction.remove and self.evidence is not None:
            raise ValueError(f"a removed term has no evidence: {self.term=} {self.evidence=}")
        return self


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CVChanges(_vocabulary.BaseModel):
    """Docu"""

    keywords: list[str] = pydantic.Field(
        description="the posting's keywords (skills, tools, methods) an ATS looks for"
    )
    changes: list[CVChange]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class KeywordScore(_vocabulary.BaseModel):
    """Docu"""

    keywords: list[str]
    before: float
    after: float
    missing_before: list[str]
    missing_after: list[str]
