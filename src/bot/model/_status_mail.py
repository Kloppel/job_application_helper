"""Docu"""

from __future__ import annotations

import datetime
import enum
import typing

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MailKind(_vocabulary.StrEnum):
    """Docu"""

    confirmation = enum.auto()
    invitation = enum.auto()
    rejection = enum.auto()

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def to_status(self) -> _vocabulary.SuggestionStatus:
        """Docu"""
        match self:
            case MailKind.confirmation:
                return _vocabulary.SuggestionStatus.applied
            case MailKind.invitation:
                return _vocabulary.SuggestionStatus.interview
            case MailKind.rejection:
                return _vocabulary.SuggestionStatus.rejected
            case _ as unreachable:  # pragma: no cover
                typing.assert_never(unreachable)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StatusMail(_vocabulary.BaseModel):
    """Docu"""

    mail_id: str
    received: datetime.date
    sender: str | None
    subject: str | None
    text: str | None = pydantic.Field(
        description="the plain-text part (cut off), else Gmail's snippet, if any"
    )

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def has_quote(self, evidence: str) -> bool:
        """Docu"""
        # Line breaks of a quoted line may differ from the mail's, so whitespace runs count as one space.
        quote: str = " ".join(evidence.split())
        parts: list[str] = [part for part in [self.subject, self.text] if part]
        mail_text: str = " ".join("\n".join(parts).split())
        out: bool = bool(quote) and quote in mail_text
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_hint(self, kind: MailKind) -> str:
        """Docu"""
        sender: str = f" {self.sender}" if self.sender else ""
        subject: str = f": {self.subject}" if self.subject else ""
        out: str = f"{kind}? {self.received.isoformat()}{sender}{subject}"
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MailSuggestion(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    date: datetime.date
    company: str
    position: str
    status: _vocabulary.SuggestionStatus


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StatusMailCandidates(_vocabulary.BaseModel):
    """Docu"""

    checked_until: datetime.datetime = pydantic.Field(description="end of the mail window of this run")
    suggestions: list[MailSuggestion]
    mails: list[StatusMail]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StatusMailState(_vocabulary.BaseModel):
    """Docu"""

    checked_until: datetime.datetime


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MailMatch(_vocabulary.BaseModel):
    """Docu"""

    mail_id: str
    job_id: _vocabulary.JobID
    kind: MailKind
    evidence: str = pydantic.Field(
        description="one line quoted verbatim from the subject or the text of the mail"
    )
    is_certain: bool = pydantic.Field(
        description="true only if the mail names company and position (or reference) of this suggestion"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AgentMailMatches(_vocabulary.BaseModel):
    """Docu"""

    matches: list[MailMatch] = pydantic.Field(
        description="one entry per mail that belongs to a suggestion; a mail without one is left out"
    )

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_one_suggestion_per_mail(self) -> AgentMailMatches:
        """Docu"""
        mail_ids: list[str] = [match.mail_id for match in self.matches]
        if len(mail_ids) != len(set(mail_ids)):
            raise ValueError(f"a mail belongs to at most one suggestion: {sorted(mail_ids)=}")
        return self
