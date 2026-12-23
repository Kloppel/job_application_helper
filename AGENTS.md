# Bewerbungen – Automated Job Search & Application Pipeline

This file is the project brief for every agent (Claude Code, the pipeline's Claude agents, sub-agents) working in this folder.
Read it fully before doing anything. It describes the goal, the existing resources, the pipeline,
the folder/data conventions, and the verification rules that every stage must pass.

## 1. Goal

Each day, automatically:

1. Log in to the owner's personal LinkedIn account.
2. Collect **all job postings published in the last 24 h** (or the last N days with `orchestrate.sh --days N`) that match the owner's search profile, and store them as JSON.
   Only jobs in Berlin or at most 50 km from it, or fully remote from Germany, can be suggested; no job abroad
   (`[location]` in `config/search.toml`, location rule of Stage 3).
3. Start a **ranking agent** (Claude) that compares the postings with the owner's professional profile and
   application history, and selects the **top 10** jobs to apply to, plus R&D roles (until there are 2) and one job per
   region group that would otherwise be missing (10–13 in total).
4. For each of the 10 jobs, start a **writer agent** that prepares a tailored motivation letter from the LaTeX
   template, plus all other documents needed for that application.
5. Store each application in `applications/<YYYY-MM-DD>/<Company>_<Position>/`.
6. Update a continuously maintained and archived **Excel list** of job suggestions.
7. Have a **supervisor/verification agent** check the output of every stage for correctness before moving on.

**Out of scope:** submitting applications. The pipeline only *prepares* documents and suggestions.
The owner reviews and submits each application. Never click "Apply", "Easy Apply" or "Submit" anywhere.

## 2. Owner profile

The owner is the person this copy of the pipeline runs for. Their profile lives in `data/profile.md`
(template: `data/profile.example.md`; see `SETUP.md`). It is **the only source of facts about the owner** for every
agent: degrees, research and work experience, projects, skills, languages, preferred location, target roles,
domains the owner is not interested in, and which documents to attach for which kind of role. Never invent facts.

## 3. Existing resources (read-only, never modify or delete)

| Path | Content |
|---|---|
| `resources/` | The owner's documents as PDF: CV, degree certificates, reference letters, publication list, … The ones named in `[application] default_documents` (`config/settings.toml`) go into every application; others are added per role as `data/profile.md` ("Documents") says |
| `LaTeX_sample/main.tex`, `LaTeX_sample/brownletter.cls` | **Template for every motivation letter.** `main.tex` is a finished example letter that shows the expected tone and structure; a letter is shorter (5–6 paragraphs, 300–340 words of body text, exactly 1 page) |
| `Motivation_Letters/` (optional) | Previously sent letters (PDF). Style references and **application history** |
| `Screenshots/` (optional) | Application confirmations (PNG/PDF) of past submissions. Also **application history** |

The sender block (name, address, email, phone) is hard-coded in `brownletter.cls`. Copy the class file
unchanged into each application folder.

## 4. Target folder layout

```
Bewerbungen/
├── AGENTS.md / CLAUDE.md          # this brief
├── pyproject.toml, uv.lock       # the single Python environment (macOS, managed by uv)
├── config/
│   ├── settings.toml              # Chrome path, bot profile dir, DevTools port, timeouts
│   └── search.toml                # search terms, target countries, alert/enrich settings, excluded companies
├── orchestrator/
│   ├── orchestrator_prompt.md     # instructions for the Claude orchestrator/supervisor
│   ├── humanizer_prompt.md        # humanizer pass over each letter + Recruiter Message (Stage 4)
│   ├── ranking_prompt.md          # ranking agent (Stage 3)
│   ├── status_mails_prompt.md     # mail agent (Stage 5 status mails)
│   └── writer_prompt.md           # writer agents (Stage 4)
│                                  # JSON schemas are derived from the pydantic models at runtime (no schema files)
├── scripts/
│   ├── setup.sh                   # idempotent environment setup
│   ├── orchestrate.sh             # pipeline entry point (starts the Claude orchestrator)
│   ├── claude.sh                  # shared Claude CLI model settings + overload fallback (sourced)
│   ├── bg.sh                      # start/poll long-running tools outside the agent's command time limit
│   ├── rank.sh                    # Stage 3: ranking agent + select-ranking (selection rule) + verify-ranking
│   ├── match_mails.sh             # stage status_mails: mail agent + read-mail-agent + apply-status-mails
│   ├── write_application.sh       # Stage 4: one application (prepare, writer agent, build + check, merge)
│   ├── build_letter.sh            # latexmk (MacTeX) + check-letter
│   ├── master_cv.sh               # Master CV review: agent proposes CV Changes, master-cv-review writes the Review File
│   └── merge_pdfs.sh              # merge PDFs in the given order, by hand from any folder
├── data/
│   ├── profile.md                 # structured owner profile (source of truth for the agents)
│   ├── applied.json               # application history (seeded from Motivation_Letters/ + Screenshots/)
│   ├── status_mails_state.json    # end of the last applied mail window (apply-status-mails)
│   └── jobs/<YYYY-MM-DD>/
│       ├── ba_jobs.json           # Arbeitsagentur postings (collect-ba)
│       ├── alert_jobs.json        # LinkedIn alert-email postings (collect-alerts)
│       ├── raw_jobs.json          # merged + deduplicated postings of the day (merge-jobs, linkedin-enrich)
│       ├── links.jsonl            # link log: every LinkedIn view and employer page a tool opened (append-only)
│       ├── ranking.json           # final selection (10–13) + reserve + scores + reasoning (ranking.agent.json: the agent's raw answer)
│       ├── status_mails.json      # candidate mails + open suggestions (collect-status-mails; status_mails.agent.json: the mail agent's answer)
│       └── verification.log       # supervisor report for that run
├── applications/<YYYY-MM-DD>/review.md   # Review File of the day (update-excel)
├── applications/<YYYY-MM-DD>/<Company>_<Position>/
│   ├── job_posting.json           # the full posting this application is for
│   ├── requirements.md            # submission requirements: portal/email, separate vs merged PDFs, size limits, language, deadline
│   ├── MotLet_<Company>_<Position>.tex, brownletter.cls  # letter source (copy of LaTeX_sample/main.tex)
│   ├── MotLet_<Company>_<Position>.pdf
│   ├── build.log                  # LaTeX log of the last compile (read by check-letter)
│   ├── recruiter_message.txt      # note for a recruiter after applying (≤ 300 characters, NAME left for the owner)
│   ├── cv_changes.json            # CV Changes for the Job CV (skills section only) + the posting's keywords
│   ├── CV_diff.pdf                # Master CV with the CV Changes marked: removed red, added green
│   ├── keyword_score.json         # Keyword Score before/after the CV Changes (computed locally)
│   ├── Job_CV.tex, Job_CV.pdf     # Job CV: Master CV + the CV Changes ticked in the Review File (built on "ready to apply")
│   ├── Master_CV.tex              # copy of resources/cv/CV.tex at prepare-application (Job CV base)
│   ├── <default documents>.pdf    # CV + certificates from [application] default_documents
│   ├── <further documents>.pdf    # only the ones that make sense for this job (profile.md "Documents")
│   └── Application_<Company>_<Position>_merged.pdf   # letter + CV + certificates in one file (+ compressed version if > 5 MB; Job CV instead of CV.pdf after "ready to apply")
├── job_suggestions.xlsx           # always-current + archived list of suggestions
├── pipeline_<run id>.log          # readable log of the latest/running run (orchestrate.sh; copy in logs/runs/<run id>/pipeline.log)
├── src/bot/                       # pipeline code (Python package, one entry point per stage)
│   ├── common/                    # _vocabulary (shared types/enums), _config, _paths, _io, _naming
│   ├── model/                     # _job, _ranking, _applied, _report, _writer, _run_report, _link_log, _enrich, _cv, _status_mail
│   ├── sources/                   # _arbeitsagentur, _gmail_alerts, _merge (Stage 2a–2c), _status_mails (Stage 5)
│   ├── browser/                   # _chrome, _linkedin_session, _linkedin_enrich, _company_enrich (Stages 1, 2e, 2g)
│   └── core/                      # _verify_jobs, _ranking, _applications, _pdf_merge, _excel, _verification_log, _daily_run, _review, _review_actions, _cv, _master_cv, _status_mail_apply
└── logs/
    ├── runs/<run id>/             # report.json, orchestrator.log, pipeline.log, enrich_ids.txt, company_urls.txt, screenshots (git-ignored)
    ├── xlsx_backups/              # copy of job_suggestions.xlsx before every rewrite (git-ignored)
    ├── review_done/<date>.json    # Review File ticks already acted on (review-actions)
    ├── master_cv/                 # Master CV review: review.md, proposal.json, cv_changes.json, CV_diff.pdf, keyword_score.json, outcome.txt
    └── cv_backups/<timestamp>/    # CV.tex + CV.pdf before every Master CV update
```

Naming: `<Company>_<Position>` is ASCII-only with `_` instead of spaces and umlauts transliterated
(ä→ae, ö→oe, ü→ue, ß→ss), max ~80 characters, e.g. `Acme-Tech_Consultant_Data_Science`.
Dates are always ISO `YYYY-MM-DD`.

## 5. Pipeline stages

The whole pipeline is started by one entry point, `scripts/orchestrate.sh [--days N]` (N = lookback in days, default 1;
e.g. `--days 7` to catch up on a week; every stage-2 tool takes the same `--days N`). It runs `uv sync --locked`, then starts the **Claude orchestrator**
(`claude -p` with `orchestrator/orchestrator_prompt.md`). The orchestrator calls one deterministic tool per stage
(`uv run <entry-point>`, contract in `docs/tools.md`), checks the result (section 6), and writes
`logs/runs/<run id>/report.json` (schema derived from `bot.model._run_report.RunReport`). **The next stage starts only
if the check passes.** The orchestrator gets exactly the tools Bash, Read, Write, Edit, Grep, Glob, WebSearch and
WebFetch, pre-approved (`--tools` + `--allowedTools`, no permission bypass); its prompt only allows writes inside its
run directory. Status: all stages (1–5 and the supervisor checks of section 6) are implemented.
**Model:** every agent runs on `CLAUDE_MODEL` (default `opus`, set in `scripts/claude.sh`); when it is overloaded the
Claude CLI falls back to `CLAUDE_FALLBACK_MODEL` (default `sonnet`, `--fallback-model`). A run that crashed or was
stopped is continued with `scripts/orchestrate.sh --resume <run id>` (same Claude session, same date; refused once the
run has finished). At the account's usage limit `orchestrate.sh` waits for the reset time the CLI reports (at most
`CLAUDE_USAGE_MAX_WAIT`, 12 h) and resumes the session by itself (up to `CLAUDE_RESUMES` = 3 times; settings in
`scripts/claude.sh`). Exit code: the orchestrator's if it is not 0; otherwise the one of `write-verification-log`
(1 if `report.json` is missing or invalid, or its `overall_status` is not `passed`; else 0). Keep the Mac awake while a
run is going.
**Root log:** the repository root holds exactly one `pipeline_<run id>.log`, the readable log of the latest or running
run: a start line (run id, date, `--days`, new or resume) written before the orchestrator starts, then the
`write-verification-log` block (stages, checks, warnings, summary) and an end line with the exit code (also after a
crash). A new run deletes the previous root log; the same file stays as `logs/runs/<run id>/pipeline.log` (hard link).
`--resume` appends to the log of that run; a start refused by the lock (exit 75) leaves the root log alone.
Long-running tools are started with `scripts/bg.sh start …` and polled with `scripts/bg.sh wait …`, so the
orchestrator's command time limits can't kill them.
Only one run at a time: `orchestrate.sh` holds `logs/run.lock` (its PID; a lock of a dead process is taken over) and
exits with 75 and a log line if another run holds it.

