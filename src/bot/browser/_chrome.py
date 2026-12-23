"""Docu"""

import json
import pathlib
import socket
import subprocess
import sys
import time

import loguru
import playwright.sync_api
import pydantic
import urllib3
import websockets.sync.client

from bot.common import _config, _naming, _vocabulary

EMPTY_PAGE_PREFIXES: list[str] = ["about:blank", "chrome://newtab", "chrome://new-tab-page"]
PORT_WAIT_S: float = 30.0
BLANK_TARGET_ID: int = 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DevToolsTarget(_vocabulary.WireModel):
    """Docu"""

    type: str
    url: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DevToolsVersion(_vocabulary.WireModel):
    """Docu"""

    web_socket_debugger_url: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CdpAnswer(_vocabulary.WireModel):
    """Docu"""

    id: int
    error: pydantic.JsonValue = None


DevToolsTargetList: pydantic.TypeAdapter[list[DevToolsTarget]] = pydantic.TypeAdapter(list[DevToolsTarget])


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
def build_start_command(*, settings: _config.ChromeSettings, start_url: str) -> list[str]:
    """Docu"""
    # Chrome activates itself on start even with `open -g`; started hidden (-j) it stays behind the owner's
    # windows, also when it opens tabs later (measured 2026-12-20). -n keeps the owner's Chrome out of it.
    bundles: list[pathlib.Path] = [parent for parent in settings.exe.parents if parent.suffix == ".app"]
    launcher: list[str] = (
        ["open", "-g", "-j", "-n", "-a", str(bundles[0]), "--args"] if bundles else [str(settings.exe)]
    )
    out: list[str] = [
        *launcher,
        f"--remote-debugging-port={settings.port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={settings.profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        # A hidden window counts as occluded: without these flags Chrome throttles its pages and lazy content
        # may not load.
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        start_url,
    ]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def activate_chrome(*, settings: _config.ChromeSettings) -> None:
    """Docu"""
    # Page.bring_to_front only switches the tab inside Chrome. The bot Chrome shares its app bundle with the
    # owner's Chrome, so `open -a <bundle>` may raise the owner's instance: raise the process that holds the
    # DevTools port instead.
    if sys.platform != "darwin":
        return
    lsof: subprocess.CompletedProcess[str] = subprocess.run(
        ["lsof", "-t", f"-iTCP:{settings.port}", "-sTCP:LISTEN"], capture_output=True, text=True, check=False
    )
    pids: list[str] = lsof.stdout.split()
    if not pids:
        loguru.logger.warning(f"no process listens on {settings.port=}; bot Chrome not activated")
        return
    script: str = (
        f'tell application "System Events" to tell (first process whose unix id is {pids[0]})'
        " to set {visible, frontmost} to {true, true}"
    )
    osascript: subprocess.CompletedProcess[str] = subprocess.run(
        ["osascript", "-e", script], capture_output=True, text=True, check=False
    )
    if osascript.returncode != 0:
        loguru.logger.warning(f"bot Chrome not activated: {osascript.stderr.strip()}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def create_chrome(*, settings: _config.ChromeSettings, start_url: str) -> None:
    """Docu"""
    settings.profile_dir.mkdir(parents=True, exist_ok=True)
    command: list[str] = build_start_command(settings=settings, start_url=start_url)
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
def create_window_if_none(*, port: int) -> None:
    """Docu"""
    # Run 20261220T180858 met a bot Chrome without a window, and connect_over_cdp failed with
    # "Browser.setDownloadBehavior: Browser context management is not supported". A background target on the
    # browser endpoint opens a window and keeps the owner's app in front; PUT /json/new brings Chrome to the
    # front (measured 2026-12-20).
    base_url: str = f"http://127.0.0.1:{port}"
    targets: list[DevToolsTarget] = DevToolsTargetList.validate_json(
        urllib3.request("GET", f"{base_url}/json/list").data
    )
    if any(target.type == "page" for target in targets):
        return

    version: DevToolsVersion = DevToolsVersion.model_validate_json(
        urllib3.request("GET", f"{base_url}/json/version").data
    )
    command: str = json.dumps(
        {
            "id": BLANK_TARGET_ID,
            "method": "Target.createTarget",
            "params": {"url": "about:blank", "newWindow": True, "background": True},
        }
    )
    with websockets.sync.client.connect(version.web_socket_debugger_url, max_size=None) as connection:
        connection.send(command)
        answer: CdpAnswer = CdpAnswer.model_validate_json(connection.recv())
    if answer.id != BLANK_TARGET_ID or answer.error is not None:
        raise RuntimeError(f"bot Chrome has no window and opened none: {port=} {answer=}")
    loguru.logger.info(f"bot Chrome had no window: opened a background about:blank window on {port=}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def create_connection(
    *, driver: playwright.sync_api.Playwright, settings: _config.ChromeSettings, start_url: str
) -> playwright.sync_api.Browser:
    """Docu"""
    # Only the bot profile listens on this port: the owner's personal Chrome is a separate process.
    if not is_port_open(port=settings.port):
        create_chrome(settings=settings, start_url=start_url)
    else:
        create_window_if_none(port=settings.port)
    out: playwright.sync_api.Browser = driver.chromium.connect_over_cdp(f"http://127.0.0.1:{settings.port}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_linkedin_window_page(*, browser: playwright.sync_api.Browser) -> playwright.sync_api.Page | None:
    """Docu"""
    context: playwright.sync_api.BrowserContext = browser.contexts[0]
    urls_by_window: dict[int, list[str]] = {}
    anchor_by_window: dict[int, playwright.sync_api.Page] = {}
    for page in context.pages:
        window_id: int = _search_window_id(page=page)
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
    # A visible Chrome comes to the front on window.open; a background target never does (measured
    # 2026-12-20). The background tab lands in the last active bot window, so it is moved to a new background
    # window when that is not the LinkedIn window (window rules, AGENTS.md Stage 1).
    anchor: playwright.sync_api.Page | None = search_linkedin_window_page(browser=browser)
    page: playwright.sync_api.Page = _open_background_target(
        browser=browser, url=url, is_new_window=anchor is None
    )
    if anchor is not None and _search_window_id(page=anchor) != _search_window_id(page=page):
        page.close()
        page = _open_background_target(browser=browser, url=url, is_new_window=True)
    page.wait_for_load_state("domcontentloaded")
    return page


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _open_background_target(
    *, browser: playwright.sync_api.Browser, url: str, is_new_window: bool
) -> playwright.sync_api.Page:
    """Docu"""
    context: playwright.sync_api.BrowserContext = browser.contexts[0]
    with context.expect_page() as page_info:
        session: playwright.sync_api.CDPSession = browser.new_browser_cdp_session()
        session.send("Target.createTarget", {"url": url, "newWindow": is_new_window, "background": True})
        session.detach()
    out: playwright.sync_api.Page = page_info.value
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _search_window_id(*, page: playwright.sync_api.Page) -> int:
    """Docu"""
    session: playwright.sync_api.CDPSession = page.context.new_cdp_session(page)
    out: int = session.send("Browser.getWindowForTarget")["windowId"]
    session.detach()
    return out
