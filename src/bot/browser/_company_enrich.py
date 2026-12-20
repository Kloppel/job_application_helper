"""Docu"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import pathlib
import random
import re
import time
import urllib.parse

import loguru
import playwright.sync_api
import pydantic
import trafilatura

from bot.browser import _chrome, _linkedin_enrich
from bot.common import _config, _io, _paths, _vocabulary
from bot.model import _enrich, _job, _link_log

TITLE_START_SHARE: float = 0.25
TRAILER_START_SHARE: float = 0.4
MAX_CUT_SHARE: float = 0.5
# Ticket 05 (main tests/test_posting_text.py::test_expired_and_short_pages_are_rejected).
# 0/930 descriptions of data/jobs/2026-12-14 contain any of them, so no valid posting is rejected.
EXPIRED_PHRASES: list[str] = [
    "bereits besetzt",
    "job has expired",
    "nicht mehr verfügbar",
    "no longer accepting applications",
    "no longer available",
    "position has been filled",
]
# main tests/test_posting_text.py::test_clean_description_cuts_tagline_buttons_and_faq_but_keeps_contact
# (ticket 05); "apply now" is a line of 4/907 descriptions of data/jobs/2026-12-14.
BUTTON_LINES: set[str] = {"apply now", "jetzt bewerben", "merken", "teilen"}
# main tests/test_posting_text.py::test_clean_description_* (ticket 05).
TRAILER_HEADINGS: set[str] = {"bewerbungstipps", "datenschutz", "faq", "ähnliche jobs"}
TITLE_NOISE: set[str] = {"m", "w", "d", "f", "x", "mwd", "fmx", "mfd", "all", "genders", "gn", "div", "in"}
JSON_LD: re.Pattern[str] = re.compile(
    r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL
)
BLOCK_END: re.Pattern[str] = re.compile(r"<br\s*/?>|</(?:p|h[1-6]|div|ul|ol|tr)>", re.IGNORECASE)
LIST_ITEM: re.Pattern[str] = re.compile(r"<li\b[^>]*>", re.IGNORECASE)
TAG: re.Pattern[str] = re.compile(r"<[^>]+>")
# Spezialist*in, Spezialist:in and Spezialist_in all become "spezialistin", like "SpezialistIn".
GENDER_STAR: re.Pattern[str] = re.compile(r"[*:_]in\b", re.IGNORECASE)
META_REFRESH: re.Pattern[str] = re.compile(
    r"<meta[^>]*http-equiv=[\"']?refresh[\"']?[^>]*content=[\"'][^\"']*?url\s*=\s*['\"]?([^\"'>\s]+)",
    re.IGNORECASE,
)
# page.content() misses text inside web components; getHTML serializes their open shadow roots too.
SERIALIZE_JS: str = """() => {
  const roots = [];
  const collect = (root) => {
    for (const element of root.querySelectorAll("*")) {
      if (element.shadowRoot) {
        roots.push(element.shadowRoot);
        collect(element.shadowRoot);
      }
    }
  };
  collect(document);
  const inner = document.documentElement.getHTML({serializableShadowRoots: true, shadowRoots: roots});
  return "<html>" + inner + "</html>";
}"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class JsonLdPosting(_vocabulary.BaseModel):
    """Docu"""

    title: str
    description: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class EmployerPage(_vocabulary.BaseModel):
    """Docu"""

    markup: str
    page_title: str
    heading: str
    final_url: str | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class PageVerdict(_vocabulary.BaseModel):
    """Docu"""

    description: str | None = None
    reason: str | None = None
    chars_before: int = 0
    is_company_mentioned: bool = False
    final_url: str | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class FallbackCount(_vocabulary.BaseModel):
    """Docu"""

    jobs: int
    page_views: int


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_refresh_url(*, markup: str, base_url: str) -> str | None:
    """Docu"""
    match: re.Match[str] | None = META_REFRESH.search(markup)
    if match is None:
        return None
    out: str = urllib.parse.urljoin(base_url, match.group(1))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def html_to_text(*, markup: str) -> str:
    """Docu"""
    # JSON-LD descriptions are often escaped HTML ("&lt;p&gt;"), so unescape before and after the tag strip.
    unescaped: str = html.unescape(markup)
    with_bullets: str = LIST_ITEM.sub("\n- ", unescaped)
    with_breaks: str = BLOCK_END.sub("\n", with_bullets)
    plain: str = html.unescape(TAG.sub(" ", with_breaks))
    lines: list[str] = [" ".join(line.split()) for line in plain.splitlines()]
    out: str = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_job_postings(*, node: pydantic.JsonValue) -> list[dict[str, pydantic.JsonValue]]:
    """Docu"""
    out: list[dict[str, pydantic.JsonValue]] = []
    if isinstance(node, list):
        for item in node:
            out.extend(search_job_postings(node=item))
        return out
    if not isinstance(node, dict):
        return out

    node_type: pydantic.JsonValue = node.get("@type")
    is_posting: bool = node_type == "JobPosting" or (
        isinstance(node_type, list) and "JobPosting" in node_type
    )
    if is_posting:
        out.append(node)
    for value in node.values():
        out.extend(search_job_postings(node=value))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def extract_job_posting(*, markup: str) -> JsonLdPosting | None:
    """Docu"""
    for block in JSON_LD.findall(markup):
        try:
            data: pydantic.JsonValue = json.loads(block)
        except json.JSONDecodeError:
            loguru.logger.debug("skipped a JSON-LD block that is not valid JSON")
            continue
        for posting in search_job_postings(node=data):
            title: pydantic.JsonValue = posting.get("title")
            description: pydantic.JsonValue = posting.get("description")
            if isinstance(title, str) and isinstance(description, str):
                out: JsonLdPosting = JsonLdPosting(title=title, description=html_to_text(markup=description))
                return out
    return None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_title_tokens(*, title: str) -> set[str]:
    """Docu"""
    joined: str = GENDER_STAR.sub("in", title)
    tokens: list[str] = re.findall(r"[a-z0-9äöüß+#]+", joined.casefold())
    out: set[str] = {token for token in tokens if token not in TITLE_NOISE}
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_title_score(*, job_title: str, found: str) -> float:
    """Docu"""
    expected_tokens: set[str] = compute_title_tokens(title=job_title)
    if not expected_tokens:
        return 0.0
    found_tokens: set[str] = compute_title_tokens(title=found)
    out: float = len(expected_tokens & found_tokens) / len(expected_tokens)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def clean_description(*, text: str, job_title: str, min_chars: int) -> str:
    """Docu"""
    lines: list[str] = text.splitlines()
    start: int | None = None
    end: int = len(lines)
    offset: int = 0
    for position, line in enumerate(lines):
        is_title: bool = compute_title_score(job_title=job_title, found=line) == 1.0
        if start is None and is_title and offset <= len(text) * TITLE_START_SHARE:
            start = position
        if line.strip().casefold() in TRAILER_HEADINGS and offset >= len(text) * TRAILER_START_SHARE:
            end = position
            break
        offset += len(line) + 1

    kept: list[str] = []
    seen: set[str] = set()
    for line in lines[start or 0 : end]:
        key: str = line.strip().casefold()
        if key in BUTTON_LINES or key in seen:
            continue
        if key:
            seen.add(key)
        kept.append(line)
    cleaned: str = "\n".join(kept).strip()
    loguru.logger.debug(f"clean_description: {len(text)=} {len(cleaned)=} {start=} {end=}")

    # A cut of more than half is more likely a wrong trailer heading than real clutter.
    if len(cleaned) < len(text) * MAX_CUT_SHARE or len(cleaned) < min_chars:
        return text
    return cleaned


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def judge_text(*, text: str, label: str, job_title: str, config: _config.CompanyEnrichConfig) -> PageVerdict:
    """Docu"""
    lowered: str = text.casefold()
    if any(phrase in lowered for phrase in EXPIRED_PHRASES):
        return PageVerdict(reason="posting expired")
    cleaned: str = clean_description(text=text, job_title=job_title, min_chars=config.min_description)
    if len(cleaned) < config.min_description:
        return PageVerdict(reason=f"{label} is too short")

    out: PageVerdict = PageVerdict(description=cleaned, chars_before=len(text))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def judge_page(*, page: EmployerPage, job: _job.Job, config: _config.CompanyEnrichConfig) -> PageVerdict:
    """Docu"""
    plain_text: str = html_to_text(markup=page.markup)
    posting: JsonLdPosting | None = extract_job_posting(markup=page.markup)
    if posting is not None:
        if compute_title_score(job_title=job.title, found=posting.title) < config.title_match:
            return PageVerdict(reason=f"JSON-LD title does not match: {posting.title!r}")
        verdict: PageVerdict = judge_text(
            text=posting.description, label="JSON-LD description", job_title=job.title, config=config
        )
    else:
        if _enrich.is_application_form(text=plain_text):
            return PageVerdict(reason="page is an application form")
        main_text: str | None = trafilatura.extract(page.markup)
        if not main_text:
            return PageVerdict(reason="no main text on the page")
        heading_score: float = compute_title_score(job_title=job.title, found=page.heading)
        page_title_score: float = compute_title_score(job_title=job.title, found=page.page_title)
        if max(heading_score, page_title_score) < config.title_match:
            return PageVerdict(reason=f"page title does not match: {page.heading or page.page_title!r}")
        verdict = judge_text(text=main_text, label="main text", job_title=job.title, config=config)
    if verdict.description is None:
        return verdict

    is_company_mentioned: bool = job.company.casefold() in plain_text.casefold()
    out: PageVerdict = verdict.model_copy(update={"is_company_mentioned": is_company_mentioned})
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_fallback_ids(*, jobs: list[_job.Job], visits: list[_link_log.LinkVisit]) -> list[str]:
    """Docu"""
    preselected: set[str] = set()
    fallback_viewed: set[str] = set()
    for visit in visits:
        if visit.kind != _link_log.LinkKind.linkedin_view or visit.job_id is None:
            continue
        if visit.tool == _enrich.LINKEDIN_ENRICH_TOOL:
            preselected.add(visit.job_id)
        if visit.tool == _enrich.COMPANY_ENRICH_TOOL:
            fallback_viewed.add(visit.job_id)

    out: list[str] = []
    for job in jobs:
        is_candidate: bool = job.job_id in preselected and not job.description and not job.is_closed
        has_view_left: bool = job.external_apply_url is not None or job.job_id not in fallback_viewed
        if is_candidate and has_view_left:
            out.append(job.job_id)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_result(
    *, verdicts: dict[str, PageVerdict], missing: list[_enrich.Failure], fallback_count: FallbackCount
) -> _enrich.CompanyResult:
    """Docu"""
    resolved: list[_enrich.ResolvedJob] = []
    unresolved: list[_enrich.Failure] = list(missing)
    for job_id, verdict in verdicts.items():
        if verdict.reason is not None:
            unresolved.append(_enrich.Failure(job_id=job_id, reason=verdict.reason))
            continue
        resolved_job: _enrich.ResolvedJob = _enrich.ResolvedJob(
            job_id=job_id,
            chars_before=verdict.chars_before,
            chars_after=len(verdict.description or ""),
            is_company_mentioned=verdict.is_company_mentioned,
        )
        resolved.append(resolved_job)

    out: _enrich.CompanyResult = _enrich.CompanyResult(
        resolved=resolved,
        unresolved=unresolved,
        linkedin_fallback_jobs=fallback_count.jobs,
        linkedin_page_views=fallback_count.page_views,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CompanyEnricher(_vocabulary.BaseModel, frozen=True):
    """Docu"""

    paths: _paths.Paths
    settings: _config.Settings
    config: _config.CompanyEnrichConfig
    is_refresh: bool
    with_linkedin_fallback: bool

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def enrich(self, *, requests: list[_enrich.UrlRequest]) -> _enrich.CompanyResult:
        """Docu"""
        jobs: list[_job.Job] = _job.load_jobs(path=self.paths.raw_jobs())
        index_by_id: dict[str, int] = {job.job_id: position for position, job in enumerate(jobs)}
        verdicts: dict[str, PageVerdict] = {}
        missing: list[_enrich.Failure] = []
        with playwright.sync_api.sync_playwright() as driver:
            browser: playwright.sync_api.Browser = _chrome.create_connection(
                driver=driver, settings=self.settings.chrome, start_url="about:blank"
            )
            for request in requests:
                if request.job_id not in index_by_id:
                    missing.append(_enrich.Failure(job_id=request.job_id, reason="not in raw_jobs.json"))
                    continue
                job: _job.Job = jobs[index_by_id[request.job_id]]
                if job.description and not self.is_refresh:
                    loguru.logger.info(f"kept the existing description: {job.job_id}")
                    continue
                if request.url is None:
                    verdict: PageVerdict = PageVerdict(reason=f"no posting found: {request.note}")
                else:
                    verdict = self._read_employer_page(browser=browser, job=job, url=str(request.url))
                verdicts[job.job_id] = verdict
                jobs[index_by_id[job.job_id]] = self._apply_verdict(
                    job=job, verdict=verdict, description_source=request.description_source
                )
                _job.save_jobs(path=self.paths.raw_jobs(), jobs=jobs)

            fallback_count: FallbackCount = FallbackCount(jobs=0, page_views=0)
            if self.with_linkedin_fallback:
                fallback_count = self._run_linkedin_fallbacks(browser=browser, jobs=jobs, verdicts=verdicts)

        out: _enrich.CompanyResult = build_result(
            verdicts=verdicts, missing=missing, fallback_count=fallback_count
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _run_linkedin_fallbacks(
        self, *, browser: playwright.sync_api.Browser, jobs: list[_job.Job], verdicts: dict[str, PageVerdict]
    ) -> FallbackCount:
        """Docu"""
        visits: list[_link_log.LinkVisit] = _link_log.load_visits(path=self.paths.links())
        fallback_ids: list[str] = search_fallback_ids(jobs=jobs, visits=visits)
        index_by_id: dict[str, int] = {job.job_id: position for position, job in enumerate(jobs)}
        tried: int = 0
        page_views: int = 0
        is_blocked: bool = False
        for job_id in fallback_ids:
            job: _job.Job = jobs[index_by_id[job_id]]
            verdict: PageVerdict | None = None
            if not is_blocked:
                has_viewed: bool = page_views > 0
                is_view_needed: bool = job.external_apply_url is None
                verdict = self._run_linkedin_fallback(browser=browser, job=job, has_viewed=has_viewed)
                tried += 1
                page_views += 1 if is_view_needed else 0
            if verdict is None:
                # AGENTS.md 2g: unsolved jobs stay as unresolved, also after a LinkedIn block.
                is_blocked = True
                verdict = PageVerdict(reason="LinkedIn fallback stopped: LinkedIn blocked")
            verdicts[job_id] = verdict
            jobs[index_by_id[job_id]] = self._apply_verdict(
                job=job, verdict=verdict, description_source=_vocabulary.DescriptionSource.company_site
            )
            _job.save_jobs(path=self.paths.raw_jobs(), jobs=jobs)

        out: FallbackCount = FallbackCount(jobs=tried, page_views=page_views)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _run_linkedin_fallback(
        self, *, browser: playwright.sync_api.Browser, job: _job.Job, has_viewed: bool
    ) -> PageVerdict | None:
        """Docu"""
        employer_url: str | None = str(job.external_apply_url) if job.external_apply_url else None
        if employer_url is None:
            if has_viewed:
                time.sleep(_linkedin_enrich.compute_pause_s(settings=self.settings.linkedin))
            try:
                employer_url = self._read_apply_target(browser=browser, job=job)
            except _linkedin_enrich.LinkedinBlockedError as exc:
                loguru.logger.error(f"LinkedIn fallback stopped: {exc}")
                return None
        if employer_url is None:
            return PageVerdict(reason="no employer link on LinkedIn")

        out: PageVerdict = self._read_employer_page(browser=browser, job=job, url=employer_url)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _read_apply_target(self, *, browser: playwright.sync_api.Browser, job: _job.Job) -> str | None:
        """Docu"""
        with _linkedin_enrich.open_linkedin_view(
            browser=browser,
            settings=self.settings.chrome,
            view_url=str(job.url),
            links_path=self.paths.links(),
            job_id=job.job_id,
            tool=_enrich.COMPANY_ENRICH_TOOL,
            screenshot_dir=None,
        ) as page:
            out: str | None = _linkedin_enrich.read_apply_target(
                page=page, links_path=self.paths.links(), job_id=job.job_id, tool=_enrich.COMPANY_ENRICH_TOOL
            )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _apply_verdict(
        self, *, job: _job.Job, verdict: PageVerdict, description_source: _vocabulary.DescriptionSource
    ) -> _job.Job:
        """Docu"""
        changes: dict[str, pydantic.JsonValue] = {"unresolved_reason": verdict.reason}
        if verdict.description is not None:
            changes.update(
                description=verdict.description,
                description_source=description_source.value,
                description_url=verdict.final_url,
            )
        elif self.is_refresh:
            changes.update(description=None, description_source=None, description_url=None)
        loguru.logger.info(f"{job.job_id}: {verdict.reason or 'description found'} ({verdict.final_url})")

        out: _job.Job = job.with_changes(changes=changes)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _read_employer_page(
        self, *, browser: playwright.sync_api.Browser, job: _job.Job, url: str
    ) -> PageVerdict:
        """Docu"""
        time.sleep(random.uniform(self.config.delay_s.min_s, self.config.delay_s.max_s))
        try:
            page: EmployerPage = self._load_page(browser=browser, url=url)
        except playwright.sync_api.Error as exc:
            verdict: PageVerdict = PageVerdict(reason=f"page error: {exc}")
        else:
            judged: PageVerdict = judge_page(page=page, job=job, config=self.config)
            verdict = judged.model_copy(update={"final_url": page.final_url})

        visit: _link_log.LinkVisit = _link_log.LinkVisit(
            ts=datetime.datetime.now(tz=datetime.UTC),
            tool=_enrich.COMPANY_ENRICH_TOOL,
            kind=_link_log.LinkKind.employer_page,
            job_id=job.job_id,
            url=_linkedin_enrich.unwrap_redirect(url=url),
            final_url=verdict.final_url,
            result=_link_log.VisitResult.ok if verdict.reason is None else _link_log.VisitResult.rejected,
            reason=verdict.reason,
        )
        _link_log.append_visit(path=self.paths.links(), visit=visit)
        return verdict

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _load_page(self, *, browser: playwright.sync_api.Browser, url: str) -> EmployerPage:
        """Docu"""
        timeout_ms: int = self.settings.chrome.page_timeout_s * 1_000
        tab: playwright.sync_api.Page = _chrome.create_tab(browser=browser, url="about:blank")
        try:
            tab.goto(url, wait_until="load", timeout=timeout_ms)
            markup: str = tab.evaluate(SERIALIZE_JS)
            # Redirect pages (e.g. Broadbean) forward by a meta refresh; follow it once.
            refresh_url: str | None = search_refresh_url(markup=markup, base_url=tab.url)
            if refresh_url is not None:
                tab.goto(refresh_url, wait_until="load", timeout=timeout_ms)
                markup = tab.evaluate(SERIALIZE_JS)
            heading_locator: playwright.sync_api.Locator = tab.locator("h1").first
            out: EmployerPage = EmployerPage(
                markup=markup,
                page_title=tab.title(),
                heading=heading_locator.inner_text() if heading_locator.count() else "",
                final_url=_linkedin_enrich.unwrap_redirect(url=tab.url),
            )
        finally:
            tab.close()
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Read job descriptions from employer pages."
    )
    parser.add_argument("--urls-file", type=pathlib.Path, required=True)
    parser.add_argument("--linkedin-fallback", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    search: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())
    config: _config.CompanyEnrichConfig = search.company_enrich
    requests: list[_enrich.UrlRequest] = _enrich.parse_urls_file(
        text=args.urls_file.read_text(encoding="utf-8"), job_boards=config.job_boards
    )
    enricher: CompanyEnricher = CompanyEnricher(
        paths=paths,
        settings=settings,
        config=config,
        is_refresh=args.refresh,
        with_linkedin_fallback=args.linkedin_fallback and config.linkedin_fallback,
    )
    result: _enrich.CompanyResult = enricher.enrich(requests=requests)
    _io.emit(model=result)
