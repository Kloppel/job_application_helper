"""Docu"""

import typing

import pytest

from bot.common import _config, _vocabulary
from bot.model import _enrich


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_ids_file_takes_the_first_word_of_each_line() -> None:
    """Docu"""
    text: str = "li:1  fits the profile\n\n# skipped\nli:2\n"
    assert _enrich.parse_ids(text=text) == ["li:1", "li:2"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CapCase(typing.NamedTuple):
    """Docu"""

    days: int
    expected: int


cap_cases: list[CapCase] = [
    CapCase(days=1, expected=15),
    CapCase(days=7, expected=30),
]


@pytest.mark.parametrize("case", cap_cases)
def test_multi_day_cap_applies_only_to_multi_day_runs(case: CapCase) -> None:
    """Docu"""
    enrich: _config.EnrichConfig = _config.EnrichConfig(max_jobs=15, max_jobs_multi_day=30)
    assert _enrich.compute_max_jobs(enrich=enrich, days=case.days) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_urls_file_keeps_the_first_line_per_job_and_dash_means_no_url() -> None:
    """Docu"""
    text: str = (
        "# comment\n"
        "li:123  https://jobs.example.com/a  found via careers site #1\n"
        "ba:10000-1-S  -  nothing found\n"
        "li:123  https://other.example.com  duplicate\n"
        "li:7\thttps://www.stepstone.de/stellenangebote--7\tno official posting\n"
    )

    expected: list[_enrich.UrlRequest] = [
        _enrich.UrlRequest(
            job_id="li:123",
            url="https://jobs.example.com/a",
            description_source=_vocabulary.DescriptionSource.company_site,
            note="found via careers site #1",
        ),
        _enrich.UrlRequest(
            job_id="ba:10000-1-S",
            url=None,
            description_source=_vocabulary.DescriptionSource.company_site,
            note="nothing found",
        ),
        _enrich.UrlRequest(
            job_id="li:7",
            url="https://www.stepstone.de/stellenangebote--7",
            description_source=_vocabulary.DescriptionSource.job_board,
            note="no official posting",
        ),
    ]
    assert _enrich.parse_urls_file(text=text, job_boards=["stepstone.de"]) == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_urls_file_line_without_url_raises() -> None:
    """Docu"""
    with pytest.raises(ValueError) as exc_info:
        _enrich.parse_urls_file(text="li:1\n", job_boards=[])
    assert "<job_id>  <url or ->  <note>" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class JobBoardCase(typing.NamedTuple):
    """Docu"""

    url: str
    expected: _vocabulary.DescriptionSource


job_board_cases: list[JobBoardCase] = [
    JobBoardCase(
        url="https://www.yourfirm.de/job/detail/YF-48148/", expected=_vocabulary.DescriptionSource.job_board
    ),
    JobBoardCase(url="https://de.indeed.com/viewjob?jk=1", expected=_vocabulary.DescriptionSource.job_board),
    JobBoardCase(url="https://join.schott.com/job/1", expected=_vocabulary.DescriptionSource.company_site),
    JobBoardCase(url="https://notstepstone.de/x", expected=_vocabulary.DescriptionSource.company_site),
]


@pytest.mark.parametrize("case", job_board_cases)
def test_job_board_hosts_match_with_subdomains(case: JobBoardCase) -> None:
    """Docu"""
    job_boards: list[str] = ["stepstone.de", "yourfirm.de", "indeed.com"]
    requests: list[_enrich.UrlRequest] = _enrich.parse_urls_file(
        text=f"li:1  {case.url}\n", job_boards=job_boards
    )
    assert requests[0].description_source == case.expected
