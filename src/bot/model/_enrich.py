"""Docu"""

from __future__ import annotations

import pydantic

from bot.common import _config, _naming, _vocabulary

LINKEDIN_ENRICH_TOOL: str = "linkedin-enrich"
COMPANY_ENRICH_TOOL: str = "company-enrich"
MIN_FORM_LABELS: int = 5
# Labels of an ATS application form (umantis, KPMG 2026-11-03).
FORM_LABELS: set[str] = {
    "abbrechen",
    "anrede",
    "cancel",
    "cell phone",
    "continue",
    "date of birth",
    "documents",
    "dokumente",
    "e-mail-adresse",
    "email address",
    "first name",
    "geburtsdatum",
    "last name",
    "lebenslauf",
    "login",
    "nachname",
    "personal data",
    "persönliche daten",
    "resume",
    "title",
    "vorname",
    "weiter",
}
# A line starts with each entry in 1 to 45 of 907 descriptions of data/jobs/2026-12-14 (ticket 13).
POSTING_SECTIONS: list[str] = [
    "aufgaben",
    "anforderungen",
    "dein profil",
    "deine aufgaben",
    "ihr profil",
    "ihre aufgaben",
    "responsibilities",
    "what we offer",
    "wir bieten",
    "your profile",
    "your tasks",
]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Failure(_vocabulary.BaseModel):
    """Docu"""

    job_id: str
    reason: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class EnrichResult(_vocabulary.BaseModel):
    """Docu"""

    opened: int
    enriched: int
    closed: int
    failed: list[Failure]
    stopped: str | None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ResolvedJob(_vocabulary.BaseModel):
    """Docu"""

    job_id: str
    chars_before: int
    chars_after: int
    is_company_mentioned: bool


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CompanyResult(_vocabulary.BaseModel):
    """Docu"""

    resolved: list[ResolvedJob]
    unresolved: list[Failure]
    linkedin_fallback_jobs: int = pydantic.Field(description="jobs the LinkedIn fallback tried")
    linkedin_page_views: int = pydantic.Field(description="LinkedIn job views the LinkedIn fallback opened")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class UrlRequest(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    url: pydantic.HttpUrl | None
    description_source: _vocabulary.DescriptionSource
    note: str | None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_max_jobs(*, enrich: _config.EnrichConfig, days: int) -> int:
    """Docu"""
    out: int = enrich.max_jobs_multi_day if days > 1 else enrich.max_jobs
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _search_entry_lines(*, text: str) -> list[str]:
    """Docu"""
    stripped_lines: list[str] = [line.strip() for line in text.splitlines()]
    out: list[str] = [line for line in stripped_lines if line and not line.startswith("#")]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def parse_ids(*, text: str) -> list[str]:
    """Docu"""
    out: list[str] = [line.split()[0] for line in _search_entry_lines(text=text)]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def parse_urls_file(*, text: str, job_boards: list[str]) -> list[UrlRequest]:
    """Docu"""
    out: list[UrlRequest] = []
    seen: set[str] = set()
    for line in _search_entry_lines(text=text):
        fields: list[str] = line.split(maxsplit=2)
        if len(fields) < 2:
            raise ValueError(f"a URL line needs <job_id>  <url or ->  <note>: {line=}")
        if fields[0] in seen:
            continue

        seen.add(fields[0])
        url: str | None = None if fields[1] == "-" else fields[1]
        description_source: _vocabulary.DescriptionSource = _vocabulary.DescriptionSource.company_site
        if url is not None and any(_naming.is_on_domain(url=url, domain=board) for board in job_boards):
            description_source = _vocabulary.DescriptionSource.job_board
        request: UrlRequest = UrlRequest(
            job_id=fields[0],
            url=url,
            description_source=description_source,
            note=fields[2] if len(fields) == 3 else None,
        )
        out.append(request)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_application_form(*, text: str) -> bool:
    """Docu"""
    lines: list[str] = [line.strip().casefold() for line in text.splitlines()]
    has_posting_section: bool = any(
        any(line.startswith(section) for section in POSTING_SECTIONS) for line in lines
    )
    label_count: int = sum(1 for line in lines if line.split("/")[0].strip() in FORM_LABELS)
    out: bool = label_count >= MIN_FORM_LABELS and not has_posting_section
    return out