**Daily schedule:** a launchd agent (`local.pipeline.daily`, installed/removed with
`scripts/setup.sh --install-schedule` / `--uninstall-schedule`; the install also sets `pmset repeat wakeorpoweron`
05:55 and installs `terminal-notifier` with Homebrew) runs `uv run daily-run --not-before 06:00`
(`src/bot/core/_daily_run.py`) every day at 06:00, log `logs/daily.log`.
launchd runs a time missed during sleep once on wake, and the agent also starts at login (catch-up after power-off);
`daily-run` starts `orchestrate.sh` only from 06:00 on and only if `logs/last_daily_run` is not today (written before
the run, so a crashed run is resumed by hand, not restarted). If a manual run holds the lock (exit 75), that manual run
counts as the day's run: no second run that day, no notification. `daily-run` starts `orchestrate.sh --run-id <id>`
and reads only that run's `report.json`; none → "Fehler". At the end it shows a silent macOS notification, title
"Pipeline", text only start time and result ("Lauf 06:00 fertig: 12 neu" = selected jobs, else "Lauf 06:00: Fehler"),
plus the Gmail state of stage `gmail` when it is not fine (", Gmail-Login nötig" = needs_owner, ", Gmail-Login läuft
bald ab" = passed with the check `gmail_token_fresh` failed, ", Gmail-Fehler" = failed; e.g. "Lauf 06:00 fertig: 6 neu, Gmail-Login nötig");
no company names, never the word "Bewerbung". With `terminal-notifier` a click opens the day's Review File
(`applications/D/review.md`, `Paths.review_file()`), else the day's applications folder; without it (osascript
fallback) a click opens nothing. A failing notifier only logs a warning.

