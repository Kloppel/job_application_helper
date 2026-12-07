# Stage 2: hybrid job collection

Status: **implemented and tested** (2026-10-12, branch `stage2-job-collection`).

## Why hybrid

Scraping LinkedIn search results breaks LinkedIn's User Agreement (§8.2) and risks the owner's account. Stage 2
therefore collects jobs from sources that need no automated LinkedIn browsing, and only opens a **short list** of
LinkedIn postings with the logged-in bot:

| Source | How | What it gives |
|---|---|---|
| Bundesagentur für Arbeit | public job search API | German postings (+ some AT/CH partner listings) **with full descriptions** |
| LinkedIn job alerts | daily alert emails read from Gmail (API, read-only) | LinkedIn postings for all target countries: title, company, location, link |
| LinkedIn job pages | bot Chrome opens ≤ 15 preselected postings in new tabs, 0–120 s apart (Beta, median ~16 s) | full description + Easy-Apply flag for the short list |
| Employer careers sites / ATS | Codex web search finds the posting (a job board only as last resort), `company-enrich` reads it in a new tab; LinkedIn's "Apply on company website" button as fallback | descriptions for preselected jobs that still have none |

Target region: DACH, Benelux, DK/SE/NO, UK & IE (`config/search.toml` → `[region] countries`).

## Usage

```bash
D=$(date -I)
scripts/uv.sh run collect-ba --date $D          # Arbeitsagentur → data/jobs/D/ba_jobs.json
scripts/uv.sh run collect-alerts --date $D      # Gmail alerts   → data/jobs/D/alert_jobs.json
scripts/uv.sh run merge-jobs --date $D          # merge          → data/jobs/D/raw_jobs.json
scripts/uv.sh run linkedin-enrich --date $D --ids-file ids.txt   # fill in descriptions (≤ 15 ids)
scripts/uv.sh run company-enrich --date $D --urls-file urls.txt --linkedin-fallback   # still missing → employer site
scripts/orchestrate.sh                          # all of the above incl. preselection, via Codex
scripts/uv.sh run pytest                        # offline tests
```

Options: `--days N` on every stage-2 tool (lookback of a multi-day run, e.g. `scripts/orchestrate.sh --days 7`: BA
`veroeffentlichtseit = N` with N × `max_details_per_run`, alerts 24·N h + the configured overlap, LinkedIn cap
`max_jobs_multi_day` = 30, verify-scrape allows `posted_at` up to N + 1 days old);
`collect-ba --max-details N`; `collect-alerts --lookback-hours H --save-raw FILE`;
`linkedin-enrich --delay-max S` (development only; the orchestrator never uses it).

One-time setup: `docs/setup-gmail-api.md` (Gmail API + `gmail-auth`) and `docs/setup-linkedin-alerts.md`.

## Files

| File | Role |
|---|---|
| `config/search.toml` | search terms, region, alert sender/lookback, `default_country`, enrich limits and pauses, excluded companies |
| `config/settings.toml` → `[gmail]` | paths of the OAuth client and token (`%LOCALAPPDATA%\BewerbungenBot\`) |
| `src/bot/models.py` | pydantic `Job` model, atomic JSON save/load, stop-word language detection |
| `src/bot/sources/arbeitsagentur.py` | `collect-ba` |
| `src/bot/sources/gmail_alerts.py` | `gmail-auth`, `collect-alerts` |
| `src/bot/sources/merge.py` | `merge-jobs` |
| `src/bot/browser/linkedin_enrich.py` | `linkedin-enrich`; also `apply_button()` and `beta_pause()`, shared with company-enrich |
| `src/bot/browser/company_enrich.py` | `company-enrich` |
| `src/bot/sources/posting_text.py` | reads a description from an employer page (JSON-LD `JobPosting`, else trafilatura), trims boilerplate, and checks it |
| `src/bot/browser/linkedin_session.py` | now exposes `connect_logged_in()` (Stage 1 logic, reused by enrich) |
| `scripts/bg.sh` | runs long tools detached; the orchestrator polls them |
| `orchestrator/orchestrator_prompt.md` | Stage 2 steps, preselection rules, checks |
| `tests/` | 31 offline tests; fixtures are real API responses, a redacted real alert email, and small synthetic employer pages |

## How each tool works

**`collect-ba`**: `GET /pc/v6/app/jobs` per search term (`veroeffentlichtseit=1`, 100 per page), deduplicated by
reference number, then `GET /pc/v4/jobdetails/<base64(refnr)>` per posting (0.5 s apart, max 300 per run). The API is
unofficial: if the Arbeitsagentur changes endpoint versions (`v4 /jobs` and `v6 /jobdetails` already return 403),
only the URLs at the top of the module need updating. `externeURL` is cleaned (homepage without scheme → `https://…`,
links to arbeitsagentur.de itself → none).

