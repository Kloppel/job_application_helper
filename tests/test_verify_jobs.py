"""Docu"""

import datetime
import typing

import pytest

from bot.common import _config, _vocabulary
from bot.core import _verify_jobs
from bot.model import _enrich, _job, _link_log

RUN_DATE: datetime.date = datetime.date(2026, 12, 7)
RUN_START: datetime.datetime = datetime.datetime(2026, 12, 7, 8, 0, tzinfo=datetime.UTC)
LONG_DESCRIPTION: str = "Data Scientist at Acme. " + "We build models for customers. " * 20
FORM: str = (
    "Personal data\nFirst name\nLast name\nEmail address/login\nDate of birth\nResume\nUpload\n"
    "Please confirm\nContinue\nCancel\n"
) * 3


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_visit(
    *, kind: str, job_id: str, tool: str, ts: datetime.datetime = RUN_START
) -> _link_log.LinkVisit:
    """Docu"""
    out: _link_log.LinkVisit = _link_log.LinkVisit(
        ts=ts,
        tool=tool,
        kind=_link_log.LinkKind(kind),
        job_id=job_id,
        url="https://example.com/1",
        final_url=None,
        result=_link_log.VisitResult.ok,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_enrich(*, opened: int) -> _enrich.EnrichResult:
    """Docu"""
    out: _enrich.EnrichResult = _enrich.EnrichResult(
        opened=opened, enriched=opened, closed=0, failed=[], stopped=None
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_checker(
    *,
    preselected_ids: list[str],
    days: int = 1,
    visits: list[_link_log.LinkVisit] | None = None,
    enrich_results: list[_enrich.EnrichResult] | None = None,
    company_results: list[_enrich.CompanyResult] | None = None,
    url_requests: list[_enrich.UrlRequest] | None = None,
    previous_count: int | None = None,
) -> _verify_jobs.ScrapeChecker:
    """Docu"""
    out: _verify_jobs.ScrapeChecker = _verify_jobs.ScrapeChecker(
        date=RUN_DATE,
        days=days,
        enrich_config=_config.EnrichConfig(max_jobs=15, max_jobs_multi_day=30),
        min_description=200,
        preselected_ids=preselected_ids,
        since=RUN_START,
        visits=visits or [],
        enrich_results=enrich_results,
        company_results=company_results,
        url_requests=url_requests,
        previous_count=previous_count,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_clean_day_has_no_errors_and_no_warnings(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    ba_job: _job.Job = job_factory(
        job_id="ba:1",
        source="arbeitsagentur",
        description=LONG_DESCRIPTION,
        description_source="arbeitsagentur",
    )
    li_job: _job.Job = job_factory(
        job_id="li:1",
        posted_at="2026-12-06",
        description=LONG_DESCRIPTION,
        description_source="linkedin_page",
    )
    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=["li:1"]).check(jobs=[ba_job, li_job])
    assert report.errors == []
    assert report.warnings == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_posting_older_than_days_plus_one_is_an_error(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    job: _job.Job = job_factory(job_id="li:1", posted_at="2026-12-04")
    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=[]).check(jobs=[job])
    assert report.errors == ["li:1: posted_at 2026-12-04 is 3 days old (limit 2)"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_preselected_job_without_description_or_reason_is_an_error(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    job: _job.Job = job_factory(job_id="li:1")
    unresolved_job: _job.Job = job_factory(job_id="li:2", unresolved_reason="no official posting found")
    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=["li:1", "li:2", "li:3"]).check(
        jobs=[job, unresolved_job]
    )
    assert report.errors == [
        "preselected job has neither a description nor an unresolved reason: li:1",
        "preselected job missing from raw_jobs.json: li:3",
    ]
    assert report.warnings == ["li:2: unresolved (no official posting found)", "no jobs from arbeitsagentur"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_company_site_description_needs_url_and_should_name_the_job(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        job_id="li:1",
        description="Short text about a bakery …",
        description_source="company_site",
    )
    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=[]).check(jobs=[job])
    assert report.errors == [
        "li:1: company_site description without description_url",
        "li:1: no employer_page line with result ok in links.jsonl",
    ]
    assert report.warnings == [
        "li:1: description is short (27 characters)",
        "li:1: description looks cut off (ends with '…')",
        "li:1: company_site description names neither title nor company",
        "no jobs from arbeitsagentur",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_empty_day_warns_for_every_source() -> None:
    """Docu"""
    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=[]).check(jobs=[])
    assert report.errors == []
    assert report.warnings == ["no jobs from arbeitsagentur", "no jobs from linkedin"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_run_files_that_agree_give_counts_and_an_unresolved_warning(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(
            job_id="ba:1",
            source="arbeitsagentur",
            description=LONG_DESCRIPTION,
            description_source="arbeitsagentur",
        ),
        job_factory(job_id="li:1", description=LONG_DESCRIPTION, description_source="linkedin_page"),
        job_factory(job_id="li:2", unresolved_reason="no_url"),
        job_factory(
            job_id="li:3",
            description=LONG_DESCRIPTION,
            description_source="job_board",
            description_url="https://board.example/3",
        ),
    ]
    visits: list[_link_log.LinkVisit] = [
        _build_visit(
            kind="linkedin_view",
            job_id="li:1",
            tool="linkedin-enrich",
            ts=datetime.datetime(2026, 12, 6, 8, 0, tzinfo=datetime.UTC),
        ),
        _build_visit(kind="linkedin_view", job_id="li:1", tool="linkedin-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:2", tool="linkedin-enrich"),
        _build_visit(kind="employer_page", job_id="li:3", tool="company-enrich"),
    ]
    url_requests: list[_enrich.UrlRequest] = [
        _enrich.UrlRequest(
            job_id="li:2",
            url=None,
            description_source=_vocabulary.DescriptionSource.company_site,
            note="nothing found",
        ),
        _enrich.UrlRequest(
            job_id="li:3",
            url="https://board.example/3",
            description_source=_vocabulary.DescriptionSource.job_board,
            note="job board: no official posting found",
        ),
    ]
    checker: _verify_jobs.ScrapeChecker = _build_checker(
        preselected_ids=["li:1", "li:2", "li:3"],
        visits=visits,
        enrich_results=[_build_enrich(opened=2)],
        url_requests=url_requests,
    )

    report: _verify_jobs.ScrapeReport = checker.check(jobs=jobs)

    assert report == _verify_jobs.ScrapeReport(
        errors=[],
        warnings=["li:2: unresolved (no_url)"],
        counts=_verify_jobs.ScrapeCounts(
            per_source={_vocabulary.JobSource.arbeitsagentur: 1, _vocabulary.JobSource.linkedin: 3},
            linkedin_views_logged=2,
            linkedin_views_reported=2,
        ),
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_run_file_mismatches_are_errors(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(
            job_id="ba:1",
            source="arbeitsagentur",
            posted_at="2026-12-01",
            description=LONG_DESCRIPTION,
            description_source="arbeitsagentur",
        ),
        job_factory(job_id="ba:2", source="arbeitsagentur"),
        job_factory(job_id="li:1"),
        job_factory(
            job_id="li:2",
            description=LONG_DESCRIPTION,
            description_source="job_board",
            description_url="https://board.example/2",
        ),
    ]
    visits: list[_link_log.LinkVisit] = [
        _build_visit(kind="linkedin_view", job_id="li:1", tool="linkedin-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:1", tool="company-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:1", tool="company-enrich"),
    ]
    checker: _verify_jobs.ScrapeChecker = _build_checker(
        preselected_ids=["li:1"],
        visits=visits,
        enrich_results=[_build_enrich(opened=16)],
        url_requests=[
            _enrich.UrlRequest(
                job_id="li:2",
                url="https://board.example/2",
                description_source=_vocabulary.DescriptionSource.job_board,
                note="official",
            )
        ],
    )

    report: _verify_jobs.ScrapeReport = checker.check(jobs=jobs)

    assert report.errors == [
        "preselected job has neither a description nor an unresolved reason: li:1",
        "ba:1: posted_at 2026-12-01 is 6 days old (limit 2)",
        "li:2: no employer_page line with result ok in links.jsonl",
        "li:2: company_urls.txt does not say that no official posting was found",
        "1/2 Arbeitsagentur jobs without description",
        "linkedin-enrich opened 16 postings (max 15)",
        "1 linkedin_view lines of linkedin-enrich in links.jsonl since 2026-12-07 08:00:00+00:00,"
        " the enrich summaries say 16",
        "li:1: 2 LinkedIn views by company-enrich (max 1 per job)",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_duplicates_and_a_jump_against_the_previous_day(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    ba_job: _job.Job = job_factory(
        job_id="ba:1",
        source="arbeitsagentur",
        description=LONG_DESCRIPTION,
        description_source="arbeitsagentur",
    )
    other_job: _job.Job = ba_job.with_changes(changes={"job_id": "ba:2"})

    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=[], previous_count=1).check(
        jobs=[ba_job, ba_job, other_job, other_job]
    )

    assert report.errors == ["duplicate job_id: ba:1", "duplicate job_id: ba:2"]
    assert report.warnings == [
        "no jobs from linkedin",
        "far more postings than normal: 4 for 1 day(s), the previous day had 1",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_ba_description_cut_off_by_the_api_is_a_warning(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        job_id="ba:1",
        source="arbeitsagentur",
        description=f"{LONG_DESCRIPTION} […]",
        description_source="arbeitsagentur",
    )
    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=[]).check(jobs=[job])
    assert report.errors == []
    assert report.warnings == [
        "ba:1: Arbeitsagentur description cut off by the API (ends with '[…]')",
        "no jobs from linkedin",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_enrich_summaries_of_first_attempt_and_retry_are_added_up() -> None:
    """Docu"""
    visits: list[_link_log.LinkVisit] = [
        _build_visit(kind="linkedin_view", job_id="li:1", tool="linkedin-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:2", tool="linkedin-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:3", tool="linkedin-enrich"),
    ]
    checker: _verify_jobs.ScrapeChecker = _build_checker(
        preselected_ids=[], visits=visits, enrich_results=[_build_enrich(opened=2), _build_enrich(opened=1)]
    )

    report: _verify_jobs.ScrapeReport = checker.check(jobs=[])

    assert report.errors == []
    assert report.counts.linkedin_views_reported == 2 + 1
    assert report.counts.linkedin_views_logged == 3


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DaysCase(typing.NamedTuple):
    """Docu"""

    days: int
    expected: list[str]


days_cases: list[DaysCase] = [
    DaysCase(
        days=1,
        expected=[
            "li:1: posted_at 2026-12-01 is 6 days old (limit 2)",
            "linkedin-enrich opened 25 postings (max 15)",
        ],
    ),
    DaysCase(days=7, expected=[]),
]


@pytest.mark.parametrize("case", days_cases)
def test_multi_day_run_allows_older_postings_and_more_linkedin_views(
    case: DaysCase, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    job: _job.Job = job_factory(job_id="li:1", posted_at="2026-12-01")
    visits: list[_link_log.LinkVisit] = [
        _build_visit(kind="linkedin_view", job_id="li:1", tool="linkedin-enrich")
    ] * 25
    checker: _verify_jobs.ScrapeChecker = _build_checker(
        preselected_ids=[], days=case.days, visits=visits, enrich_results=[_build_enrich(opened=25)]
    )

    report: _verify_jobs.ScrapeReport = checker.check(jobs=[job])

    assert report.errors == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_application_form_description_is_an_error(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        job_id="li:1",
        description=FORM,
        description_source="company_site",
        description_url="https://ats.example.com/Vacancies/1/Application/New/2",
    )
    visits: list[_link_log.LinkVisit] = [
        _build_visit(kind="employer_page", job_id="li:1", tool="company-enrich")
    ]

    report: _verify_jobs.ScrapeReport = _build_checker(preselected_ids=[], visits=visits).check(jobs=[job])

    assert report.errors == [
        "li:1: description is an application form (https://ats.example.com/Vacancies/1/Application/New/2)"
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_company_enrich_views_must_match_its_summary() -> None:
    """Docu"""
    visits: list[_link_log.LinkVisit] = [
        _build_visit(kind="linkedin_view", job_id="li:1", tool="company-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:2", tool="company-enrich"),
    ]
    company_result: _enrich.CompanyResult = _enrich.CompanyResult(
        resolved=[], unresolved=[], linkedin_fallback_jobs=0, linkedin_page_views=1
    )
    checker: _verify_jobs.ScrapeChecker = _build_checker(
        preselected_ids=[], visits=visits, company_results=[company_result]
    )

    report: _verify_jobs.ScrapeReport = checker.check(jobs=[])

    assert report.errors == [
        "company-enrich: 1 LinkedIn views for 0 fallback jobs",
        "2 linkedin_view lines of company-enrich in links.jsonl since 2026-12-07 08:00:00+00:00,"
        " the company-enrich summaries say 1",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_company_enrich_summaries_of_first_attempt_and_retry_are_added_up() -> None:
    """Docu"""
    visits: list[_link_log.LinkVisit] = [
        _build_visit(kind="linkedin_view", job_id="li:1", tool="company-enrich"),
        _build_visit(kind="linkedin_view", job_id="li:2", tool="company-enrich"),
    ]
    first_result: _enrich.CompanyResult = _enrich.CompanyResult(
        resolved=[], unresolved=[], linkedin_fallback_jobs=1, linkedin_page_views=1
    )
    retry_result: _enrich.CompanyResult = _enrich.CompanyResult(
        resolved=[], unresolved=[], linkedin_fallback_jobs=2, linkedin_page_views=1
    )
    checker: _verify_jobs.ScrapeChecker = _build_checker(
        preselected_ids=[], visits=visits, company_results=[first_result, retry_result]
    )

    report: _verify_jobs.ScrapeReport = checker.check(jobs=[])

    assert report.errors == []
