# Stage 1 – LinkedIn login (macOS)

`uv run linkedin-session [--run-dir DIR] [--login-timeout S]` (`src/bot/browser/_linkedin_session.py`)

- **Bot Chrome.** The tools drive the installed Google Chrome over the DevTools protocol (Playwright `connect_over_cdp`)
  on `127.0.0.1:9333` (`config/settings.toml` → `[chrome] port`). The bot uses its own profile,
  `~/Library/Application Support/BewerbungenBot/ChromeProfile` (`[chrome] profile_dir`). Chrome ≥ 136 refuses
  automation of the default profile, and the owner's personal Chrome is a separate process that is never touched.
- **Start.** If nothing listens on the port, the tool starts Chrome (in the background, see below) with `--remote-debugging-port=9333`,
  `--user-data-dir=<profile_dir>` and `--no-first-run` on the LinkedIn feed.
- **Background.** The bot Chrome never takes the focus from the owner. On macOS it starts through
  `open -g -j -n -a "<Chrome.app>" --args …` (hidden: Chrome activates itself on start even with `-g` alone), with
  flags that stop Chrome from throttling its hidden pages. Every tab and window is opened with `Target.createTarget`
  `background: true` (`window.open` pulls a visible Chrome to the front); a tab that lands outside the LinkedIn window
  is moved to a new background window. Nothing calls `bring_to_front`. Only exception: when the login check waits for the owner (login, CAPTCHA, 2FA, checkpoint), it
  brings that tab to the front and activates the bot Chrome: System Events raises the process that listens on the
  DevTools port (`open -a` could raise the owner's Chrome, which shares the app bundle). New tabs open with
  `noopener,noreferrer`, so employer sites see no linkedin.com referrer.
- **Window rules.** A window whose tabs are all LinkedIn (empty new-tab pages don't count) is reused; otherwise the
  tools open a new window and leave the other windows alone. `linkedin-enrich` and `company-enrich` open each page in a
  new tab of that window and close it after reading.
  Limit: a background tab always lands in the bot Chrome's last active window, and CDP has no focus-safe way to choose
  the window. `Target.activateTarget`, `bring_to_front` and `window.focus()` on the LinkedIn tab keep the owner's app in
  front but do not change Chrome's last active window while Chrome is in the background, and `Target.createTarget`
  has no window parameter (measured 2026-12-20, Chrome 159). So when the owner last used another bot window, each tab
  opens in a new background window instead (closed again with the tab); raising Chrome to place it is not allowed.
- **No window.** If the bot Chrome runs without any window, the tools first open a background `about:blank` window
  over the browser WebSocket (`Target.createTarget`, `background: true`; `PUT /json/new` would bring Chrome to the
  front). Run 20261220T180858 failed to connect to such a Chrome (`Browser.setDownloadBehavior: Browser context
  management is not supported`).
- **One-time manual login.** On the first run the tool opens the login page and waits `--login-timeout` seconds
  (default `[chrome] login_timeout_s` = 300) for the owner to log in by hand. No password is stored; the session cookie
  stays in the bot profile, so later runs are logged in automatically.
- **Logged in** = on `/feed` **and** the `li_at` session cookie exists. `nav_visible` reports the global navigation.
  CAPTCHA, 2FA and `/checkpoint` pages are the owner's: the tool only waits, it never works around them.
  If the reused tab is already on a login or checkpoint page, the tool never navigates away from it, so a login
  in progress (e.g. waiting for an email code) is kept. When `linkedin-enrich` or `company-enrich --linkedin-fallback`
  hits a checkpoint, they stop and leave that tab open for the owner.
- **Result.** One JSON object `{"status", "url", "nav_visible", "detail"}` (the URL without query, cookies are never
  printed). Exit code 0 logged in, 2 needs the owner (screenshot `linkedin_session.png` in `--run-dir`), 1 error.
