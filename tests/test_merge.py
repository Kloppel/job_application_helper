"""Docu"""

import datetime
import typing

import pydantic
import pytest

from bot.model import _job
from bot.sources import _merge


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_merger(*, exclude_companies: list[str], earlier_keys: set[str]) -> _merge.JobMerger:
    """Docu"""
    out: _merge.JobMerger = _merge.JobMerger(
        date=datetime.date(2026, 12, 7),
        days=1,
        exclude_companies=exclude_companies,
        earlier_keys=earlier_keys,
        countries=["DE", "SE"],
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_cross_posting_with_other_gender_tag_and_legal_form_is_one_job(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    ba_job: _job.Job = job_factory(
        job_id="ba:1", source="arbeitsagentur", title="Data Scientist (m/w/d)", company="Acme GmbH"
    )
    linkedin_job: _job.Job = job_factory(job_id="li:2", title="Data Scientist (all genders)", company="Acme")
    merger: _merge.JobMerger = _build_merger(exclude_companies=[], earlier_keys=set())

    outcome: _merge.MergeOutcome = merger.merge(existing=[], collected=[ba_job, linkedin_job])
    assert [job.job_id for job in outcome.jobs] == ["ba:1"]
    assert outcome.result.duplicates == 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_rerun_keeps_enrichment_of_existing_raw_jobs(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    collected: _job.Job = job_factory(job_id="li:7", title="AI Engineer", company="Beta AG")
    enriched: _job.Job = collected.with_changes(
        changes={"description": "Full text", "description_source": "linkedin_page", "is_closed": True}
    )
    merger: _merge.JobMerger = _build_merger(exclude_companies=[], earlier_keys=set())

    outcome: _merge.MergeOutcome = merger.merge(existing=[enriched], collected=[collected])
    assert outcome.jobs == [enriched]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_excluded_company_and_too_old_posting_are_dropped(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    excluded_job: _job.Job = job_factory(job_id="li:1", company="Bad Corp Ltd")
    old_job: _job.Job = job_factory(job_id="li:2", company="Old AG", posted_at="2026-12-04")
    kept_job: _job.Job = job_factory(job_id="li:3", company="Good AG", posted_at="2026-12-05")
    merger: _merge.JobMerger = _build_merger(exclude_companies=["Bad Corp"], earlier_keys=set())

    outcome: _merge.MergeOutcome = merger.merge(existing=[], collected=[excluded_job, old_job, kept_job])
    assert [job.job_id for job in outcome.jobs] == ["li:3"]
    assert outcome.result == _merge.MergeResult(
        count=1, excluded=1, duplicates=0, seen_before=0, too_old=1, outside_region=0
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_from_an_earlier_day_is_seen_before(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    job: _job.Job = job_factory(job_id="li:9", title="ML Engineer", company="Gamma SE")
    merger: _merge.JobMerger = _build_merger(exclude_companies=[], earlier_keys={"gamma|mlengineer"})
    assert _merge.compute_duplicate_key(job=job) == "gamma|mlengineer"

    outcome: _merge.MergeOutcome = merger.merge(existing=[], collected=[job])
    assert outcome.jobs[0].seen_before


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class WinnerCase(typing.NamedTuple):
    """Docu"""

    existing: list[dict[str, pydantic.JsonValue]]
    collected: list[dict[str, pydantic.JsonValue]]
    expected: list[str]


winner_cases: list[WinnerCase] = [
    # An alert job merged in an earlier run of the day; the Arbeitsagentur duplicate comes later.
    WinnerCase(
        existing=[{"job_id": "li:9", "title": "Data Scientist (f/m/d)", "company": "Acme"}],
        collected=[
            {
                "job_id": "ba:1",
                "source": "arbeitsagentur",
                "title": "Data Scientist (m/w/d)",
                "company": "Acme GmbH",
                "description": "long text",
                "description_source": "arbeitsagentur",
            }
        ],
        expected=["ba:1"],
    ),
    WinnerCase(
        existing=[],
        collected=[
            {"job_id": "li:1", "title": "ML Engineer", "company": "Nordic AB", "country": "SE"},
            {
                "job_id": "li:2",
                "title": "ML Engineer",
                "company": "Nordic AB",
                "description": "text",
                "description_source": "linkedin_page",
            },
        ],
        expected=["li:2"],
    ),
    WinnerCase(
        existing=[],
        collected=[
            {"job_id": "li:1", "title": "ML Engineer", "company": "Nordic AB"},
            {"job_id": "li:2", "title": "ML Engineer", "company": "Nordic AB", "country": "SE"},
        ],
        expected=["li:2"],
    ),
]


@pytest.mark.parametrize("case", winner_cases)
def test_duplicate_with_description_then_with_country_wins(
    case: WinnerCase, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    existing: list[_job.Job] = [job_factory(**changes) for changes in case.existing]
    collected: list[_job.Job] = [job_factory(**changes) for changes in case.collected]
    merger: _merge.JobMerger = _build_merger(exclude_companies=[], earlier_keys=set())

    outcome: _merge.MergeOutcome = merger.merge(existing=existing, collected=collected)
    assert [job.job_id for job in outcome.jobs] == case.expected
    assert outcome.result.duplicates == 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_with_a_known_country_outside_the_region_is_dropped(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    outside: _job.Job = job_factory(job_id="li:1", company="Far Inc", country="US")
    inside: _job.Job = job_factory(job_id="li:2", company="Near AB", country="SE")
    unknown: _job.Job = job_factory(job_id="li:3", company="Somewhere Ltd")
    merger: _merge.JobMerger = _build_merger(exclude_companies=[], earlier_keys=set())
    assert "US" not in merger.countries

    outcome: _merge.MergeOutcome = merger.merge(existing=[], collected=[outside, inside, unknown])
    assert [job.job_id for job in outcome.jobs] == ["li:2", "li:3"]
    assert outcome.result.outside_region == 1