### Stage 1 – LinkedIn login
Tool: `uv run linkedin-session [--run-dir DIR] [--login-timeout S]`
(`src/bot/browser/_linkedin_session.py`). Prints one JSON object; exit code 0 logged in, 2 needs owner, 1 error.
- LinkedIn has **no public API for searching jobs on a personal account** (the official APIs are partner-only),
  so Playwright drives the installed **Google Chrome** over the DevTools protocol (CDP).
- **Dedicated bot profile** at `~/Library/Application Support/BewerbungenBot/ChromeProfile` (outside the repo), DevTools port
  **9333** on `127.0.0.1` (see `config/settings.toml`). Chrome ≥ 136 refuses automation of the default profile,
  and the owner's personal Chrome must never be touched; it runs as a separate process.
- Window rules: bot Chrome closed → start it on LinkedIn. Bot Chrome open without a window → open a background
  `about:blank` window first. Bot Chrome open → reuse a window whose tabs are all LinkedIn (empty new-tab pages don't
  count); otherwise open a **new window** and leave the existing ones alone. A background tab lands in Chrome's last
  active window; when that is not the LinkedIn window, the tab opens in a new background window instead (no CDP call
  moves it there without raising Chrome; details in `docs/stage1-login.md`).
- **Background:** the bot Chrome never takes the focus. It starts hidden with `open -g -j` (macOS), and the login check,
  `linkedin-enrich` and `company-enrich` open their tabs and windows in the background. Only when Stage 1 waits for
  the owner (manual login, CAPTCHA, checkpoint) does it bring the LinkedIn tab and the bot Chrome (the process on the
DevTools port, via System Events) to the front.
- Login is manual, once: the tool opens the login page and waits (default 300 s) for the owner. The session
  cookie stays in the bot profile, so later runs are logged in automatically. No password is stored.
- Logged in = on `/feed` **and** LinkedIn's `li_at` session cookie exists; the global nav is reported as
  `nav_visible`. On CAPTCHA, 2FA or `/checkpoint`: wait for / hand over to the owner, never work around it.

### Stage 2 – Collect jobs from the last 24 h (hybrid)
LinkedIn search is **not** scraped (User Agreement §8.2, account risk). Instead (details: `docs/stage2-job-collection.md`):

| Step | Tool | Source |
|---|---|---|
| 2a | `uv run collect-ba --date D` | Bundesagentur für Arbeit job search API (unofficial public key; search `pc/v6/jobs`, descriptions `pc/v4/jobdetails`), per `[arbeitsagentur] queries` term one search around `[location]` (`wo`/`umkreis`), one nationwide of which only postings with home office (`homeofficemoeglich`) are kept, and one nationwide for `<term> remote` (all kept); full descriptions → `ba_jobs.json` |
| 2b | `uv run collect-alerts --date D` | LinkedIn **job-alert emails** read from Gmail (API, read-only; `gmail-auth`, again every 7 days: the OAuth app stays in "Testing"; skipped when stage `gmail` needs the owner) → `alert_jobs.json`. Parses the email's text part; stores clean `linkedin.com/jobs/view/<id>/` URLs (the email links carry one-time login tokens) |
| 2c | `uv run merge-jobs --date D` | merges, applies `exclude_companies`, drops jobs with a known country outside `[region] countries`, deduplicates (job_id, then normalised company + title; the entry with a description wins, then the one with a country), sets `seen_before` → `raw_jobs.json` |
| 2d | orchestrator | preselects ≤ 15 (≤ 30 if `--days` > 1, `max_jobs_multi_day`, ) LinkedIn alert jobs that fit the profile (title/company/location only) → `enrich_ids.txt` |
| 2e | `uv run linkedin-enrich --date D --ids-file F` | the logged-in bot opens only those postings, each in a new tab, **random pause of 120 s × Beta(1.2, 6)** (median ~16 s) between them, reads description + Easy-Apply flag, the posting date LinkedIn shows (`listed_at`), whether it is closed ("no longer accepting applications" → `closed`) and the employer link behind "Apply on company website" (`external_apply_url`), saves after every posting. `--check`: post-ranking check of ranked jobs not opened yet |
| 2f | orchestrator (Claude web search) | for preselected (and BA) jobs still without a description: finds the posting on the employer's careers site / ATS; only if no official posting exists, the same posting on a job board → `company_urls.txt` |
| 2g | `uv run company-enrich --date D --urls-file F --linkedin-fallback` | reads those employer pages in new tabs (JSON-LD `JobPosting`, else main text; title must match). Fallback for LinkedIn jobs: the "Apply on company website" button's target, clicked only if needed. Application forms are rejected; `--refresh` replaces a description judged invalid (or removes it). Unsolved jobs stay as `unresolved`, never dropped |

