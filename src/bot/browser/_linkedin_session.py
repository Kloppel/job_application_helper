"""Docu"""

import argparse
import enum
import pathlib
import time
import typing
import urllib.parse

import loguru
import playwright.sync_api

from bot.browser import _chrome
from bot.common import _config, _io, _naming, _paths, _vocabulary

FEED_URL: str = "https://www.linkedin.com/feed/"
LOGIN_URL: str = "https://www.linkedin.com/login"
SESSION_COOKIE: str = "li_at"
POLL_S: float = 2.0
HANDOVER_PARTS: list[str] = ["/login", "/uas/login", "/checkpoint", "/challenge", "/authwall", "/signup"]
NAV_SELECTOR: str = "#global-nav, nav.global-nav"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SessionStatus(_vocabulary.StrEnum):
    """Docu"""

    error = enum.auto()
    logged_in = enum.auto()
    needs_owner = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SessionResult(_vocabulary.BaseModel):
    """Docu"""

    status: SessionStatus
    url: str | None
    nav_visible: bool
    detail: str

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def compute_exit_code(self) -> int:
        """Docu"""
        match self.status:
            case SessionStatus.logged_in:
                return 0
            case SessionStatus.needs_owner:
                return 2
            case SessionStatus.error:
                return 1
            case _ as unreachable:  # pragma: no cover
                typing.assert_never(unreachable)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_public_url(*, url: str) -> str:
    """Docu"""
    # Login and checkpoint URLs carry session tokens in the query; only scheme, host and path are reported.
    parts: urllib.parse.SplitResult = urllib.parse.urlsplit(url)
    out: str = urllib.parse.urlunsplit(parts._replace(query="", fragment=""))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_on_feed(*, url: str) -> bool:
    """Docu"""
    is_linkedin: bool = _naming.is_on_domain(url=url, domain="linkedin.com")
    out: bool = is_linkedin and urllib.parse.urlsplit(url).path.startswith("/feed")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_handover_page(*, url: str) -> bool:
    """Docu"""
    path: str = urllib.parse.urlsplit(url).path
    out: bool = any(path.startswith(part) for part in HANDOVER_PARTS)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkedinSession(_vocabulary.BaseModel, frozen=True):
    """Docu"""

    settings: _config.ChromeSettings
    login_timeout_s: int
    run_dir: pathlib.Path | None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def check(self) -> SessionResult:
        """Docu"""
        with playwright.sync_api.sync_playwright() as driver:
            browser: playwright.sync_api.Browser = _chrome.create_connection(
                driver=driver, settings=self.settings, start_url=FEED_URL
            )
            page: playwright.sync_api.Page = self._get_linkedin_page(browser=browser)
            # A login or checkpoint page in progress (e.g. an email code) stays where it is.
            if not is_handover_page(url=page.url):
                page.goto(
                    FEED_URL, wait_until="domcontentloaded", timeout=self.settings.page_timeout_s * 1_000
                )
            if not self._is_logged_in(page=page) and not is_handover_page(url=page.url):
                page.goto(
                    LOGIN_URL, wait_until="domcontentloaded", timeout=self.settings.page_timeout_s * 1_000
                )

            if not self._is_logged_in(page=page):
                # The only time the bot Chrome comes to the front: the owner has to log in by hand.
                page.bring_to_front()
                _chrome.activate_chrome(settings=self.settings)
            deadline: float = time.monotonic() + self.login_timeout_s
            while not self._is_logged_in(page=page) and time.monotonic() < deadline:
                # Login, CAPTCHA, 2FA and checkpoints are the owner's: the tool only waits.
                time.sleep(POLL_S)

            out: SessionResult = self._build_result(page=page)
            if out.status != SessionStatus.logged_in:
                self._save_screenshot(page=page)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _get_linkedin_page(*, browser: playwright.sync_api.Browser) -> playwright.sync_api.Page:
        """Docu"""
        anchor: playwright.sync_api.Page | None = _chrome.search_linkedin_window_page(browser=browser)
        if anchor is not None:
            return anchor
        out: playwright.sync_api.Page = _chrome.create_tab(browser=browser, url=FEED_URL)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _is_logged_in(*, page: playwright.sync_api.Page) -> bool:
        """Docu"""
        cookie_names: list[str] = [
            cookie["name"] for cookie in page.context.cookies("https://www.linkedin.com")
        ]
        out: bool = is_on_feed(url=page.url) and SESSION_COOKIE in cookie_names
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _build_result(self, *, page: playwright.sync_api.Page) -> SessionResult:
        """Docu"""
        url: str = compute_public_url(url=page.url)
        is_logged_in: bool = self._is_logged_in(page=page)
        nav_visible: bool = page.locator(NAV_SELECTOR).first.is_visible() if is_logged_in else False
        if is_logged_in:
            status: SessionStatus = SessionStatus.logged_in
            detail: str = "on /feed with a session cookie"
        else:
            status = SessionStatus.needs_owner
            detail = f"not logged in after {self.login_timeout_s} s; log in by hand in the bot Chrome window"
        loguru.logger.info(f"{status=} {url=} {nav_visible=}")

        out: SessionResult = SessionResult(status=status, url=url, nav_visible=nav_visible, detail=detail)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _save_screenshot(self, *, page: playwright.sync_api.Page) -> None:
        """Docu"""
        if self.run_dir is None:
            return
        self.run_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=self.run_dir / "linkedin_session.png")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Confirm the LinkedIn login of the bot Chrome."
    )
    parser.add_argument("--run-dir", type=pathlib.Path, default=None)
    parser.add_argument("--login-timeout", type=int, default=None)
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    login_timeout_s: int = (
        settings.chrome.login_timeout_s if args.login_timeout is None else args.login_timeout
    )
    session: LinkedinSession = LinkedinSession(
        settings=settings.chrome, login_timeout_s=login_timeout_s, run_dir=args.run_dir
    )
    try:
        result: SessionResult = session.check()
    except (playwright.sync_api.Error, RuntimeError) as exc:
        loguru.logger.exception("linkedin-session failed")
        result = SessionResult(status=SessionStatus.error, url=None, nav_visible=False, detail=str(exc))
    _io.emit(model=result)
    raise SystemExit(result.compute_exit_code())