**`collect-alerts`**: Gmail query `from:jobalerts-noreply@linkedin.com`, filtered to the last 26 h. Only the email's
**text part** is parsed. It's far cleaner than the HTML:

```
Ihre Jobbenachrichtigung für Physiker in Berlin      ← alert name
Neue Jobs entsprechen Ihren Einstellungen.           ← intro (skipped)

<title>
<company>
<location>
9 ehemalige Kolleg:innen                             ← noise (skipped)
Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/<id>/?…otpToken=…
--------------------------------------------         ← next job
```

The email links contain **one-time login tokens** (`otpToken`); only the clean
`https://www.linkedin.com/jobs/view/<id>/` is stored. Country names are recognised in English, German (the
owner's LinkedIn UI: "Schweden", "Vereinigtes Königreich", …) and the local language. If a location has no country
("Göteborg"), the alert's own location is used ("… in Schweden"), and only then `default_country` (Germany), because
LinkedIn leaves out the owner's own country ("Berlin"). German and English email variants are handled.
Since 2026-10 the emails also list jobs of the owner's *other* alerts below "Neue Jobs aus Ihren anderen
Benachrichtigungen", grouped under HTML headings with the truncated alert name. The heading lines are skipped, and
those jobs get no fallback country (their alert is unknown); the job's own alert email, if in the lookback window,
supplies it, otherwise the country stays unknown and the ranking agent judges it from the location.

The parser was built on the old alerts' emails; the country alerts are covered by synthetic tests until their first
real emails arrive. Check the first `collect-alerts` summary after that (`unknown_country` should be ~0).

**`merge-jobs`**: combines both files, drops `exclude_companies`, removes duplicates (same `job_id`, then same
company + title after removing gender tags like `(m/w/d)` and legal forms like `GmbH`; the entry with a description wins),
marks `seen_before` for IDs from earlier days, and keeps descriptions that `linkedin-enrich` already added today.
Deterministic: rerunning gives a byte-identical file.

**`linkedin-enrich`**: reuses the Stage 1 login and window rules, opens each preselected `jobs/view/<id>/` page in its own new tab,
waits until the description box (`[id^="JobDetails_AboutTheJob_"]`) has actually loaded its text, expands it, and reads
the apply button's label (`Auf Firmenwebseite bewerben` → `easy_apply=false`, `Einfach bewerben` → `true`).
It never clicks Apply. After each posting it saves `raw_jobs.json`, closes the tab (except on a checkpoint, which stays
open for the owner), then pauses **120 s × Beta(1.2, 6)** (median ~16 s, mean ~20 s, at most 120 s). A rerun
skips jobs that already have a description. It stops on a login page or checkpoint (`needs_owner`).

**`company-enrich`** (2g): input is `company_urls.txt` from the orchestrator's web search (2f), one line per job:
`<job_id>  <url or ->  <note>`. Only jobs still without a description are processed (`--refresh`: also listed jobs
whose description was judged invalid; it is replaced, or removed and the job listed as `unresolved`). Each URL opens in a new tab;
the text comes from the schema.org `JobPosting` JSON-LD that most ATS embed (Workday, Personio, softgarden,
SmartRecruiters, Greenhouse, Lever, …), otherwise from trafilatura's main-text extraction. It is accepted if it has at
least 200 characters, isn't an expired posting or an application form (`looks_like_application_form`: form labels
such as name/upload/continue and no tasks/profile sections; `verify-scrape` runs the same check), and at least half of the job title's words appear in the page's
title/text (`[company_enrich]` in `config/search.toml`). Stored as `description_source = company_site`, or `job_board`
if the host is in `[company_enrich] job_boards` (the orchestrator uses job boards only when no official posting can be
found, e.g. the Arbeitsagentur's own partner link to yourfirm.de; the job-board link is never stored as
`external_apply_url`), with the page in
`description_url` (and `external_apply_url` if that was empty or just a homepage). With `--linkedin-fallback`, LinkedIn
jobs that are still open get one more LinkedIn page view: the "Apply on company website" button's link target is
used, or, if it has none, the button is clicked and the employer tab it opens is read and closed (`button: link | click` in
the summary). Redirect pages (e.g. Broadbean) are followed, web-component pages are read including their shadow DOM,
and tracking parameters (`utm_*`, `etd`, `clickuid`, …) are stripped from the stored URLs.
Employer-page text is trimmed by `clean_description()`: button/cookie lines and duplicate lines go, the text starts at
the job title if it appears in the first 25 %, and it ends before the first trailer heading (FAQ, Bewerbungstipps,
similar jobs, Datenschutz, Impressum, …) after the first 40 %. Contact blocks and "Über uns" are kept. If trimming
would remove more than half, the text is kept as it was. The summary shows `chars_before`/`chars_after`/`cleaned`.