- Region: Germany only (`[region] countries = ["DE"]`, one region group `DE`); owner decision 2026-12-23, no job
  abroad. LinkedIn contributes two alerts, "Berlin, 50 km" and "Germany, Remote" (`docs/setup-linkedin-alerts.md`).
- Job fields (`src/bot/model/_job.py`, pydantic): `job_id` (`ba:`/`li:`), `source`, `url`, `title`, `company`, `location`,
  `country`, `workplace_type`, `posted_at`, `scraped_at`, `external_apply_url`, `easy_apply`,
  `description`, `description_source` (`arbeitsagentur`/`linkedin_page`/`company_site`/`job_board`), `description_url`, `alert_name`, `language` (derived: `de` for Arbeitsagentur jobs, else a stopword count over the description, `null` if unclear), `seen_before`. Files are UTF-8, written atomically.
- Never open more LinkedIn pages than the preselection (plus one fallback view per preselected job that is still
  without a description); never shorten the pauses in a real run.
- Every preselected job should end up with a description. Jobs without one are kept and flagged, never dropped.

### Stage 3 – Ranking agent (Claude)
- Started automatically after Stage 2, non-interactively (`claude -p` with this folder as working
  directory, read-only tools, and a JSON output schema).
- Inputs: `raw_jobs.json`, `data/profile.md`, `data/applied.json`, `config/search.toml`.
- **Selection rule:** (1) the best `top_n` (10) by score; (2) if fewer than `min_rnd` (2) of
  them are R&D roles (research/development or scientist roles, e.g. pharma/biotech, chemistry, materials, research
  institutes), add the best remaining R&D roles until there are 2; (3) for every region group of `[region.groups]`
  (only `DE` now) without an entry, add that group's best valid posting. Fit wins over headcount: a
  job below `min_score` (60) fills no slot and stays out of the reserve; shortfalls are warnings. The agent scores,
  tags (`is_rnd`) and proposes `top` + `reserve` (next-best valid jobs); `select-ranking` applies the rule
  deterministically, sets `region_group` from the job's country and `slot` (`top`/`rnd`/`region`), and keeps
  `reserve_n` (6) reserve jobs plus the next R&D roles and the next job per region group.
- **Closed and stale postings are excluded** (`closed`, or `listed_at` more than `max_posting_age_days` = 14 days old;
  `posted_at` is only the collection date). After the ranking, ranked LinkedIn jobs not opened yet are checked with
  `linkedin-enrich --check`; closed/stale ones are replaced from the reserve (`select-ranking --drop-unavailable`). A
  writer agent that finds the posting closed reports `posting_status = closed`; the orchestrator then runs
  `select-ranking --drop <job_id>` (keeps the other ranks, the promoted job takes the freed rank; moves the folder to
  `applications/D/_withdrawn/`) and writes the promoted job. `select-ranking` backs up the previous `ranking.json`
  as `ranking.prev.json`.
