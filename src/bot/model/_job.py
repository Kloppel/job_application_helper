"""Docu"""

from __future__ import annotations

import datetime
import pathlib
import re

import loguru
import pydantic

from bot.common import _io, _vocabulary

MIN_STOPWORDS: int = 3
GERMAN_STOPWORDS: set[str] = set(
    "auf bei das dem den der des die ein eine einer für ihr ihre im ist mit sie sind und von wir zu".split()
)
ENGLISH_STOPWORDS: set[str] = set("a and are for in is of on our the to we will with you your".split())
WORD: re.Pattern[str] = re.compile(r"[a-zäöüß]+")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Job(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    source: _vocabulary.JobSource
    url: pydantic.HttpUrl
    title: str
    company: str
    location: str | None = None
    country: _vocabulary.CountryCode | None = None
    workplace_type: _vocabulary.WorkplaceType | None = None
    posted_at: datetime.date
    scraped_at: pydantic.AwareDatetime
    listed_at: datetime.date | None = None
    is_closed: bool = False
    external_apply_url: pydantic.HttpUrl | None = None
    easy_apply: bool | None = None
    description: str | None = None
    description_source: _vocabulary.DescriptionSource | None = None
    description_url: pydantic.HttpUrl | None = None
    unresolved_reason: str | None = None
    alert_name: str | None = None
    language: _vocabulary.LanguageCode | None = None
    seen_before: bool = False

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="before")
    @classmethod
    def _set_language(cls, data: pydantic.JsonValue) -> pydantic.JsonValue:
        """Docu"""
        # A stored language is kept; with_changes drops it when the description changes.
        if not isinstance(data, dict) or data.get("language") is not None:
            return data

        # Arbeitsagentur postings are German, also when a description came from the employer's site.
        is_arbeitsagentur: bool = data.get("source") == _vocabulary.JobSource.arbeitsagentur
        description: pydantic.JsonValue = data.get("description")
        text: str | None = description if isinstance(description, str) else None
        language: str | None = "de" if is_arbeitsagentur else detect_language(text=text)
        out: dict[str, pydantic.JsonValue] = {**data, "language": language}
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_description_with_source(self) -> Job:
        """Docu"""
        has_description: bool = bool(self.description)
        has_source: bool = self.description_source is not None
        if has_description != has_source:
            raise ValueError(
                f"description and description_source must be set together: {self.job_id=}"
                f" {has_description=} {self.description_source=}"
            )
        return self

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def with_changes(self, *, changes: dict[str, pydantic.JsonValue]) -> Job:
        """Docu"""
        stale: set[str] = {"language"} if "description" in changes else set()
        data: dict[str, pydantic.JsonValue] = self.model_dump(mode="json", exclude=stale)
        data.update(changes)
        out: Job = Job.model_validate(data)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def has_quote(self, *, evidence: str) -> bool:
        """Docu"""
        # Line breaks of a quote may differ from the posting's, so whitespace runs count as one space.
        quote: str = " ".join(evidence.split())
        parts: list[str] = [part for part in [self.location, self.description] if part]
        text: str = " ".join("\n".join(parts).split())
        out: bool = bool(quote) and quote in text
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def detect_language(*, text: str | None) -> _vocabulary.LanguageCode | None:
    """Docu"""
    if not text:
        return None

    words: list[str] = WORD.findall(text.casefold())
    german: int = sum(word in GERMAN_STOPWORDS for word in words)
    english: int = sum(word in ENGLISH_STOPWORDS for word in words)
    loguru.logger.debug(f"{german=} {english=}")
    if max(german, english) < MIN_STOPWORDS:
        return None
    out: _vocabulary.LanguageCode = "de" if german > english else "en"
    return out


JobList: pydantic.TypeAdapter[list[Job]] = pydantic.TypeAdapter(list[Job])


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def load_jobs(*, path: pathlib.Path) -> list[Job]:
    """Docu"""
    out: list[Job] = JobList.validate_json(path.read_bytes())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def save_jobs(*, path: pathlib.Path, jobs: list[Job]) -> None:
    """Docu"""
    _io.write_text_atomic(path=path, text=JobList.dump_json(jobs, indent=2).decode())


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def load_jobs_by_id(*, path: pathlib.Path) -> dict[str, Job]:
    """Docu"""
    out: dict[str, Job] = {job.job_id: job for job in load_jobs(path=path)}
    return out