**Link log** `data/jobs/<date>/links.jsonl`: `linkedin-enrich` and `company-enrich` append one JSON line per page they
open or use: `{ts, tool, job_id, kind, url, final_url, result}`, with `kind` = `linkedin_view`, `linkedin_button`
(`button: link | click`) or `employer_page` (`via: search | linkedin_button`). URLs without tracking parameters.
It accumulates over the day (reruns append), so it is the record of all LinkedIn views and employer links used. Easy-Apply-only
postings can't be solved this way (`easy_apply_only`). Everything still open is listed in `unresolved`, with the reason, and stays in
`raw_jobs.json`.

**Orchestrator**: runs 2a–2c, then **preselects ≤ 15** LinkedIn jobs itself (title/company/location vs. the profile)
into `logs/runs/<id>/enrich_ids.txt` with a reason for each, runs the enrich step, searches employer URLs for what is
still missing (`company_urls.txt`, Codex runs with `web_search="live"`), runs `company-enrich`, and checks the result
(valid JSON, no duplicates, dates ≤ 2 days old, Arbeitsagentur descriptions present, preselected jobs enriched or
`unresolved`, ≤ 15 page views + ≤ 1 fallback view per job).

## Test results (2026-10-12)

| # | Test | Result |
|---|---|---|
| 1 | `pytest` (models, Arbeitsagentur mapping, alert parser on a real redacted email + English variant, merge, id file) | ✅ 15 passed |
| 2 | `collect-ba` for today | ✅ 18 hits → 14 unique postings, 14/14 descriptions, all `de`, spot checks match arbeitsagentur.de |
| 3 | `gmail-auth`, then `collect-alerts` over 30 days | ✅ 43 emails, 117 jobs, **117/117 links parsed**, 0 unknown countries after fixes |
| 4 | `merge-jobs` twice | ✅ byte-identical output (same MD5), cross-source duplicates removed (117 → 100 on 30 days of alerts) |
| 5 | `linkedin-enrich` with 3 IDs, real pauses; interrupted after posting 1, then rerun | ✅ (after fix) 3/3 descriptions (3.7–6.0k chars, start/end complete), pauses 60/80/199/32 s, rerun skipped the finished posting |
| 6 | `scripts/orchestrate.sh` (twice) | ✅ `overall_status: passed`: login + collection verified, 15 jobs (14 BA, 1 alert); the one alert job (chemical analytics) was correctly not preselected, so 0 LinkedIn page views. The first run exposed the `bg.sh` problem below; the second run passed every stage on the first attempt |

