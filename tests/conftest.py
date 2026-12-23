"""Docu"""

import pathlib
import typing

import pydantic
import pypdf
import pytest

from bot.model import _job, _ranking

JOB: dict[str, pydantic.JsonValue] = {
    "job_id": "li:1",
    "source": "linkedin",
    "url": "https://www.linkedin.com/jobs/view/1/",
    "title": "Data Scientist",
    "company": "Acme",
    "location": "Berlin",
    "posted_at": "2026-12-07",
    "scraped_at": "2026-12-07T08:00:00+00:00",
}
RANKED_JOB: dict[str, pydantic.JsonValue] = {
    "job_id": "li:1",
    "score": 80,
    "is_rnd": False,
    "region_group": "DACH",
    "letter_language": "en",
    "language_requirements": [],
    "reasoning": "Fits.",
    "matching_points": [],
    "gaps": [],
    "location_fit": {"kind": "in_area", "evidence": "Berlin"},
    "rank": 1,
    "slot": "top",
}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_job(**changes: pydantic.JsonValue) -> _job.Job:
    """Docu"""
    out: _job.Job = _job.Job.model_validate({**JOB, **changes})
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_ranked_job(**changes: pydantic.JsonValue) -> _ranking.RankedJob:
    """Docu"""
    out: _ranking.RankedJob = _ranking.RankedJob.model_validate({**RANKED_JOB, **changes})
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_blank_pdf(*, path: pathlib.Path, pages: int) -> None:
    """Docu"""
    writer: pypdf.PdfWriter = pypdf.PdfWriter()
    for _page in range(pages):
        writer.add_blank_page(width=595.28, height=841.89)
    writer.write(path)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.fixture
def job_factory() -> typing.Callable[..., _job.Job]:
    """Docu"""
    return _build_job


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.fixture
def ranked_job_factory() -> typing.Callable[..., _ranking.RankedJob]:
    """Docu"""
    return _build_ranked_job


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.fixture
def write_blank_pdf() -> typing.Callable[..., None]:
    """Docu"""
    return _write_blank_pdf
