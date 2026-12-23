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
    gmail = enum.auto()
    letters = enum.auto()
    login = enum.auto()
    ranking = enum.auto()
    scrape = enum.auto()
    status_mails = enum.auto()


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

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def is_gmail_login_expiring(self) -> bool:
        """Docu"""
        # gmail-check said expires_soon: the stage passed, but its token check failed.
        is_token_stale: bool = any(
            check.check == _vocabulary.CheckName.gmail_token_fresh and not check.is_ok
            for check in self.checks
        )
        out: bool = self.status == _vocabulary.StageStatus.passed and is_token_stale
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StatusMailCounts(_vocabulary.BaseModel):
    """Docu"""

    statuses_set: int = pydantic.Field(ge=0, description="statuses_set of apply-status-mails")
    hints_added: int = pydantic.Field(ge=0, description="hints_added of apply-status-mails")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RunReport(_vocabulary.BaseModel):
    """Docu"""

    run_id: str
    date: datetime.date
    days: int = pydantic.Field(ge=1)
    overall_status: _vocabulary.StageStatus
    stages: list[StageReport]
    # Reports written before ticket 08 have no status_mails.
    status_mails: StatusMailCounts | None = pydantic.Field(
        default=None,
        description=(
            "the counts of apply-status-mails; null while it has not applied (not run yet, or failed)"
        ),
    )
    summary: str

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_stage(self, name: StageName) -> StageReport | None:
        """Docu"""
        for stage in self.stages:
            if stage.name == name:
                return stage
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_run_is_not_skipped(self) -> RunReport:
        """Docu"""
        if self.overall_status == _vocabulary.StageStatus.skipped:
            raise ValueError(f"a run is passed, failed or needs_owner, never skipped: {self.overall_status=}")
        return self
