# Stage 1: Codex orchestrator and LinkedIn login

Status: **implemented and tested** (2026-10-12, branch `stage1-orchestrator-login`).
Stages 2–6 (scrape, ranking, letters, folders, excel) are not built yet and are reported as `skipped`.

## What it does

`scripts/orchestrate.sh` starts a **Codex agent** that acts as orchestrator and supervisor of the pipeline
described in `AGENTS.md`. For now it runs one stage:

1. Start or attach to a **dedicated bot Chrome** and open LinkedIn.
2. Make sure the owner is logged in. If not, wait for a manual login.
3. Check the result (tool JSON + screenshot) and write a run report.

## Usage

```bash
scripts/orchestrate.sh                      # full run via the Codex orchestrator
scripts/uv.sh run linkedin-session          # Stage 1 tool on its own
scripts/uv.sh run linkedin-session --run-dir logs/runs/manual --login-timeout 600
scripts/setup.sh                            # (re)create the Python environment from uv.lock
```

Output of every run: `logs/runs/<YYYY-MM-DD_HHMMSS>/`
(`report.json`, `orchestrator.log`, `linkedin_session.png`, tool output). `logs/` is git-ignored.
The screenshots show the owner's LinkedIn feed and must stay local.

## Architecture

```
WSL (bash)                                   Windows
──────────                                   ───────
scripts/orchestrate.sh
  ├─ scripts/uv.sh sync --locked  ─────────▶ uv.exe → .venv (Python 3.13 + Playwright)
  └─ codex exec (orchestrator_prompt.md)
        └─ scripts/uv.sh run linkedin-session ─▶ linkedin_session.py
                                                   ├─ starts chrome.exe (bot profile, port 9333)
                                                   └─ Playwright ⇄ CDP 127.0.0.1:9333
```

| File | Role |
|---|---|
| `scripts/orchestrate.sh` | Entry point. Creates the run directory, syncs the environment, starts `codex exec` with a JSON output schema |
| `orchestrator/orchestrator_prompt.md` | Orchestrator instructions: stage order, verification rules, retry once, never submit/apply |
| `orchestrator/run_report.schema.json` | Schema of `report.json` (`run_id`, `overall_status`, `stages[]` with checks and evidence, `summary`) |
| `scripts/uv.sh` | WSL → Windows `uv.exe` wrapper. The only way Python is run in this project |
| `scripts/setup.sh` | Idempotent setup: `uv python install 3.13`, `uv sync --locked`, check Chrome |
| `pyproject.toml`, `uv.lock`, `.python-version` | The single Python environment (Windows, managed by uv) |
| `config/settings.toml` | Chrome path, bot profile dir, DevTools port, timeouts, run directory |
| `src/bot/config.py` | Loads settings, expands `%VAR%` paths, creates run directories |
| `src/bot/browser/linkedin_session.py` | Stage 1 tool, entry point `linkedin-session` |

## Design decisions

| Decision | Reason |
|---|---|
| Dedicated bot Chrome profile at `%LOCALAPPDATA%\BewerbungenBot\ChromeProfile` | Chrome ≥ 136 refuses remote control of the default profile. The personal Chrome must never be touched, and the session cookies must stay out of the repo |
| Manual login once, then session reuse | No password stored. The bot never types into the login form and never works around 2FA/CAPTCHA |
| All Python on Windows, managed by uv | The machine runs Windows 10, so WSL `mirrored` networking isn't available. With NAT, WSL can't reach Chrome's DevTools port on Windows `127.0.0.1` |
| Python 3.13 (uv-managed), not the system 3.15 | Playwright's dependency `greenlet` may not have Windows wheels for 3.15 yet |
| No `playwright install` | The tool connects to the installed Chrome over CDP, so no Playwright browsers are downloaded |
| `link-mode = "copy"` in `pyproject.toml` | `.venv` is on drive E:, the uv cache on C:, so hardlinks are impossible |
| Codex runs with `--sandbox danger-full-access` | The Codex sandbox blocks the WSL interop socket (`UtilBindVsockAnyPort: socket failed`), so `uv.exe` and Chrome can't start from inside it. The prompt only allows writes inside the run directory |

## Stage 1 behaviour

