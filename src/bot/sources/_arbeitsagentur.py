"""Docu"""

from __future__ import annotations

import argparse
import base64
import datetime
import pathlib
import re
import time

import loguru
import pydantic
import urllib3

from bot.common import _config, _io, _naming, _paths, _vocabulary
from bot.model import _job
from bot.sources import _countries

# Search v6 and details v4 as the Arbeitsagentur web app uses them, https://github.com/bundesAPI/jobsuche-api
API_URL: str = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
SEARCH_URL: str = f"{API_URL}/pc/v6/jobs"
DETAILS_URL: str = f"{API_URL}/pc/v4/jobdetails/{{encoded_refnr}}"
PAGE_URL: str = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}"
API_KEY: str = "jobboerse-jobsuche"
OFFER_TYPE_JOBS: str = "1"
REMOTE_KEYWORD: str = "remote"
# jobdetails cuts stellenangebotsBeschreibung at 10,000 characters; the mark tells the agents.
DESCRIPTION_LIMIT: int = 10_000
CUT_MARK: str = " […]"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaAddress(_vocabulary.WireModel):
    """Docu"""

    ort: str | None = None
    land: str | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaLocation(_vocabulary.WireModel):
    """Docu"""

    adresse: BaAddress = BaAddress()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaPeriod(_vocabulary.WireModel):
    """Docu"""

    von: datetime.date


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaPosting(_vocabulary.WireModel):
    """Docu"""

    referenznummer: str
    stellenangebots_titel: str
    firma: str
    stellenlokationen: list[BaLocation] = []
    veroeffentlichungszeitraum: BaPeriod
    homeofficemoeglich: bool = False
    externe_url: str | None = pydantic.Field(default=None, alias="externeURL")

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_location(self) -> str | None:
        """Docu"""
        places: list[str] = [x.adresse.ort for x in self.stellenlokationen if x.adresse.ort]
        out: str | None = "; ".join(dict.fromkeys(places)) or None
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_country(self) -> _vocabulary.CountryCode | None:
        """Docu"""
        for stellenlokation in self.stellenlokationen:
            land: str | None = stellenlokation.adresse.land
            if land:
                return _countries.search_country(text=land)
        return None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaSearchPage(_vocabulary.WireModel):
    """Docu"""

    ergebnisliste: list[BaPosting] = []
    max_ergebnisse: int = 0


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaJobDetails(_vocabulary.WireModel):
    """Docu"""

    stellenangebots_beschreibung: str | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CollectResult(_vocabulary.BaseModel):
    """Docu"""

    count: int
    path: pathlib.Path


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BaClient(_vocabulary.BaseModel, arbitrary_types_allowed=True):
    """Docu"""

    http: urllib3.PoolManager

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def create_client() -> BaClient:
        """Docu"""
        retries: urllib3.Retry = urllib3.Retry(
            total=3, backoff_factor=2.0, status_forcelist=[429, 500, 502, 503, 504]
        )
        http: urllib3.PoolManager = urllib3.PoolManager(
            retries=retries, timeout=urllib3.Timeout(total=30.0), headers={"X-API-Key": API_KEY}
        )
        out: BaClient = BaClient(http=http)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_postings(
        self,
        *,
        query: str,
        days: int,
        config: _config.ArbeitsagenturConfig,
        location: _config.LocationConfig | None,
    ) -> list[BaPosting]:
        """Docu"""
        out: list[BaPosting] = []
        for page in range(1, config.max_pages + 1):
            fields: dict[str, str] = build_search_fields(
                query=query, days=days, page=page, page_size=config.page_size, location=location
            )
            response: urllib3.BaseHTTPResponse = self.http.request("GET", SEARCH_URL, fields=fields)
            if response.status != 200:
                raise RuntimeError(f"Arbeitsagentur search failed: {response.status=} {fields=}")
            search_page: BaSearchPage = BaSearchPage.model_validate_json(response.data)
            out.extend(search_page.ergebnisliste)
            loguru.logger.info(f"{fields=} {len(search_page.ergebnisliste)=} {search_page.max_ergebnisse=}")
            if page * config.page_size >= search_page.max_ergebnisse:
                break
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_description(self, *, refnr: str) -> str | None:
        """Docu"""
        encoded_refnr: str = base64.b64encode(refnr.encode()).decode()
        response: urllib3.BaseHTTPResponse = self.http.request(
            "GET", DETAILS_URL.format(encoded_refnr=encoded_refnr)
        )
        if response.status != 200:
            loguru.logger.warning(f"Arbeitsagentur jobdetails failed: {response.status=} {refnr=}")
            return None
        job_details: BaJobDetails = BaJobDetails.model_validate_json(response.data)
        out: str | None = build_description(raw_description=job_details.stellenangebots_beschreibung)
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_search_fields(
    *, query: str, days: int, page: int, page_size: int, location: _config.LocationConfig | None
) -> dict[str, str]:
    """Docu"""
    out: dict[str, str] = {
        "was": query,
        "veroeffentlichtseit": str(days),
        "angebotsart": OFFER_TYPE_JOBS,
        "page": str(page),
        "size": str(page_size),
    }
    if location is not None:
        out.update({"wo": location.place, "umkreis": str(location.radius_km)})
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def select_postings(
    *, nearby: list[BaPosting], nationwide: list[BaPosting], remote: list[BaPosting]
) -> dict[str, BaPosting]:
    """Docu"""
    # arbeitszeit=ho (documented "Heim-/Telearbeit") finds 0 postings on 2026-12-23, and the homeoffice
    # filter rejects every value tried; the search result's homeofficemoeglich flag stands in (8/58 postings).
    home_office: list[BaPosting] = [x for x in nationwide if x.homeofficemoeglich]
    out: dict[str, BaPosting] = {}
    for posting in [*nearby, *home_office, *remote]:
        out.setdefault(posting.referenznummer, posting)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_description(*, raw_description: str | None) -> str | None:
    """Docu"""
    if raw_description is None or not raw_description.strip():
        return None

    description: str = raw_description.strip()
    if len(raw_description) >= DESCRIPTION_LIMIT:
        return f"{description}{CUT_MARK}"
    return description


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def clean_url(*, url: str | None) -> str | None:
    """Docu"""
    # externeURL is free text in some postings: a homepage without scheme ("www.firma.de"), or a sentence.
    if not url or not re.match(r"^(https?://|www\.)\S+$", url.strip()):
        return None

    out: str = re.sub(r"^www\.", "https://www.", url.strip())
    if _naming.is_on_domain(url=out, domain="arbeitsagentur.de"):
        return None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_job(
    *,
    posting: BaPosting,
    description: str | None,
    scraped_at: datetime.datetime,
    missing_reason: str = "no description in the Arbeitsagentur jobdetails",
) -> _job.Job:
    """Docu"""
    description_source: _vocabulary.DescriptionSource | None = None
    unresolved_reason: str | None = missing_reason
    if description:
        description_source = _vocabulary.DescriptionSource.arbeitsagentur
        unresolved_reason = None

    out: _job.Job = _job.Job(
        job_id=f"ba:{posting.referenznummer}",
        source=_vocabulary.JobSource.arbeitsagentur,
        url=pydantic.HttpUrl(PAGE_URL.format(refnr=posting.referenznummer)),
        title=posting.stellenangebots_titel.strip(),
        company=posting.firma.strip(),
        location=posting.build_location(),
        country=posting.search_country(),
        posted_at=posting.veroeffentlichungszeitraum.von,
        scraped_at=scraped_at,
        external_apply_url=clean_url(url=posting.externe_url),
        description=description,
        description_source=description_source,
        unresolved_reason=unresolved_reason,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def collect_postings(
    *, client: BaClient, search_config: _config.SearchConfig, days: int
) -> dict[str, BaPosting]:
    """Docu"""
    config: _config.ArbeitsagenturConfig = search_config.arbeitsagentur
    out: dict[str, BaPosting] = {}
    for query in config.queries:
        nearby: list[BaPosting] = client.search_postings(
            query=query, days=days, config=config, location=search_config.location
        )
        nationwide: list[BaPosting] = client.search_postings(
            query=query, days=days, config=config, location=None
        )
        # "AI Engineer remote" finds 28 postings, 16 of them without the homeofficemoeglich flag (2026-12-23).
        remote: list[BaPosting] = client.search_postings(
            query=f"{query} {REMOTE_KEYWORD}", days=days, config=config, location=None
        )
        selected: dict[str, BaPosting] = select_postings(nearby=nearby, nationwide=nationwide, remote=remote)
        for refnr, posting in selected.items():
            out.setdefault(refnr, posting)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_jobs(
    *,
    client: BaClient,
    postings: list[BaPosting],
    max_details: int,
    request_delay_s: float,
    scraped_at: datetime.datetime,
) -> list[_job.Job]:
    """Docu"""
    out: list[_job.Job] = []
    for posting in postings[:max_details]:
        time.sleep(request_delay_s)
        description: str | None = client.search_description(refnr=posting.referenznummer)
        out.append(build_job(posting=posting, description=description, scraped_at=scraped_at))

    skipped: list[BaPosting] = postings[max_details:]
    if skipped:
        loguru.logger.warning(f"jobdetails not fetched for {len(skipped)} postings: {max_details=}")
    reason: str = f"jobdetails not fetched: max_details_per_run={max_details} reached"
    for posting in skipped:
        out.append(build_job(posting=posting, description=None, scraped_at=scraped_at, missing_reason=reason))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="Collect Arbeitsagentur postings.")
    parser.add_argument("--days", type=int, default=1)
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    search_config: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())
    client: BaClient = BaClient.create_client()

    postings: dict[str, BaPosting] = collect_postings(
        client=client, search_config=search_config, days=args.days
    )
    scraped_at: datetime.datetime = datetime.datetime.now().astimezone()
    # A multi-day run finds about N times as many postings.
    jobs: list[_job.Job] = build_jobs(
        client=client,
        postings=list(postings.values()),
        max_details=search_config.arbeitsagentur.max_details_per_run * args.days,
        request_delay_s=search_config.arbeitsagentur.request_delay_s,
        scraped_at=scraped_at,
    )
    # ____________________________________________________________________________________________________

    _job.save_jobs(path=paths.ba_jobs(), jobs=jobs)
    without_description: int = sum(1 for job in jobs if job.description is None)
    loguru.logger.info(f"{len(jobs)=} {without_description=}")
    _io.emit(model=CollectResult(count=len(jobs), path=paths.ba_jobs()))
