# Stage 1 – LinkedIn login (macOS)

`uv run linkedin-session [--run-dir DIR] [--login-timeout S]` (`src/bot/browser/_linkedin_session.py`)

- **Bot Chrome.** The tools drive the installed Google Chrome over the DevTools protocol (Playwright `connect_over_cdp`)
  on `127.0.0.1:9333` (`config/settings.toml` → `[chrome] port`). The bot uses its own profile,
  `~/Library/Application Support/BewerbungenBot/ChromeProfile` (`[chrome] profile_dir`). Chrome ≥ 136 refuses
  automation of the default profile, and the owner's personal Chrome is a separate process that is never touched.
- **Start.** If nothing listens on the port, the tool starts Chrome with `--remote-debugging-port=9333`,
  `--user-data-dir=<profile_dir>` and `--no-first-run` on the LinkedIn feed.
- **Window rules.** A window whose tabs are all LinkedIn (empty new-tab pages don't count) is reused; otherwise the
  tools open a new window and leave the other windows alone. `linkedin-enrich` and `company-enrich` open each page in a
  new tab of that window and close it after reading.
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
