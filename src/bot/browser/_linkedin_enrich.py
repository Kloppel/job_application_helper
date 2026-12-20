"""Docu"""

from __future__ import annotations

import argparse
import collections.abc
import contextlib
import datetime
import pathlib
import random
import re
import time
import urllib.parse

import loguru
import playwright.sync_api
import pydantic

from bot.browser import _chrome, _linkedin_session
from bot.common import _config, _io, _naming, _paths, _vocabulary
from bot.model import _enrich, _job, _link_log, _ranking

APPLY_TAB_TIMEOUT_MS: int = 15_000
HEAD_CHARS: int = 2_000
MIN_DESCRIPTION_CHARS: int = 100

RELATIVE_DATE: re.Pattern[str] = re.compile(
    r"(?P<en_n>\d+|an?|one)\s+(?P<en_unit>minute|hour|day|week|month|year)s?\s+ago"
    r"|vor\s+(?P<de_n>\d+|einem|einer)\s+(?P<de_unit>minute|stunde|tag|woche|monat|jahr)"
    r"|(?P<now>just now|gerade eben)"
)
UNIT_DAYS: dict[str, int] = {
    "minute": 0,
    "hour": 0,
    "day": 1,
    "week": 7,
    "month": 30,
    "year": 365,
    "stunde": 0,
    "tag": 1,
    "woche": 7,
    "monat": 30,
    "jahr": 365,
}
CLOSED_PHRASES: list[str] = [
    "no longer accepting applications",
    "bewerbungen werden nicht mehr angenommen",
    "nimmt keine bewerbungen mehr an",
]
BLOCKED_TITLE_PARTS: list[str] = ["security verification", "sicherheitsüberprüfung", "captcha"]
BLOCKED_STATUSES: list[int] = [429, 999]
DESCRIPTION_START: list[str] = [
    "about the job",
    "info zum job",
    "info zur stelle",
    "details zum jobangebot",
    "über den job",
    "über die stelle",
]
# The collapsed about box ends in "… mehr" / "… see more"; a plain "more" inside a sentence stays.
EXPAND_LABEL: re.Pattern[str] = re.compile(
    r"\s*(?:…\s*(?:mehr anzeigen|mehr|see more|show more|more)?|(?:see|show) more)\s*$", re.IGNORECASE
)
DESCRIPTION_END: list[str] = [
    "show less",
    "see less",
    "weniger anzeigen",
    "about the company",
    "über das unternehmen",
    "set alert for similar jobs",
    "looking for talent?",
]
DESCRIPTION_SELECTORS: list[str] = [
    "#job-details",
    ".jobs-description__content",
    ".jobs-box__html-content",
]
EXPAND_SELECTOR: str = (
    "button[aria-label*='see more' i], button[aria-label*='mehr anzeigen' i], "
    "button.jobs-description__footer-button"
)
EASY_APPLY_SELECTOR: str = "button:has-text('Easy Apply'), button:has-text('Einfach bewerben')"
APPLY_SELECTOR: str = "[aria-label*='company website' i], [aria-label*='Unternehmenswebsite' i]"
TRACKING_PARAMS: list[str] = [
    "clickuid",
    "eBP",
    "etd",
    "feedId",
    "piq_uuid",
    "refId",
    "trackingId",
    "trk",
    "vendor",
]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkedinBlockedError(RuntimeError):
    """Docu"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkedinPage(_vocabulary.BaseModel):
    """Docu"""

    description: str | None
    is_easy_apply: bool
    listed_at: datetime.date | None
    is_closed: bool
    external_apply_url: str | None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_listed_at(*, text: str, today: datetime.date) -> datetime.date | None:
    """Docu"""
    match: re.Match[str] | None = RELATIVE_DATE.search(text.lower())
    if match is None:
        return None
    if match.group("now"):
        return today

    count_text: str = match.group("en_n") or match.group("de_n")
    unit: str = match.group("en_unit") or match.group("de_unit")
    count: int = int(count_text) if count_text.isdigit() else 1
    # ponytail: a month is 30 days and a year 365; LinkedIn's own wording is that coarse anyway.
    out: datetime.date = today - datetime.timedelta(days=count * UNIT_DAYS[unit])
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_closed_text(*, text: str) -> bool:
    """Docu"""
    lowered: str = text.lower()
    out: bool = any(phrase in lowered for phrase in CLOSED_PHRASES)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _search_description_start(*, lowered: str) -> int | None:
    """Docu"""
    starts: list[int] = [lowered.find(marker) for marker in DESCRIPTION_START if marker in lowered]
    out: int | None = min(starts) if starts else None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def extract_top_card(*, main_text: str) -> str:
    """Docu"""
    # "No longer accepting applications · 1 day ago" in the similar-jobs block below is another posting's.
    start: int | None = _search_description_start(lowered=main_text.lower())
    end: int = HEAD_CHARS if start is None else start
    out: str = main_text[:end]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def clean_about_text(*, text: str) -> str:
    """Docu"""
    stripped: str = text.strip()
    first_line: str = stripped.split("\n", 1)[0]
    if first_line.strip().lower() in DESCRIPTION_START:
        stripped = stripped[len(first_line) :].strip()
    out: str = EXPAND_LABEL.sub("", stripped).strip()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_pending_ids(*, job_ids: list[str], jobs: list[_job.Job]) -> list[str]:
    """Docu"""
    described: set[str] = {job.job_id for job in jobs if job.description}
    out: list[str] = [job_id for job_id in job_ids if job_id not in described]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_blocked(*, url: str, title: str, status: int | None) -> bool:
    """Docu"""
    lowered_title: str = title.lower()
    has_blocked_url: bool = _linkedin_session.is_handover_page(url=url)
    has_blocked_title: bool = any(part in lowered_title for part in BLOCKED_TITLE_PARTS)
    out: bool = has_blocked_url or has_blocked_title or status in BLOCKED_STATUSES
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def extract_description(*, main_text: str) -> str | None:
    """Docu"""
    lowered: str = main_text.lower()
    start: int | None = _search_description_start(lowered=lowered)
    if start is None:
        return None

    body_start: int = lowered.find("\n", start)
    if body_start == -1:
        return None
    ends: list[int] = [
        lowered.find(marker, body_start) for marker in DESCRIPTION_END if marker in lowered[body_start:]
    ]
    end: int = min(ends) if ends else len(main_text)
    out: str = main_text[body_start:end].strip()
    if len(out) < MIN_DESCRIPTION_CHARS:
        return None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def unwrap_redirect(*, url: str) -> str:
    """Docu"""
    parts: urllib.parse.SplitResult = urllib.parse.urlsplit(url)
    query: dict[str, list[str]] = urllib.parse.parse_qs(parts.query)
    if _naming.is_on_domain(url=url, domain="linkedin.com") and "url" in query:
        return unwrap_redirect(url=query["url"][0])

    kept: dict[str, list[str]] = {}
    for name, values in query.items():
        if not name.startswith("utm_") and name not in TRACKING_PARAMS:
            kept[name] = values
    cleaned: urllib.parse.SplitResult = parts._replace(query=urllib.parse.urlencode(kept, doseq=True))
    out: str = urllib.parse.urlunsplit(cleaned)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_pause_s(*, settings: _config.LinkedinSettings) -> float:
    """Docu"""
    out: float = settings.pause_scale_s * random.betavariate(settings.pause_alpha, settings.pause_beta)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_unchecked_ids(*, ranking: _ranking.Ranking, jobs: list[_job.Job]) -> list[str]:
    """Docu"""
    unchecked: set[str] = set()
    for job in jobs:
        if job.source == _vocabulary.JobSource.linkedin and job.listed_at is None:
            unchecked.add(job.job_id)
    out: list[str] = [ranked.job_id for ranked in ranking.selected if ranked.job_id in unchecked]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_apply_target(
    *, page: playwright.sync_api.Page, links_path: pathlib.Path, job_id: str, tool: str
) -> str | None:
    """Docu"""
    button: playwright.sync_api.Locator = page.locator(APPLY_SELECTOR).first
    if button.count() == 0:
        return None

    href: str | None = button.get_attribute("href")
    if href:
        target: str = unwrap_redirect(url=urllib.parse.urljoin(page.url, href))
        result: _link_log.VisitResult = _link_log.VisitResult.link
    else:
        # Clicked only to read the employer link in the new tab; that tab is closed at once.
        try:
            with page.context.expect_page(timeout=APPLY_TAB_TIMEOUT_MS) as page_info:
                button.click()
        except playwright.sync_api.TimeoutError:
            loguru.logger.warning(f"no employer tab after the apply click: {job_id=}")
            page.keyboard.press("Escape")
            return None
        employer_page: playwright.sync_api.Page = page_info.value
        employer_page.wait_for_load_state("domcontentloaded")
        target = unwrap_redirect(url=employer_page.url)
        result = _link_log.VisitResult.click
        employer_page.close()

    visit: _link_log.LinkVisit = _link_log.LinkVisit(
        ts=datetime.datetime.now(tz=datetime.UTC),
        tool=tool,
        kind=_link_log.LinkKind.linkedin_button,
        job_id=job_id,
        url=target,
        final_url=None,
        result=result,
    )
    _link_log.append_visit(path=links_path, visit=visit)
    out: str | None = target if target.startswith("http") else None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_description(*, page: playwright.sync_api.Page, main_text: str) -> str | None:
    """Docu"""
    for selector in DESCRIPTION_SELECTORS:
        locator: playwright.sync_api.Locator = page.locator(selector).first
        if locator.count() == 0:
            continue
        text: str = clean_about_text(text=locator.inner_text())
        if len(text) >= MIN_DESCRIPTION_CHARS:
            return text
    extracted: str | None = extract_description(main_text=main_text)
    out: str | None = clean_about_text(text=extracted) if extracted else None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_linkedin_page(
    *, page: playwright.sync_api.Page, links_path: pathlib.Path, job_id: str, tool: str
) -> LinkedinPage:
    """Docu"""
    expand: playwright.sync_api.Locator = page.locator(EXPAND_SELECTOR).first
    if expand.count() and expand.is_visible():
        expand.click()
    main: playwright.sync_api.Locator = page.locator("main").first
    main_text: str = main.inner_text() if main.count() else page.locator("body").inner_text()
    description: str | None = read_description(page=page, main_text=main_text)
    top_card: str = extract_top_card(main_text=main_text)
    listed_at: datetime.date | None = compute_listed_at(text=top_card, today=_io.compute_today())
    is_closed: bool = is_closed_text(text=top_card)
    is_easy_apply: bool = page.locator(EASY_APPLY_SELECTOR).count() > 0
    loguru.logger.debug(f"{job_id=} {listed_at=} {is_closed=} {is_easy_apply=} {bool(description)=}")

    external_apply_url: str | None = None
    if not is_closed and not is_easy_apply:
        external_apply_url = read_apply_target(page=page, links_path=links_path, job_id=job_id, tool=tool)

    out: LinkedinPage = LinkedinPage(
        description=description,
        is_easy_apply=is_easy_apply,
        listed_at=listed_at,
        is_closed=is_closed,
        external_apply_url=external_apply_url,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@contextlib.contextmanager
def open_linkedin_view(
    *,
    browser: playwright.sync_api.Browser,
    settings: _config.ChromeSettings,
    view_url: str,
    links_path: pathlib.Path,
    job_id: str,
    tool: str,
    screenshot_dir: pathlib.Path | None,
) -> collections.abc.Iterator[playwright.sync_api.Page]:
    """Docu"""
    page: playwright.sync_api.Page = _chrome.create_tab(browser=browser, url="about:blank")
    result: _link_log.VisitResult = _link_log.VisitResult.error
    try:
        response: playwright.sync_api.Response | None = page.goto(
            view_url, wait_until="domcontentloaded", timeout=settings.page_timeout_s * 1_000
        )
        status: int | None = response.status if response is not None else None
        is_view_blocked: bool = is_blocked(url=page.url, title=page.title(), status=status)
        result = _link_log.VisitResult.blocked if is_view_blocked else _link_log.VisitResult.ok
    finally:
        # Every view is logged, also a failed one; checkpoint URLs lose their query (session tokens).
        visit: _link_log.LinkVisit = _link_log.LinkVisit(
            ts=datetime.datetime.now(tz=datetime.UTC),
            tool=tool,
            kind=_link_log.LinkKind.linkedin_view,
            job_id=job_id,
            url=view_url,
            final_url=_linkedin_session.compute_public_url(url=page.url),
            result=result,
        )
        _link_log.append_visit(path=links_path, visit=visit)
    if is_view_blocked:
        if screenshot_dir is not None:
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshot_dir / f"linkedin_blocked_{job_id.replace(':', '_')}.png")
        # The checkpoint tab stays open: the owner solves it there.
        raise LinkedinBlockedError(f"LinkedIn shows a block sign: {job_id=} {status=} {page.url=}")
    page.locator("main").first.wait_for(timeout=settings.page_timeout_s * 1_000)
    try:
        yield page
    finally:
        page.close()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkedinEnricher(_vocabulary.BaseModel, frozen=True):
    """Docu"""

    paths: _paths.Paths
    settings: _config.Settings
    max_jobs: int
    run_dir: pathlib.Path | None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def enrich(self, *, job_ids: list[str]) -> _enrich.EnrichResult:
        """Docu"""
        if len(job_ids) > self.max_jobs:
            raise ValueError(
                f"more LinkedIn postings than the preselection allows: {len(job_ids)=} {self.max_jobs=}"
            )

        jobs: list[_job.Job] = _job.load_jobs(path=self.paths.raw_jobs())
        index_by_id: dict[str, int] = {job.job_id: position for position, job in enumerate(jobs)}
        failed: list[_enrich.Failure] = []
        valid_ids: list[str] = []
        for job_id in job_ids:
            if job_id not in index_by_id or not job_id.startswith("li:"):
                failed.append(_enrich.Failure(job_id=job_id, reason="not a LinkedIn job in raw_jobs.json"))
                continue
            valid_ids.append(job_id)

        opened: int = 0
        enriched: int = 0
        closed: int = 0
        stopped: str | None = None
        with playwright.sync_api.sync_playwright() as driver:
            browser: playwright.sync_api.Browser = _chrome.create_connection(
                driver=driver, settings=self.settings.chrome, start_url=_linkedin_session.FEED_URL
            )
            for position, job_id in enumerate(valid_ids):
                if stopped is not None:
                    failed.append(_enrich.Failure(job_id=job_id, reason=f"not opened: {stopped}"))
                    continue
                if position > 0:
                    pause_s: float = compute_pause_s(settings=self.settings.linkedin)
                    loguru.logger.info(f"pause {pause_s:.1f} s before {job_id}")
                    time.sleep(pause_s)

                job: _job.Job = jobs[index_by_id[job_id]]
                try:
                    updated: _job.Job = self._enrich_one(browser=browser, job=job)
                except LinkedinBlockedError as exc:
                    stopped = str(exc)
                    loguru.logger.error(stopped)
                    failed.append(_enrich.Failure(job_id=job_id, reason=stopped))
                    continue
                except playwright.sync_api.Error as exc:
                    loguru.logger.warning(f"posting failed: {job_id=} {exc}")
                    failed.append(_enrich.Failure(job_id=job_id, reason=f"page error: {exc}"))
                    opened += 1
                    continue

                opened += 1
                enriched += (
                    1 if updated.description_source == _vocabulary.DescriptionSource.linkedin_page else 0
                )
                closed += 1 if updated.is_closed else 0
                jobs[index_by_id[job_id]] = updated
                _job.save_jobs(path=self.paths.raw_jobs(), jobs=jobs)

        out: _enrich.EnrichResult = _enrich.EnrichResult(
            opened=opened, enriched=enriched, closed=closed, failed=failed, stopped=stopped
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _enrich_one(self, *, browser: playwright.sync_api.Browser, job: _job.Job) -> _job.Job:
        """Docu"""
        view_url: str = str(job.url)
        with open_linkedin_view(
            browser=browser,
            settings=self.settings.chrome,
            view_url=view_url,
            links_path=self.paths.links(),
            job_id=job.job_id,
            tool=_enrich.LINKEDIN_ENRICH_TOOL,
            screenshot_dir=self.run_dir,
        ) as page:
            linkedin_page: LinkedinPage = read_linkedin_page(
                page=page, links_path=self.paths.links(), job_id=job.job_id, tool=_enrich.LINKEDIN_ENRICH_TOOL
            )

        changes: dict[str, pydantic.JsonValue] = self._build_changes(
            job=job, linkedin_page=linkedin_page, view_url=view_url
        )
        out: _job.Job = job.with_changes(changes=changes)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _build_changes(
        *, job: _job.Job, linkedin_page: LinkedinPage, view_url: str
    ) -> dict[str, pydantic.JsonValue]:
        """Docu"""
        out: dict[str, pydantic.JsonValue] = {
            "is_closed": linkedin_page.is_closed,
            "easy_apply": linkedin_page.is_easy_apply,
        }
        if linkedin_page.listed_at is not None:
            out["listed_at"] = linkedin_page.listed_at.isoformat()
        if linkedin_page.external_apply_url is not None and job.external_apply_url is None:
            out["external_apply_url"] = linkedin_page.external_apply_url

        # A company_site or job_board description stays: it is the fuller source.
        is_replaceable: bool = job.description_source in {None, _vocabulary.DescriptionSource.linkedin_page}
        if linkedin_page.description and is_replaceable:
            out["description"] = linkedin_page.description
            out["description_source"] = _vocabulary.DescriptionSource.linkedin_page.value
            out["description_url"] = view_url
            out["unresolved_reason"] = None
        elif not job.description:
            out["unresolved_reason"] = "no description on the LinkedIn page"
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(description="Read the preselected LinkedIn postings.")
    ids_group: argparse._MutuallyExclusiveGroup = parser.add_mutually_exclusive_group(required=True)
    ids_group.add_argument("--ids-file", type=pathlib.Path)
    ids_group.add_argument("--check", action="store_true")
    parser.add_argument("--run-dir", type=pathlib.Path, default=None)
    parser.add_argument("--days", type=int, default=1)
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    search: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())
    jobs: list[_job.Job] = _job.load_jobs(path=paths.raw_jobs())
    if args.check:
        ranking: _ranking.Ranking = _ranking.Ranking.from_file(path=paths.ranking())
        job_ids: list[str] = search_unchecked_ids(ranking=ranking, jobs=jobs)
    else:
        ids_text: str = args.ids_file.read_text(encoding="utf-8")
        job_ids = search_pending_ids(job_ids=_enrich.parse_ids(text=ids_text), jobs=jobs)

    max_jobs: int = _enrich.compute_max_jobs(enrich=search.enrich, days=args.days)
    enricher: LinkedinEnricher = LinkedinEnricher(
        paths=paths, settings=settings, max_jobs=max_jobs, run_dir=args.run_dir
    )
    result: _enrich.EnrichResult = enricher.enrich(job_ids=job_ids)
    _io.emit(model=result)
    raise SystemExit(1 if result.stopped else 0)
