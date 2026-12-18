"""Docu"""

import datetime
import pathlib
import typing

import pydantic
import pytest

from bot.common import _vocabulary
from bot.model import _job
from bot.sources import _arbeitsagentur

SCRAPED_AT: datetime.datetime = datetime.datetime(2026, 12, 7, 8, 0, tzinfo=datetime.UTC)
FIXTURES: pathlib.Path = pathlib.Path(__file__).parent / "fixtures"
# Shortened from a real pc/v6/jobs response of 2026-12-07.
SEARCH_RESPONSE: str = """{
  "ergebnisliste": [
    {
      "stellenangebotsart": "ARBEIT",
      "stellenangebotsTitel": " Senior Data Scientist (m/w/d)",
      "stellenlokationen": [
        {"adresse": {"plz": "60308", "ort": "Frankfurt am Main", "region": "HESSEN", "land": "DEUTSCHLAND"},
         "breite": 50.11, "laenge": 8.65},
        {"adresse": {"plz": "40472", "ort": "Ratingen", "region": "NRW", "land": "DEUTSCHLAND"},
         "breite": 51.27, "laenge": 6.82}
      ],
      "homeofficemoeglich": true,
      "veroeffentlichungszeitraum": {"von": "2026-12-06"},
      "datumErsteVeroeffentlichung": "2026-12-06",
      "externeURL": "https://www.yourfirm.de/job/detail/YF-54879/?utm_source=bundesagentur",
      "hauptberuf": "Data Scientist",
      "firma": "HyPlus Solutions GmbH",
      "referenznummer": "12117-YF-54879-YF-S"
    }
  ],
  "maxErgebnisse": 7,
  "page": 1,
  "size": 2
}"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_v6_search_response_becomes_job_with_all_locations_and_country_code() -> None:
    """Docu"""
    search_page: _arbeitsagentur.BaSearchPage = _arbeitsagentur.BaSearchPage.model_validate_json(
        SEARCH_RESPONSE
    )
    job: _job.Job = _arbeitsagentur.build_job(
        posting=search_page.ergebnisliste[0], description="Du machst aus Daten ...", scraped_at=SCRAPED_AT
    )

    expected: _job.Job = _job.Job(
        job_id="ba:12117-YF-54879-YF-S",
        source=_vocabulary.JobSource.arbeitsagentur,
        url=pydantic.HttpUrl("https://www.arbeitsagentur.de/jobsuche/jobdetail/12117-YF-54879-YF-S"),
        title="Senior Data Scientist (m/w/d)",
        company="HyPlus Solutions GmbH",
        location="Frankfurt am Main; Ratingen",
        country="DE",
        posted_at=datetime.date(2026, 12, 6),
        scraped_at=SCRAPED_AT,
        external_apply_url=pydantic.HttpUrl(
            "https://www.yourfirm.de/job/detail/YF-54879/?utm_source=bundesagentur"
        ),
        description="Du machst aus Daten ...",
        description_source=_vocabulary.DescriptionSource.arbeitsagentur,
    )
    assert job == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_without_description_is_kept_with_unresolved_reason() -> None:
    """Docu"""
    search_page: _arbeitsagentur.BaSearchPage = _arbeitsagentur.BaSearchPage.model_validate_json(
        SEARCH_RESPONSE
    )
    job: _job.Job = _arbeitsagentur.build_job(
        posting=search_page.ergebnisliste[0], description=None, scraped_at=SCRAPED_AT
    )
    assert job.description is None
    assert job.unresolved_reason == "no description in the Arbeitsagentur jobdetails"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_missing_location_is_dropped() -> None:
    """Docu"""
    posting: _arbeitsagentur.BaPosting = _arbeitsagentur.BaPosting.model_validate(
        {
            "referenznummer": "10000-1",
            "stellenangebotsTitel": "AI Engineer",
            "firma": "Beta AG",
            "veroeffentlichungszeitraum": {"von": "2026-12-07"},
        }
    )
    job: _job.Job = _arbeitsagentur.build_job(posting=posting, description="Text", scraped_at=SCRAPED_AT)
    assert job.location is None
    assert job.country is None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class UrlCase(typing.NamedTuple):
    """Docu"""

    url: str | None
    expected: str | None


url_cases: list[UrlCase] = [
    UrlCase(url="www.rossmann.de", expected="https://www.rossmann.de"),
    UrlCase(url="http://www.arbeitsagentur.de", expected=None),
    UrlCase(url="https://jobboerse.arbeitsagentur.de/vamJB/x", expected=None),
    UrlCase(url="", expected=None),
    UrlCase(url=None, expected=None),
    UrlCase(url="siehe Stellenbeschreibung", expected=None),
    UrlCase(url="https://jobs.example.com/x?a=1", expected="https://jobs.example.com/x?a=1"),
]


@pytest.mark.parametrize("case", url_cases)
def test_external_url_is_cleaned(case: UrlCase) -> None:
    """Docu"""
    assert _arbeitsagentur.clean_url(url=case.url) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_real_search_item_and_jobdetails_become_a_job() -> None:
    """Docu"""
    # Real pc/v6/jobs item and pc/v4/jobdetails response of 2026-10-12.
    posting: _arbeitsagentur.BaPosting = _arbeitsagentur.BaPosting.model_validate_json(
        (FIXTURES / "ba_search_item.json").read_bytes()
    )
    job_details: _arbeitsagentur.BaJobDetails = _arbeitsagentur.BaJobDetails.model_validate_json(
        (FIXTURES / "ba_jobdetails.json").read_bytes()
    )
    assert job_details.stellenangebots_beschreibung is not None
    assert job_details.stellenangebots_beschreibung.startswith("Unsere Unternehmenszentrale in Burgwedel")

    job: _job.Job = _arbeitsagentur.build_job(
        posting=posting, description=job_details.stellenangebots_beschreibung, scraped_at=SCRAPED_AT
    )
    expected: _job.Job = _job.Job(
        job_id="ba:12942-1641983-1-S",
        source=_vocabulary.JobSource.arbeitsagentur,
        url=pydantic.HttpUrl("https://www.arbeitsagentur.de/jobsuche/jobdetail/12942-1641983-1-S"),
        title="Data Scientist Inhouse Consulting (m/w/d)",
        company="Dirk Rossmann GmbH",
        location="Burgwedel",
        country="DE",
        posted_at=datetime.date(2026, 10, 12),
        scraped_at=SCRAPED_AT,
        description=job_details.stellenangebots_beschreibung,
        description_source=_vocabulary.DescriptionSource.arbeitsagentur,
    )
    assert job == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CutCase(typing.NamedTuple):
    """Docu"""

    description: str
    expected: str | None


cut_cases: list[CutCase] = [
    CutCase(description="a" * 9_999, expected="a" * 9_999),
    CutCase(description="a" * 10_000, expected="a" * 10_000 + " […]"),
    CutCase(description=" text\n", expected="text"),
    CutCase(description=" \n", expected=None),
]


@pytest.mark.parametrize("case", cut_cases)
def test_description_at_the_api_limit_is_marked_as_cut_off(case: CutCase) -> None:
    """Docu"""
    assert _arbeitsagentur.build_description(raw_description=case.description) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_posting_beyond_max_details_is_kept_without_fetching_its_description() -> None:
    """Docu"""
    search_page: _arbeitsagentur.BaSearchPage = _arbeitsagentur.BaSearchPage.model_validate_json(
        SEARCH_RESPONSE
    )
    jobs: list[_job.Job] = _arbeitsagentur.build_jobs(
        client=_arbeitsagentur.BaClient.create_client(),
        postings=search_page.ergebnisliste,
        max_details=0,
        request_delay_s=0.0,
        scraped_at=SCRAPED_AT,
    )
    assert [job.unresolved_reason for job in jobs] == [
        "jobdetails not fetched: max_details_per_run=0 reached"
    ]
    assert [job.description for job in jobs] == [None]