- Jobs without a description (LinkedIn jobs that weren't preselected) can only be ranked on title/company/location;
  say so in the reasoning.
- Tool: `scripts/rank.sh D` (prompt `orchestrator/ranking_prompt.md`, read-only `claude -p`, schema derived
  from `bot.model._ranking.AgentRanking`), then `uv run select-ranking --date D --drop-unavailable`, which also
  prints the `verify-ranking` result (`src/bot/core/_ranking.py`).
- **Language rule (hard exclusion):** the owner speaks German and English (native) and Swedish (A2), see
  `[languages]` in `config/search.toml`. A posting is **excluded** if it *requires* a language at a level above
  max(owner level, B1); requirements up to B1 ("basic", "conversational") are accepted, because the owner can learn
  them. Nice-to-have languages never exclude. A must-have language without a level counts as C1, and a posting written
  only in another language (without English as working language) counts as requiring it. The agent lists each
  posting's `language_requirements`, and `verify-ranking` enforces the rule. Letters are only German or English
  (`letter_language`: `de` for German postings, otherwise `en`).
- **Location rule (hard exclusion):** a job is allowed only if its `country` is in `[region] countries` and its place
  of work is `[location] place` (Berlin) or at most `radius_km` (50) km from it, or the posting clearly allows full
  remote from Germany. Hybrid with office days outside the area is not remote. Otherwise `reason = "location"` with a
  quote. Every top and reserve job carries `location_fit` (`in_area` / `full_remote`) with a verbatim quote from the
  job's `location` or `description`; `select-ranking` excludes a job whose `location_fit` is missing, whose quote is
  not in its location or description, or whose country is outside `[region] countries`, and `verify-ranking`
  checks the same (rankings of earlier days without `location_fit` still load).
- Exclude postings the owner has already applied to (same company + similar role), and anything
  excluded in the config.
- **Exclude postings already suggested on an earlier day**: a job in `top` of an earlier
  `data/jobs/<date>/ranking.json` (same `job_id`, or same company + similar role) counts as applied or not wanted →
  `reason = "already_suggested"`; `select-ranking --drop-unavailable` drops it and promotes the reserve.
- Score every remaining posting (0–100) on: skill and experience fit, seniority fit,
  how similar it is to roles the owner has applied to before, and realistic chances of success. Location gives no
  points: the location rule admits only allowed jobs.
  Give a 2–3 sentence explanation for each ranked job, plus the matching profile points and any gaps.
- **Degree rule:** exclude PhD positions (roles offered to obtain a
  doctorate, including doctoral studentships and Doktorand positions). Also exclude **any role** requiring a
  mathematics (including applied mathematics/statistics) or computer science PhD without accepting physics,
  a broad field including physics, or related/similar fields ("or equivalent" also counts). Use `reason = "degree"`
  with quoted evidence. Optional/preferred PhDs do not exclude. A role requiring an existing PhD is not itself
  a PhD position. Other degree mismatches are only named in `gaps` (not penalised); the owner decides case by case.
- Output `data/jobs/<date>/ranking.json` with 10–13 entries (fewer than 10 only if fewer valid postings exist; log why).

### Stage 4 – Writer agents (one fresh agent per job)
- Each job gets its own new agent instance (separate context), so details of one company never end up in another letter.
- Tools: `scripts/write_application.sh D <rank> [run dir]` runs `prepare-application` (folder, `job_posting.json`, letter
  template, default documents), a fresh writer agent (`claude -p` in the folder, read access to `data/`, `resources/`, `LaTeX_sample/`, prompt
  `orchestrator/writer_prompt.md`), a **humanizer pass**, `scripts/build_letter.sh` (compile + `check-letter`; failed
  checks go back to the writer, at most 2 fix rounds, each followed by a new humanizer pass and check), `cv-diff` (CV diff PDF + Keyword Score, `src/bot/core/_cv.py`) and
  `finish-application --writer-json` (merged PDF in the writer's `documents` order +
  folder checks; the writer result and every check land in `<run dir>/writer_<rank>.*`). Code: `src/bot/core/_applications.py`.
  Deliberately unlike the old Codex pipeline, a fix round resumes the writer's own session instead of starting a new
  agent: it keeps the posting and profile facts it already read and changes only what the check names.
- **Humanizer pass:** after the writer (and after every fix round) a separate `claude -p` session in the folder, with
  only the tools `Skill` (`humanizer:humanizer`), `Read` and `Edit` (`--tools` + `--allowedTools`; prompt
  `orchestrator/humanizer_prompt.md`), rewrites
  typical AI phrasing ("not X but Y" contrasts, triads, stock phrases, inflated claims) in the letter body (between
  `\opening` and `\closing`) and in `recruiter_message.txt`. It changes no facts and nothing outside the body, and it
  keeps the letter at 1 page. It is a fixed step of the script, not a hint in the writer prompt: its log
  (`<run dir>/writer_<rank>.humanizer_<round>.log`, stream-json) must show the call of the skill with a result that
  is no error, and the session must exit 0; otherwise the application fails as an agent failure (exit 3). Everything
  outside the body (start of the `.tex` through the `\opening` line, from `\closing` on) must stay byte-identical,
  else it fails like a `check-letter` error (back to the writer). `check-letter` always runs after it; no letter is done without a
  passed check after the humanizer. Requires the Claude Code plugin `humanizer` (`SETUP.md`; `setup.sh` checks it).
- A job whose letter/folder check still fails after one retry is replaced:
  `select-ranking --drop <job_id> --reason letter_failed` moves its folder to `applications/D/_withdrawn/`, promotes
  the next reserve job, and the orchestrator writes that one (at most 3 replacements per run; logged as a warning).
- `prepare-application` copies `LaTeX_sample/main.tex` to `MotLet_<Company>_<Position>.tex` and adds a preamble:
  UTF-8 input, T1 fonts + Latin Modern (real umlaut glyphs; the OT1 default puts them together from accent + letter,
  which shows up as "a¨" in the PDF text), babel (`ngerman`/`english`), **A4 paper** (set in the letter, since
  `brownletter.cls` stays unchanged) and `\subjectname` = "Betreff" for German letters. It also copies
  `resources/cv/CV.tex` to `Master_CV.tex`, the base of the Job CV. The writer then replaces:
  `\subject` (exact job title from the posting), the recipient address block (company name and address from the
  posting or company website, or the company name alone if unknown), `\opening` (named contact if given, otherwise
  "Dear Hiring Team,"), and the body.
- Body: keep the structure of the sample, e.g. motivation for this specific role → main research/work experience →
  key methods → further experience → tools → why this company/role (address gaps honestly) →
  communication/collaboration → closing. Pick the profile points that match the **requirements in the posting**,
  and name the connections explicitly.
- Language: write the letter in the language of the posting (German posting → German letter, with
  "Sehr geehrte Damen und Herren," / "Mit freundlichen Grüßen" and `\subjectname` changed to "Betreff").
- **Only use facts from `data/profile.md` / `resources/`.** No invented projects, tools, grades or dates.
- Compile with `latexmk -pdf` (MacTeX). Remove aux files afterwards. Length: exactly 1 page (`[application] max_pages`),
  5–6 paragraphs, 300–340 words of body text; a full page holds about 430 words as `check-letter` counts them
  (about 390 of body text plus about 40 of header and footer), and `check-letter` requires at least 280 (`min_words`).
- `check-letter` checks: LaTeX errors/missing glyphs, A4, exactly 1 page (a second page is an error that asks to shorten), ≥ 280 words, umlauts (no accent artefacts, every umlaut word
  of the source in the PDF text, no ae/oe/ue spellings in German letters), language (de/en only, as ranked),
  German "Betreff"/"Sehr geehrte"/"Mit freundlichen Grüßen", template leftovers (`[application] template_leftovers`), placeholders,
  other companies from `applied.json`, company name and exact job title. It also checks the Recruiter Message.
- **Recruiter Message:** the writer also writes `recruiter_message.txt`, the note the owner sends a recruiter after
  applying, in the letter language, after the template "Hi NAME, I am inspired by the COMPANY's impact in/mission to X!
  I applied for the ROLE position and would love to chat about what the team is looking for and how I could contribute
  to your growth." COMPANY and ROLE are the company and exact job title of the posting, X a concrete mission or impact
  from the posting or the company website; `NAME` stays for the owner. `check-letter` rejects it (back to the writer
  like a letter error) if it is longer than 300 characters (LinkedIn connection note), lacks company, job title or
  `NAME`, has another placeholder left, or is not in the letter language (same stopword count as a posting's
  `language`; unclear counts as wrong); `finish-application` checks that it exists.
- **CV Changes:** the writer writes `cv_changes.json`: the posting's `keywords` and a list of CV Changes (`action`
  `add`/`remove`, plain-text `term`, `group` = the `\cvlead` group, `evidence`) for the skills section of the Master CV
  `resources/cv/CV.tex` (the `\cvsection` named in `[application] cv_skills_section`); job and project bullet points
  stay unchanged. Every added term quotes the `data/profile.md` fact it rests on as `evidence`; the evidence must be a
  verbatim quote from `data/profile.md` (not from `resources/` or the posting); a removed term has `evidence: null`.
  A keyword without such a fact goes into `gaps`, not into the CV. Terms are plain text (no LaTeX, braces, `|`, `~`,
  `^`). `check-letter` rejects changes without evidence (not a verbatim quote of `data/profile.md`), a missing Master
  CV or profile, or changes outside the skills section (unknown group, removed term not in that group, added term already
  there), like a letter error. `cv-diff` then compiles the diff (latexmk in a temporary copy of `resources/cv/`, which
  stays unchanged) to `CV_diff.pdf` and writes `keyword_score.json` (share of the keywords in the CV text before and
  after the changes). Both are computed locally; the CV goes to no external service. `finish-application` merges
  `CV.pdf`; the Job CV replaces it when the owner ticks "ready to apply" in the Review File (Stage 5).