**Window rules**
- Bot Chrome closed (port 9333 not answering) → start `chrome.exe` with the bot profile on `https://www.linkedin.com/feed/`.
- Bot Chrome open → group its tabs by window (CDP `Browser.getWindowForTarget`):
  - a window with **only LinkedIn tabs** (empty new-tab pages don't count) → reuse it and bring it to the front;
  - otherwise → open a **new window** (`Target.createTarget`, `newWindow: true`); existing windows stay unchanged.
- At the end the tool only disconnects. Chrome and its windows stay open.

**Login detection**
- Logged in = page path starts with `/feed` **and** LinkedIn's `li_at` session cookie exists.
- `nav_visible` is reported in addition (selector `#primaryNavLinksComponentRef, #global-nav, header nav`).
- Logged out = `/login`, `/uas/login`, `/authwall`, `/signup`, `/signin`. Checkpoint = `/checkpoint`.
- If the tab is already on a login or checkpoint page, the tool **never navigates away from it**, so a login that's
  in progress (e.g. waiting for an email code) is kept.
- Not logged in → wait for the owner (default 300 s, `--login-timeout` to change), polling every 3 s.

**Output** (one JSON object on stdout; progress on stderr)

```json
{"status": "logged_in", "window": "reused", "url": "https://www.linkedin.com/feed/",
 "nav_visible": true, "screenshot": "E:\\...\\linkedin_session.png",
 "checked_at": "2026-10-12T10:44:57+00:00", "run_dir": "E:\\..."}
```

| Field | Values |
|---|---|
| `status` | `logged_in` (exit 0), `needs_owner` (exit 2, plus `login_state`), `error` (exit 1, plus `error`) |
| `window` | `launched`, `reused`, `new_window` |

## Test results (2026-10-12)

| # | Scenario | Expected | Result |
|---|---|---|---|
| 0 | `uv sync --locked` and `import playwright` from WSL | Python 3.13 from `.venv` | ✅ 3.13.16 |
| 1 | Bot Chrome closed, logged out | `launched`, waits for login | ✅ Chrome started and waited. LinkedIn asked for an email code; the 300 s timeout ran out during that step → `needs_owner` (correct) |
| 2 | Bot window open, only LinkedIn | `reused` | ✅ `reused`, login finished → `logged_in` |
| 3 | Bot window also has a non-LinkedIn tab | `new_window`, old window unchanged | ✅ old window kept `linkedin.com/feed` + `example.com`, LinkedIn opened in a new window |
| 4 | Bot Chrome closed after login, then started again | logged in without 2FA | ✅ `launched`, `logged_in` (session cookie kept) |
| 5 | Full `scripts/orchestrate.sh` | report valid, Stage 1 `passed` | ✅ `overall_status: passed`. Codex opened the screenshot itself and confirmed the feed |

### Problems found and fixed during testing

| Problem | Fix |
|---|---|
| On reuse, the tool navigated the tab to `/feed` and threw away LinkedIn's verification-code page (the owner had to log in again) | Never navigate away from login/checkpoint pages |
| `nav_visible` was `false`: LinkedIn now uses obfuscated class names, so `.global-nav` no longer exists | Selector changed to `#primaryNavLinksComponentRef, #global-nav, header nav` |
| A tab closed during the window check could crash the tool (`No target with given id`) | Closed tabs are skipped |
| First orchestrator run failed: the Codex sandbox blocks WSL interop | `--sandbox danger-full-access` for the orchestrator. That first run still reported `failed` correctly after one retry, which confirms the verification logic |

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `bot Chrome did not open its DevTools port 9333` | A bot Chrome window is open but was started without the port (e.g. by hand). Close it and run again |
| `status: needs_owner` | Log in in the bot Chrome window (including 2FA), then rerun. Increase `--login-timeout` if needed |
| `UtilBindVsockAnyPort: socket failed` | A Windows program was started from inside the Codex sandbox. `orchestrate.sh` must use `danger-full-access` |
| `uv.exe not found` | Install uv on Windows (`winget install astral-sh.uv`) or set `UV_EXE` |
| `nav_visible: false` while logged in | LinkedIn changed its markup again. Update `NAV_SELECTOR` in `linkedin_session.py` (login detection itself uses the cookie and doesn't depend on it) |
| Login lost | The session expired or LinkedIn logged out the bot profile. Run once and log in by hand again |

## Limitations and risks

- Automated access breaks LinkedIn's user agreement and can get the account restricted. Stage 1 only opens the
  feed; the scraper (Stage 2) must stay low-volume and human-paced.
- `danger-full-access` means the orchestrator could technically write anywhere. Only its prompt restricts it.
- While the bot Chrome runs, any local program can control it through port 9333 (bound to `127.0.0.1` only,
  and it's the bot profile, not the personal one).
- The login check relies on LinkedIn's `li_at` cookie name and the `/feed` URL. If LinkedIn changes these, the check
  needs updating.

## Next step

Stage 2 (scrape jobs from the last 24 h). It needs the search keywords and locations for `config/search.yaml`
(open question in `AGENTS.md` §9).
