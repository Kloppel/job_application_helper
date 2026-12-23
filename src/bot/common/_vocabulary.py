"""Docu"""

import enum
import pathlib
import typing

import pydantic
import pydantic.alias_generators

PYDANTIC_EXTRA_MODE: typing.Literal["forbid"] = "forbid"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaseModel(pydantic.BaseModel, frozen=True, extra=PYDANTIC_EXTRA_MODE):
    """Docu"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class WireModel(
    pydantic.BaseModel,
    frozen=True,
    extra="allow",
    alias_generator=pydantic.alias_generators.to_camel,
    populate_by_name=True,
):
    """Docu"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StrEnum(enum.StrEnum):
    """Docu"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AppliedStatus(StrEnum):
    """Docu"""

    applied = enum.auto()
    interview = enum.auto()
    offer = enum.auto()
    rejected = enum.auto()
    talent_network = enum.auto()
    unclear = enum.auto()

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def is_application(self) -> bool:
        """Docu"""
        # A talent network registration is not an application (main: test_ranking.py::test_applied_match).
        out: bool = self != AppliedStatus.talent_network
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CVChangeAction(StrEnum):
    """Docu"""

    add = enum.auto()
    remove = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CefrLevel(StrEnum):
    """Docu"""

    A1 = "A1"
    A2 = "A2"
    B1 = "B1"
    B2 = "B2"
    C1 = "C1"
    C2 = "C2"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DescriptionSource(StrEnum):
    """Docu"""

    arbeitsagentur = enum.auto()
    company_site = enum.auto()
    job_board = enum.auto()
    linkedin_page = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CheckName(StrEnum):
    """Docu"""

    # Stage gmail: is_ok false = gmail-check said needs_owner or expires_soon.
    gmail_token_fresh = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ExclusionReason(StrEnum):
    """Docu"""

    already_applied = enum.auto()
    already_suggested = enum.auto()
    closed = enum.auto()
    degree = enum.auto()
    excluded_company = enum.auto()
    language = enum.auto()
    letter_failed = enum.auto()
    location = enum.auto()
    profile_mismatch = enum.auto()
    stale = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailTokenStatus(StrEnum):
    """Docu"""

    expires_soon = enum.auto()
    needs_owner = enum.auto()
    ok = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class JobSource(StrEnum):
    """Docu"""

    arbeitsagentur = enum.auto()
    linkedin = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LetterLanguage(StrEnum):
    """Docu"""

    de = enum.auto()
    en = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LocationFitKind(StrEnum):
    """Docu"""

    # Owner decision 2026-12-23: [location] place + radius_km, or full remote from Germany.
    full_remote = enum.auto()
    in_area = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class PostingStatus(StrEnum):
    """Docu"""

    closed = enum.auto()
    open = enum.auto()
    unknown = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ReviewAction(StrEnum):
    """Docu"""

    # The value is the checkbox label in the Review File.
    ready_to_apply = "ready to apply"
    write_recruiter = "write recruiter"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ReviewOutcome(StrEnum):
    """Docu"""

    done = enum.auto()
    failed = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Slot(StrEnum):
    """Docu"""

    region = enum.auto()
    rnd = enum.auto()
    top = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StageStatus(StrEnum):
    """Docu"""

    failed = enum.auto()
    needs_owner = enum.auto()
    passed = enum.auto()
    skipped = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SuggestionStatus(StrEnum):
    """Docu"""

    applied = enum.auto()
    interview = enum.auto()
    offer = enum.auto()
    rejected = enum.auto()
    skipped = enum.auto()
    suggested = enum.auto()

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def is_sent(self) -> bool:
        """Docu"""
        out: bool = self not in {SuggestionStatus.suggested, SuggestionStatus.skipped}
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class WorkplaceType(StrEnum):
    """Docu"""

    hybrid = enum.auto()
    on_site = enum.auto()
    remote = enum.auto()


JobID = typing.Annotated[
    str, pydantic.StringConstraints(pattern=r"^(ba|li):\S+$"), pydantic.Field(examples=["li:4012345678"])
]
Score = typing.Annotated[int, pydantic.Field(ge=0, le=100, description="fit score, 0 to 100")]
CountryCode = typing.Annotated[str, pydantic.StringConstraints(pattern=r"^[A-Z]{2}$")]
LanguageCode = typing.Annotated[str, pydantic.StringConstraints(pattern=r"^[a-z]{2}$")]
UserPath = typing.Annotated[pathlib.Path, pydantic.AfterValidator(lambda x: x.expanduser())]