- Read the posting/portal to fill in `requirements.md`: how to apply, separate or single PDF, size limits, required
  documents (certificates, references, salary expectation, start date), deadline.
- Documents: always `[application] default_documents` (CV first); further documents from `resources/` as
  `data/profile.md` ("Documents") says, e.g. a publication list for research roles; never a file matching
  `[application] never_attach` without the owner's approval.
- Build both variants: individual PDFs **and** a merged PDF (letter → CV → certificates/references), plus a
  compressed version if the merged file is larger than 5 MB (pypdf + Pillow: images downscaled/re-encoded as JPEG).
- Merge tool for manual use: `scripts/merge_pdfs.sh [--compress] -o out.pdf a.pdf b.pdf …` (any folder; one bookmark per input; `--compress` also writes `out_compressed.pdf`).

### Stage 5 – Excel suggestion list (`job_suggestions.xlsx`)
Tool: `uv run update-excel --date D` (`src/bot/core/_excel.py`; re-check with `verify-excel --date D`). Details: `docs/stage5-excel.md`.
- Sheet **`Current`**: today's ranked jobs (10–13), overwritten on every run.
- Sheet **`Archive`**: append-only history of all suggestions from all runs. Never delete or reorder rows there.
- Columns: `date, rank, score, company, position, location, workplace_type, posted_at, linkedin_url,
  apply_url, deadline, submission_format, application_folder (hyperlink), reasoning, status, notes, mail_hint, job_id, slot` (`slot` = `top`/`rnd`/`region`: why the job is listed).
  `job_id` is the row key together with `date` (Arbeitsagentur jobs have no LinkedIn URL). `deadline`,
  `submission_format` and `apply_url` come from the bullet lines of the folder's `requirements.md`; `apply_url` is the
  first specific employer link (not linkedin.com, not a bare homepage) of: `requirements.md`, the `company_site`
  `description_url`, `external_apply_url`; the LinkedIn URL only if none exists (e.g. Easy Apply).
- `status` (`suggested / applied / rejected / interview / offer / skipped`) and `notes` are maintained **by the owner**.
  The pipeline must keep existing values when it rewrites the file, and must feed `status = applied` back into `data/applied.json`
  (also `interview`/`offer`/`rejected`, which imply a sent application). The owner may edit either sheet; a value set in
  `Current` wins over the default in `Archive`.
- **Status from mails** (details: `docs/stage5-excel.md`): `collect-status-mails --date D` reads new mails since the
  last applied run (`data/status_mails_state.json`) from the Stage 2b Gmail account (read-only, no new scope) that
  name a company of the Suggestion List → `data/jobs/D/status_mails.json`; `scripts/match_mails.sh D` lets a
  read-only Claude agent assign each mail to at most one suggestion with a verbatim quote, a kind
  (confirmation/rejection/invitation) and certain/uncertain (`read-mail-agent` checks the answer), then
  `apply-status-mails --date D` (`src/bot/core/_status_mail_apply.py`) checks the quotes and sets `status`
  (`applied`/`rejected`/`interview`) for certain matches **only while it is `suggested`** (an owner's status always
  wins; a later mail for a status the pipeline set becomes a hint too); everything else becomes a line in the
  pipeline column `mail_hint`. `notes` stays untouched; the new status flows into `data/applied.json` as above. Mail
  text is personal data: never logged. **Gmail check:** the run's very first stage `gmail` runs `uv run gmail-check`
  (`check_token` in `src/bot/sources/_gmail_alerts.py`): a revoked or expired token (`RefreshError`) or a missing
  token file → exit 2, stage `needs_owner` with the reason in `details` (`uv run gmail-auth`); then `status_mails` and
  `collect-alerts` are skipped and the run goes on with the Arbeitsagentur. From day 6 after the last `gmail-auth`
  (mtime of the token file, which a refresh does not rewrite) the stage passes with its check `gmail_token_fresh`
  failed ("expires within a day"). `write-verification-log` prints a Gmail problem as the line right below the run line, not under warnings.
  The orchestrator runs the status mails as its own stage `status_mails`, after `gmail`, before the
  login and before `update-excel`; a failure is retried once and then only a warning (the state is not advanced, so
  the mails are read again next run). `report.json` carries its counts (`status_mails`: `statuses_set`,
  `hints_added`), and `write-verification-log` prints them.
