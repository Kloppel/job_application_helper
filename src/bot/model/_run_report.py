"""Docu"""

from __future__ import annotations

import datetime
import enum

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StageName(_vocabulary.StrEnum):
    """Docu"""

    excel = enum.auto()
    folders = enum.auto()
    letters = enum.auto()
    login = enum.auto()
    ranking = enum.auto()
    scrape = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CheckResult(_vocabulary.BaseModel):
    """Docu"""

    check: str
    is_ok: bool
    evidence: str = pydantic.Field(description="tool output or quote that shows the result")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StageReport(_vocabulary.BaseModel):
    """Docu"""

    name: StageName
    status: _vocabulary.StageStatus
    attempts: int = pydantic.Field(ge=0, le=2, description="0 if skipped, 2 after the one retry")
    checks: list[CheckResult]
    details: str = pydantic.Field(description="counts, warnings, replacements, what the owner must do")
    artifacts: list[str] = pydantic.Field(description="files this stage wrote, relative to the repository")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RunReport(_vocabulary.BaseModel):
    """Docu"""

    run_id: str
    date: datetime.date
    days: int = pydantic.Field(ge=1)
    overall_status: _vocabulary.StageStatus
    stages: list[StageReport]
    summary: str

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_run_is_not_skipped(self) -> RunReport:
        """Docu"""
        if self.overall_status == _vocabulary.StageStatus.skipped:
            raise ValueError(f"a run is passed, failed or needs_owner, never skipped: {self.overall_status=}")
        return self