### Problems found and fixed

| Problem | Fix |
|---|---|
| Umlauts garbled in tool output (`Universit�t`): Windows Python writes pipes in the ANSI code page | `scripts/uv.sh` sets `PYTHONUTF8=1` and passes it to Windows via `WSLENV` |
| HTML parsing of alert emails produced garbage (invisible padding characters, salary teasers as titles) | parse the text part instead; dropped `beautifulsoup4` |
| First job of each email shifted by one line (intro sentence read as title) | skip the intro line (DE/EN) |
| 101 of 117 alert jobs had no country ("Berlin") | `default_country` for locations without a country |
| Run 2026-10-14 stopped at the scrape check: HTML headings of the "other alerts" section as titles, title/company/location shifted, and those jobs got the email's alert country (Rotterdam → Denmark) | skip markup lines, flag the other-alerts section, no fallback country there; prefer the version with a known country |
| All 3 enrichments failed the first time: the description box is rendered empty and filled ~1–2 s later | wait until the box text is ≥ 200 characters (max 20 s); log short descriptions |
| Codex killed tools started with `bg.sh start` as soon as that command returned (it cleans up the command's process group); the login only worked on the retry | `bg.sh` starts tools with `setsid` (own session); verified by killing the caller's process group and by a second orchestrator run |
| Interrupting a run from WSL (`kill`) does **not** stop the Windows `python.exe`. It kept running and would have continued after its pause | orchestrator rule: never kill tools; to stop one manually, see Troubleshooting |

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `collect-alerts` → `needs_owner` | Gmail token missing/revoked. Run `scripts/uv.sh run gmail-auth`. If the app was left in *Testing* mode, this happens every 7 days |
| `collect-alerts` finds 0 emails | No alerts in the last 26 h (normal on some days), or alerts were switched off / sent to another address |
| `collect-ba` → HTTP 403 | The Arbeitsagentur changed an endpoint version. Update `SEARCH_URL` / `DETAILS_URL` |
| `linkedin-enrich` → all `failed`, status `error` | LinkedIn changed the job page. Update `ABOUT_SELECTOR` / `ABOUT_XPATH` (2026-11-03: the id `JobDetails_AboutTheJob_*` was dropped; the card is now found as the nearest `componentkey` ancestor of the "About the job" / "Details zum Jobangebot" `<h2>`). Probe one posting's DOM around that heading |
| `company-enrich` → `application_form` | The URL (often LinkedIn's apply link) leads to the ATS form, not the posting. Give the posting's description page in `company_urls.txt`; a stored bad description is replaced with `--refresh` |
| `company-enrich` → `title_mismatch` | The URL was a careers overview or another job. Check `company_urls.txt`; lower `title_match` only if the titles really differ in wording |
| `company-enrich` → `too_short` / `no_text` | The page loads its text in an iframe or needs a cookie click. The LinkedIn fallback or a manual URL usually helps |
| Stopping a running tool | `kill` in WSL is not enough. In PowerShell: `Get-CimInstance Win32_Process -Filter "Name='python.exe'" \| select ProcessId,CommandLine`, then `taskkill /T /F /PID <pid>` |
| Raw alert emails needed for debugging | `collect-alerts --save-raw logs/x.json`. The file contains login tokens: delete it afterwards |

## Limitations

- Jobs that weren't preselected have no description; Stage 3 must rank them on title/company/location only.
- Preselected Easy-Apply-only LinkedIn jobs whose page couldn't be read and that web search can't find stay `unresolved`.
- Alert emails only contain what LinkedIn decides to send (typically 1–6 jobs per email); jobs posted and filled within a
  day may be missed.
- The Arbeitsagentur API and LinkedIn's page structure are unofficial interfaces and can change without notice.
- The language heuristic is a stop-word count. It's reliable for long descriptions, not for titles alone.
- Easy-Apply detection relies on the button label text (German/English UI).

## Next step

Stage 3 (ranking). It needs `data/profile.md` and `data/applied.json` (seeding the application history from
`Motivation_Letters/` and `Screenshots/`, AGENTS.md §8).