- Write with `openpyxl`. Before overwriting, back up the previous file to `logs/xlsx_backups/<timestamp>.xlsx`.
  If the file is open in Excel (locked), write `job_suggestions_<timestamp>.xlsx` and warn instead of failing; the next
  run merges such fallback files back into the main file and moves them to `logs/xlsx_backups/`.
  Each run also writes `job_suggestions_current.csv` and `job_suggestions_archive.csv` (plain-text, read-only mirrors
  of the two sheets for VS Code; owner edits go into the `.xlsx`). The workbook and the CSVs are personal data and git-ignored.
- **Review File** (`applications/D/review.md`, `src/bot/core/_review.py`): `update-excel` also writes it, one section per
  `Current` job (rank, company, position, score, `<!-- job_id: … -->`, folder link, link to `CV_diff.pdf` with the
  Keyword Score before/after all proposed CV Changes, not recomputed on unticks) with one pre-ticked box per CV Change (`- [x] CV add: <term>` / `- [x] CV remove: <term>`)
  and the boxes `- [ ] ready to apply` and `- [ ] write recruiter` (no boxes without a folder). The owner unticks the
  CV Changes he does not want. A rewrite keeps only the owner's ticks and unticks (the file header says so); other
  edits are lost. The daily notification
  opens it. The **watcher** `uv run review-actions` (`src/bot/core/_review_actions.py`, launchd agent
  `local.pipeline.review` from `setup.sh --install-schedule`, every 5 s, log `logs/review.log`) acts on new ticks in
  the Review Files of the last 7 days: "ready to apply" first builds the Job CV (`Job_CV.tex` = the folder's
  `Master_CV.tex`, the Master CV copied by `prepare-application`, with the still-ticked CV Changes, without any it is
  that copy; a folder without the copy, made before the copy existed, uses the current Master CV and logs a warning; compiled with latexmk in a temporary copy of
  `resources/cv/` to `Job_CV.pdf`, A4 like the Master CV) and rebuilds the merged PDF with `Job_CV.pdf` in place of
  `CV.pdf` (same order, read from the merged PDF's bookmarks, re-runnable; the same page-count and size checks as
  `finish-application`, compressed version if > `max_merged_mb`), then opens the folder and the `apply_url` (same rule
  as above); if the build fails, nothing opens;
  "write recruiter" copies `recruiter_message.txt` to the clipboard and opens a LinkedIn people search for
  recruiters/talent acquisition of the company in the owner's default browser. Each tick acts, then its outcome
  (`done` or `failed`) is recorded in `logs/review_done/D.json`. A done tick never acts again (saving again or
  unticking and ticking again opens nothing). A failed tick (build, merged PDF, missing `recruiter_message.txt`,
  invalid `job_posting.json`, job without folder, `open`/`pbcopy`) logs its traceback to `logs/review.log`, shows the
  discreet notification "Review: Fehler, siehe Log" and stops no other tick or day; it does not repeat on every poll,
  but acts again once the owner unticks it, saves, ticks it again and saves. MacTeX's bin folder for the Job CV build
  is `[application] tex_bin` in `config/settings.toml`.
  A tick changes nothing in the Suggestion List; the status lives only there.
- **Master CV review** (by hand, once and again when needed): `scripts/master_cv.sh` starts a read-only Claude agent
  (prompt `orchestrator/master_cv_prompt.md`, schema from `bot.model._cv.CVChanges`) that proposes CV Changes for the
  skills section of the Master CV: broad, common terms of the target roles in `data/profile.md`, each added term with a
  verbatim profile quote as evidence. The pass broadens: it removes only clearly wrong or outdated terms, each with
  a `reason` (shown in the Review File; `master-cv-review` rejects a removal without one). Applying keeps the line
  layout of the skills groups, so the diff of `CV.tex` shows only the changed terms. `uv run master-cv-review --proposal F` (`src/bot/core/_master_cv.py`) checks
  them like `check-letter` does (failed checks go back to the same session, at most 2 fix rounds) and writes
  `logs/master_cv/review.md` (one pre-ticked box per CV Change with its evidence, a link to `CV_diff.pdf`, the Keyword
  Score before/after, and the box `- [ ] apply to Master CV`). The owner unticks unwanted changes, ticks
  "apply to Master CV" and saves. The `review-actions` watcher then re-checks the changes against the current Master
  CV, backs up `resources/cv/CV.tex` and `resources/CV.pdf` to `logs/cv_backups/<timestamp>/`, compiles the new
  Master CV, then replaces `CV.tex` and then `CV.pdf` (each in one rename; a failed compile changes neither).
  Existing application folders keep their own `Master_CV.tex` copy and are not touched. Done/failed lands in
  `logs/master_cv/outcome.txt`: done acts once per proposal, failed notifies once and acts again after untick, save,
  tick, save. A new `master_cv.sh` run starts a new proposal.

## 6. Supervisor / verification agent

One orchestrating agent runs the pipeline and checks every stage. Every check is logged in
`data/jobs/<date>/verification.log`. If a check fails: retry the stage once, then stop and report. Never
quietly continue with bad data.

