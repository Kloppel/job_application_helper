"""Docu"""

import argparse
import collections
import datetime
import pathlib
import sys

import pydantic

from bot.common import _config, _io, _paths, _vocabulary
from bot.model import _enrich, _job, _link_log, _report

CUT_OFF_ENDINGS: list[str] = ["...", "…", "see more", "show more", "mehr anzeigen"]
# The Arbeitsagentur API cuts descriptions at 10,000 characters and appends " […]".
BA_CUT_OFF_ENDING: str = "[…]"
MAX_BA_SHARE_WITHOUT_DESCRIPTION: float = 0.2
PLAUSIBLE_FACTOR: int = 3
NO_OFFICIAL_POSTING: str = "no official posting"
WEB_SOURCES: set[_vocabulary.DescriptionSource] = {
    _vocabulary.DescriptionSource.company_site,
    _vocabulary.DescriptionSource.job_board,
}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ScrapeCounts(_vocabulary.BaseModel):
    """Docu"""

    per_source: dict[_vocabulary.JobSource, int]
    linkedin_views_logged: int = pydantic.Field(
        description="linkedin_view lines of linkedin-enrich in links.jsonl since the run start"
    )
    linkedin_views_reported: int | None = pydantic.Field(
        description="page views of the enrich summaries, null without a summary"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ScrapeReport(_report.CheckReport):
    """Docu"""

    counts: ScrapeCounts


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ScrapeChecker(_vocabulary.BaseModel):
    """Docu"""

    date: datetime.date
    days: int
    enrich_config: _config.EnrichConfig
    min_description: int = pydantic.Field(description="[company_enrich] min_description")
    preselected_ids: list[_vocabulary.JobID]
    since: pydantic.AwareDatetime | None = pydantic.Field(
        description="run start; earlier links.jsonl lines belong to an earlier run of the day"
    )
    visits: list[_link_log.LinkVisit]
    enrich_results: list[_enrich.EnrichResult] | None
    company_results: list[_enrich.CompanyResult] | None
    url_requests: list[_enrich.UrlRequest] | None = pydantic.Field(description="lines of company_urls.txt")
    previous_count: int | None = pydantic.Field(description="postings of the previous day")

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def check(self, *, jobs: list[_job.Job]) -> ScrapeReport:
        """Docu"""
        errors: list[str] = []
        warnings: list[str] = []
        errors.extend(self._check_duplicates(jobs=jobs))
        errors.extend(self._check_preselected(jobs=jobs))
        for job in jobs:
            errors.extend(self._check_job(job=job))
            warnings.extend(self._warn_description(job=job))
        errors.extend(self._check_ba_share(jobs=jobs))
        # ____________________________________________________________________________________________________

        run_visits: list[_link_log.LinkVisit] = self._search_run_views()
        enrich_views: list[_link_log.LinkVisit] = [
            visit for visit in run_visits if visit.tool == _enrich.LINKEDIN_ENRICH_TOOL
        ]
        reported: int | None = self._count_reported_views()
        errors.extend(self._check_enrich_views(logged=len(enrich_views), reported=reported))
        errors.extend(self._check_fallback_views(run_visits=run_visits))
        errors.extend(self._check_company_views(run_visits=run_visits))
        # ____________________________________________________________________________________________________

        per_source: dict[_vocabulary.JobSource, int] = {
            source: len([job for job in jobs if job.source == source]) for source in _vocabulary.JobSource
        }
        warnings.extend(self._warn_counts(jobs=jobs, per_source=per_source))
        counts: ScrapeCounts = ScrapeCounts(
            per_source=per_source, linkedin_views_logged=len(enrich_views), linkedin_views_reported=reported
        )
        out: ScrapeReport = ScrapeReport(errors=errors, warnings=warnings, counts=counts)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _search_run_views(self) -> list[_link_log.LinkVisit]:
        """Docu"""
        # links.jsonl accumulates over the day; lines before the run start belong to an earlier run.
        views: list[_link_log.LinkVisit] = [
            visit for visit in self.visits if visit.kind == _link_log.LinkKind.linkedin_view
        ]
        if self.since is None:
            return views
        out: list[_link_log.LinkVisit] = [visit for visit in views if visit.ts >= self.since]
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _count_reported_views(self) -> int | None:
        """Docu"""
        # A retry's summary only counts its own views, so first attempt and retry add up.
        if self.enrich_results is None:
            return None
        out: int = sum(result.opened for result in self.enrich_results)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_duplicates(*, jobs: list[_job.Job]) -> list[str]:
        """Docu"""
        counts: collections.Counter[str] = collections.Counter(job.job_id for job in jobs)
        out: list[str] = [f"duplicate job_id: {job_id}" for job_id in counts if counts[job_id] > 1]
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_preselected(self, *, jobs: list[_job.Job]) -> list[str]:
        """Docu"""
        by_id: dict[str, _job.Job] = {job.job_id: job for job in jobs}
        out: list[str] = []
        for job_id in self.preselected_ids:
            job: _job.Job | None = by_id.get(job_id)
            if job is None:
                out.append(f"preselected job missing from raw_jobs.json: {job_id}")
            elif not job.description and not job.unresolved_reason:
                out.append(f"preselected job has neither a description nor an unresolved reason: {job_id}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_job(self, *, job: _job.Job) -> list[str]:
        """Docu"""
        out: list[str] = []
        age_days: int = (self.date - job.posted_at).days
        if age_days > self.days + 1:
            out.append(
                f"{job.job_id}: posted_at {job.posted_at} is {age_days} days old (limit {self.days + 1})"
            )
        if age_days < 0:
            out.append(f"{job.job_id}: posted_at {job.posted_at} lies after the run date {self.date}")
        if not job.title.strip() or not job.company.strip():
            out.append(f"{job.job_id}: title or company is empty")
        if job.description_source in WEB_SOURCES:
            out.extend(self._check_web_description(job=job))
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_web_description(self, *, job: _job.Job) -> list[str]:
        """Docu"""
        out: list[str] = []
        if job.description_url is None:
            out.append(f"{job.job_id}: {job.description_source} description without description_url")
        if job.description and _enrich.is_application_form(text=job.description):
            out.append(f"{job.job_id}: description is an application form ({job.description_url})")
        employer_pages: list[_link_log.LinkVisit] = [
            visit
            for visit in self.visits
            if visit.kind == _link_log.LinkKind.employer_page
            and visit.job_id == job.job_id
            and visit.result == _link_log.VisitResult.ok
        ]
        if not employer_pages:
            out.append(f"{job.job_id}: no employer_page line with result ok in links.jsonl")
        is_job_board: bool = job.description_source == _vocabulary.DescriptionSource.job_board
        if not is_job_board or self.url_requests is None:
            return out

        notes: list[str] = [
            request.note for request in self.url_requests if request.job_id == job.job_id and request.note
        ]
        if not any(NO_OFFICIAL_POSTING in note.casefold() for note in notes):
            out.append(f"{job.job_id}: company_urls.txt does not say that no official posting was found")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_ba_share(*, jobs: list[_job.Job]) -> list[str]:
        """Docu"""
        ba_jobs: list[_job.Job] = [job for job in jobs if job.source == _vocabulary.JobSource.arbeitsagentur]
        missing: int = len([job for job in ba_jobs if not job.description])
        if missing <= MAX_BA_SHARE_WITHOUT_DESCRIPTION * len(ba_jobs):
            return []
        out: list[str] = [f"{missing}/{len(ba_jobs)} Arbeitsagentur jobs without description"]
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_enrich_views(self, *, logged: int, reported: int | None) -> list[str]:
        """Docu"""
        max_views: int = _enrich.compute_max_jobs(enrich=self.enrich_config, days=self.days)
        views: int = logged if reported is None else reported
        out: list[str] = []
        if views > max_views:
            out.append(f"{_enrich.LINKEDIN_ENRICH_TOOL} opened {views} postings (max {max_views})")
        if reported is not None and logged != reported:
            out.append(
                f"{logged} linkedin_view lines of {_enrich.LINKEDIN_ENRICH_TOOL} in links.jsonl"
                f" since {self.since}, the enrich summaries say {reported}"
            )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_fallback_views(*, run_visits: list[_link_log.LinkVisit]) -> list[str]:
        """Docu"""
        # company-enrich --linkedin-fallback may open each job's LinkedIn page once.
        counts: collections.Counter[str | None] = collections.Counter(
            visit.job_id for visit in run_visits if visit.tool == _enrich.COMPANY_ENRICH_TOOL
        )
        out: list[str] = [
            f"{job_id}: {count} LinkedIn views by {_enrich.COMPANY_ENRICH_TOOL} (max 1 per job)"
            for job_id, count in counts.items()
            if count > 1
        ]
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_company_views(self, *, run_visits: list[_link_log.LinkVisit]) -> list[str]:
        """Docu"""
        # A retry's summary only counts its own views, so first attempt and retry add up.
        if self.company_results is None:
            return []

        fallback_jobs: int = sum(result.linkedin_fallback_jobs for result in self.company_results)
        reported: int = sum(result.linkedin_page_views for result in self.company_results)
        logged: int = len([visit for visit in run_visits if visit.tool == _enrich.COMPANY_ENRICH_TOOL])
        out: list[str] = []
        if reported > fallback_jobs:
            out.append(
                f"{_enrich.COMPANY_ENRICH_TOOL}: {reported} LinkedIn views for {fallback_jobs} fallback jobs"
            )
        if logged != reported:
            out.append(
                f"{logged} linkedin_view lines of {_enrich.COMPANY_ENRICH_TOOL} in links.jsonl"
                f" since {self.since}, the company-enrich summaries say {reported}"
            )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _warn_counts(
        self, *, jobs: list[_job.Job], per_source: dict[_vocabulary.JobSource, int]
    ) -> list[str]:
        """Docu"""
        out: list[str] = [f"no jobs from {source}" for source, count in per_source.items() if count == 0]
        if not self.previous_count:
            return out
        if len(jobs) > PLAUSIBLE_FACTOR * self.previous_count * self.days:
            out.append(
                f"far more postings than normal: {len(jobs)} for {self.days} day(s),"
                f" the previous day had {self.previous_count}"
            )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _warn_description(self, *, job: _job.Job) -> list[str]:
        """Docu"""
        if not job.description:
            return [f"{job.job_id}: unresolved ({job.unresolved_reason})"] if job.unresolved_reason else []

        out: list[str] = []
        description: str = job.description.strip()
        folded: str = description.casefold()
        if len(description) < self.min_description:
            out.append(f"{job.job_id}: description is short ({len(description)} characters)")
        for ending in CUT_OFF_ENDINGS:
            if folded.endswith(ending):
                out.append(f"{job.job_id}: description looks cut off (ends with {ending!r})")
        if job.source == _vocabulary.JobSource.arbeitsagentur and description.endswith(BA_CUT_OFF_ENDING):
            out.append(f"{job.job_id}: Arbeitsagentur description cut off by the API (ends with '[…]')")
        is_matching: bool = job.title.casefold() in folded or job.company.casefold() in folded
        if job.description_source in WEB_SOURCES and not is_matching:
            out.append(f"{job.job_id}: {job.description_source} description names neither title nor company")
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_since_text(value: str) -> datetime.datetime:
    """Docu"""
    # A run id (20261207T060000) is a basic-format ISO time in local time.
    out: datetime.datetime = datetime.datetime.fromisoformat(value).astimezone()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def count_previous_day(*, paths: _paths.Paths) -> int | None:
    """Docu"""
    previous: _paths.Paths = paths.model_copy(update={"date": paths.date - datetime.timedelta(days=1)})
    if not previous.raw_jobs().exists():
        return None
    out: int = len(_job.load_jobs(path=previous.raw_jobs()))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="Check raw_jobs.json (Scrape stage).")
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument(
        "--since", type=compute_since_text, default=None, help="run start: run id or ISO time"
    )
    parser.add_argument("--ids-file", type=pathlib.Path, default=None)
    parser.add_argument("--enrich-summary", type=pathlib.Path, nargs="*", default=None)
    parser.add_argument("--company-urls", type=pathlib.Path, default=None)
    parser.add_argument("--company-summary", type=pathlib.Path, nargs="*", default=None)
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)

    report: _report.CheckReport
    if not paths.raw_jobs().exists():
        report = _report.CheckReport(errors=[f"missing: {paths.raw_jobs()}"], warnings=[])
        _io.emit(model=report)
        sys.exit(report.compute_exit_code())
    try:
        jobs: list[_job.Job] = _job.load_jobs(path=paths.raw_jobs())
    except pydantic.ValidationError as exc:
        report = _report.CheckReport(errors=[f"raw_jobs.json does not match the schema: {exc}"], warnings=[])
        _io.emit(model=report)
        sys.exit(report.compute_exit_code())
    # ____________________________________________________________________________________________________

    search_config: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())
    ids_text: str = args.ids_file.read_text(encoding="utf-8") if args.ids_file else ""
    url_requests: list[_enrich.UrlRequest] | None = None
    if args.company_urls:
        url_requests = _enrich.parse_urls_file(
            text=args.company_urls.read_text(encoding="utf-8"),
            job_boards=search_config.company_enrich.job_boards,
        )
    enrich_results: list[_enrich.EnrichResult] | None = None
    if args.enrich_summary:
        enrich_results = [
            _enrich.EnrichResult.model_validate_json(path.read_bytes()) for path in args.enrich_summary
        ]
    company_results: list[_enrich.CompanyResult] | None = None
    if args.company_summary:
        company_results = [
            _enrich.CompanyResult.model_validate_json(path.read_bytes()) for path in args.company_summary
        ]
    checker: ScrapeChecker = ScrapeChecker(
        date=args.date,
        days=args.days,
        enrich_config=search_config.enrich,
        min_description=search_config.company_enrich.min_description,
        preselected_ids=_enrich.parse_ids(text=ids_text),
        since=args.since,
        visits=_link_log.load_visits(path=paths.links()),
        enrich_results=enrich_results,
        company_results=company_results,
        url_requests=url_requests,
        previous_count=count_previous_day(paths=paths),
    )
    report = checker.check(jobs=jobs)
    _io.emit(model=report)
    sys.exit(report.compute_exit_code())
