"""Docu"""

import socket
import subprocess
import time

import loguru
import playwright.sync_api

from bot.common import _config, _naming

EMPTY_PAGE_PREFIXES: list[str] = ["about:blank", "chrome://newtab", "chrome://new-tab-page"]
PORT_WAIT_S: float = 30.0


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_linkedin_window(*, urls: list[str]) -> bool:
    """Docu"""
    counted: list[str] = [
        url for url in urls if not any(url.startswith(prefix) for prefix in EMPTY_PAGE_PREFIXES)
    ]
    out: bool = bool(counted) and all(_naming.is_on_domain(url=url, domain="linkedin.com") for url in counted)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_port_open(*, port: int) -> bool:
    """Docu"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def create_chrome(*, settings: _config.ChromeSettings, start_url: str) -> None:
    """Docu"""
    settings.profile_dir.mkdir(parents=True, exist_ok=True)
    command: list[str] = [
        str(settings.exe),
        f"--remote-debugging-port={settings.port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={settings.profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        start_url,
    ]
    loguru.logger.info(f"starting bot Chrome: {settings.profile_dir=} {settings.port=}")
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    deadline: float = time.monotonic() + PORT_WAIT_S
    while not is_port_open(port=settings.port):
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"bot Chrome did not open its DevTools port in {PORT_WAIT_S} s: {settings.port=}"
            )
        time.sleep(0.5)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def create_connection(
    *, driver: playwright.sync_api.Playwright, settings: _config.ChromeSettings, start_url: str
) -> playwright.sync_api.Browser:
    """Docu"""
    # Only the bot profile listens on this port: the owner's personal Chrome is a separate process.
    if not is_port_open(port=settings.port):
        create_chrome(settings=settings, start_url=start_url)
    out: playwright.sync_api.Browser = driver.chromium.connect_over_cdp(f"http://127.0.0.1:{settings.port}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_linkedin_window_page(*, browser: playwright.sync_api.Browser) -> playwright.sync_api.Page | None:
    """Docu"""
    context: playwright.sync_api.BrowserContext = browser.contexts[0]
    urls_by_window: dict[int, list[str]] = {}
    anchor_by_window: dict[int, playwright.sync_api.Page] = {}
    for page in context.pages:
        session: playwright.sync_api.CDPSession = context.new_cdp_session(page)
        window_id: int = session.send("Browser.getWindowForTarget")["windowId"]
        session.detach()
        urls_by_window.setdefault(window_id, []).append(page.url)
        if _naming.is_on_domain(url=page.url, domain="linkedin.com"):
            anchor_by_window.setdefault(window_id, page)

    for window_id, urls in urls_by_window.items():
        if is_linkedin_window(urls=urls):
            return anchor_by_window[window_id]
    return None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def create_tab(*, browser: playwright.sync_api.Browser, url: str) -> playwright.sync_api.Page:
    """Docu"""
    context: playwright.sync_api.BrowserContext = browser.contexts[0]
    anchor: playwright.sync_api.Page | None = search_linkedin_window_page(browser=browser)
    if anchor is not None:
        # A new target opens in the focused window, so focus the LinkedIn window first.
        anchor.bring_to_front()

    session: playwright.sync_api.CDPSession = browser.new_browser_cdp_session()
    with context.expect_page() as page_info:
        session.send("Target.createTarget", {"url": url, "newWindow": anchor is None})
    session.detach()

    out: playwright.sync_api.Page = page_info.value
    out.wait_for_load_state("domcontentloaded")
    return out