| Stage | Checks |
|---|---|
| Gmail | `gmail-check` exit 0 (≥ 6 days since `gmail-auth` = warning); exit 2 = `needs_owner`, Gmail steps skipped, the run goes on |
| Status mails | every match quotes its mail verbatim and names a suggestion; a status changes only from `suggested`; failure = warning, the run goes on |
| Login | logged-in state confirmed; no checkpoint/CAPTCHA page |
| Scrape | JSON is valid and matches the schema; every `posted_at` is ≤ N + 1 days old (N = `--days`, default 1); no duplicate `job_id`s; required fields present; description isn't empty or cut off (every preselected job has one, or is listed as `unresolved` with a reason); `company_site`/`job_board` descriptions match title + company, and `job_board` is only used when no official posting was found; the count is plausible (warn if 0 or far above normal) |
| Ranking | 10–13 entries following the selection rule (top 10, ≥ 2 R&D, one per region group, or a warning why not); no closed or stale (> 14 days) posting; every `job_id` exists in `raw_jobs.json`; none of them is in `applied.json`; language rule (no required language above max(owner level, B1)); location rule (`location_fit` of every selected and reserve job quoted from its location or description, country DE); letter language de/en; scores and explanations present; the explanation refers to real profile facts |
| Letters | company, position and address match `job_posting.json`; no leftover text from the template or other companies (e.g. the example company in another company's letter); every claim can be traced back to the profile (no hallucinations, also none added by the humanizer pass); language matches the posting; LaTeX compiles without errors; PDF is exactly 1 page; spelling/grammar pass |
| Folders | the folder exists with the correct name; all files listed in `requirements.md` are present; PDFs open; merged PDF has the expected page count; size limits are respected |
| Excel | `Current` has exactly the ranked jobs; `Archive` only grew (row count before ≤ after); owner-edited columns and `mail_hint` kept; hyperlinks resolve to existing folders |

At the end, write a short run summary (number scraped, top 10 list, warnings, failures) to the log and print it.

Deterministic check tools (the orchestrator adds its own judgement on top): `verify-scrape` (Scrape),
`verify-ranking` (Ranking), `check-letter` (Letters), `finish-application` (Folders), `update-excel`/`verify-excel` (Excel).
The orchestrator only writes its run directory; `scripts/orchestrate.sh` turns its `report.json` into the
`verification.log` block and the printed run summary (`write-verification-log --run-dir <run dir> --date D`), also when
the orchestrator crashed (then the block says so).

## 7. Hard rules for all agents

1. Never submit an application, send a message, or click Apply/Easy Apply on behalf of the owner.
   Only exception: `linkedin-enrich` and
   `company-enrich --linkedin-fallback` may click LinkedIn's "Apply on company website" button of a posting they
   opened anyway, only to read the employer link/posting in the new tab, which is then closed. Never Easy Apply, never fill in or submit anything on the employer site.
   `review-actions` only opens pages and fills the clipboard on the owner's tick; it never pastes or sends anything.
2. Never modify, move or delete anything in `resources/`, `LaTeX_sample/`, `Motivation_Letters/`, `Screenshots/`,
   or earlier `applications/<date>/` folders.
   Exceptions, both the owner's action carried out by the `review-actions` watcher on the owner's tick, never a
   pipeline step: (a) after the owner ticks "apply to Master CV" in `logs/master_cv/review.md`, it backs up and then
   replaces `resources/cv/CV.tex` and `resources/CV.pdf` (Master CV review, Stage 5); nothing else ever changes the
   Master CV. (b) After the owner ticks "ready to apply" in a Review File of the last 7 days, it writes
   `Job_CV.tex`/`Job_CV.pdf` into that day's application folder and rebuilds its merged PDF (Stage 5).
3. Never invent facts about the owner. If a posting needs something not in the profile, say so as a gap.
4. Never print, log or commit credentials or session cookies. `config/.env` and the bot Chrome profile stay local.
   Personal documents (`resources/`, `data/`, `applications/`) are git-ignored; never commit them.
5. Keep LinkedIn traffic low and human-paced. Stop on any CAPTCHA, checkpoint or rate-limit sign.
6. Keep all personal data on this machine. The only external traffic is LinkedIn, company career pages and their
   applicant-tracking systems (to read posting/address details), and the agents' model APIs (including their web search,
   which only gets company names and job titles).
7. Python only runs as `uv run …`. Dependencies are only changed with `uv add/remove …`, never with `pip`. Commit `uv.lock` together with `pyproject.toml`.

## 8. Seeding `data/applied.json`

Before the first ranking run, build the application history (template: `data/applied.example.json`) from the owner's
earlier applications, e.g. the letters in `Motivation_Letters/` and the confirmations in `Screenshots/`. Open the files
to read company and position, and ask the owner if something is unclear. Entry format:
`{company, position, date (if known), source_file, status}`; an unknown position is written as
`"unknown (<where it came from>)"`, which makes the ranking skip every job at that company. `status` is `applied`,
`interview`, `offer`, `rejected`, `unclear` (counts as applied) or `talent_network` (a registration, not an
application: it blocks nothing).

## 9. Defaults (change them in the config or the prompts)

Search region Germany only, jobs in Berlin + 50 km or full remote (`[region]`, `[location]`), and the search terms
(`config/search.toml`); LinkedIn via alert emails
+ short-list enrichment; manual LinkedIn login; A4 paper for every letter; letters only in German or English;
language rule, location rule and selection rule as in Stage 3 (top 10 + R&D minimum 2 + one job per region group); closed or
> 14-day-old postings excluded and replaced; employer link read from the LinkedIn "Apply on company website" button;
jobs from an earlier day's suggestion list are never suggested again.

## 10. Tech stack

macOS, Python 3.13 managed by **uv**, Playwright over CDP + Google Chrome, `pydantic` for data validation, Gmail API (`google-api-python-client`, `google-auth-oauthlib`), `pytest` (`uv run pytest`), `loguru`, `urllib3`, `trafilatura`, `openpyxl` for Excel,
`pypdf` + `Pillow` for PDF merging and compression, **MacTeX** (`latexmk`, `pdflatex`) for letters, Claude Code
CLI (`claude -p`) for the orchestrator, ranking and writer agents. Further dependencies are added with `uv add`.
