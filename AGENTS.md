# Bewerbungen – Automated Job Search & Application Pipeline

This file is the project brief for every agent (Claude Code, the pipeline's Claude agents, sub-agents) working in this folder.
Read it fully before doing anything. It describes the goal, the existing resources, the pipeline,
the folder/data conventions, and the verification rules that every stage must pass.

## 1. Goal

Each day, automatically:

1. Log in to the owner's personal LinkedIn account.
2. Collect **all job postings published in the last 24 h** (or the last N days with `orchestrate.sh --days N`) that match the owner's search profile, and store them as JSON.
3. Start a **ranking agent** (Claude) that compares the postings with the owner's professional profile and
   application history, and selects the **top 10** jobs to apply to, plus R&D roles (until there are 2) and one job per
   region group that would otherwise be missing (10–16 in total).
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
| `LaTeX_sample/main.tex`, `LaTeX_sample/brownletter.cls` | **Template for every motivation letter.** `main.tex` is a finished example letter that shows the expected tone, length (7–9 paragraphs, 450–650 words, at most 2 pages), and structure |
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
│   ├── ranking_prompt.md          # ranking agent (Stage 3)
│   └── writer_prompt.md           # writer agents (Stage 4)
│                                  # JSON schemas are derived from the pydantic models at runtime (no schema files)
├── scripts/
│   ├── setup.sh                   # idempotent environment setup
│   ├── orchestrate.sh             # pipeline entry point (starts the Claude orchestrator)
│   ├── claude.sh                  # shared Claude CLI model settings + overload fallback (sourced)
│   ├── bg.sh                      # start/poll long-running tools outside the agent's command time limit
│   ├── rank.sh                    # Stage 3: ranking agent + select-ranking (selection rule) + verify-ranking
│   ├── write_application.sh       # Stage 4: one application (prepare, writer agent, build + check, merge)
│   ├── build_letter.sh            # latexmk (MacTeX) + check-letter
│   └── merge_pdfs.sh              # merge PDFs in the given order, by hand from any folder
├── data/
│   ├── profile.md                 # structured owner profile (source of truth for the agents)
│   ├── applied.json               # application history (seeded from Motivation_Letters/ + Screenshots/)
│   └── jobs/<YYYY-MM-DD>/
│       ├── ba_jobs.json           # Arbeitsagentur postings (collect-ba)
│       ├── alert_jobs.json        # LinkedIn alert-email postings (collect-alerts)
│       ├── raw_jobs.json          # merged + deduplicated postings of the day (merge-jobs, linkedin-enrich)
│       ├── links.jsonl            # link log: every LinkedIn view and employer page a tool opened (append-only)
│       ├── ranking.json           # final selection (10–16) + reserve + scores + reasoning (ranking.agent.json: the agent's raw answer)
│       └── verification.log       # supervisor report for that run
├── applications/<YYYY-MM-DD>/<Company>_<Position>/
│   ├── job_posting.json           # the full posting this application is for
│   ├── requirements.md            # submission requirements: portal/email, separate vs merged PDFs, size limits, language, deadline
│   ├── MotLet_<Company>_<Position>.tex, brownletter.cls  # letter source (copy of LaTeX_sample/main.tex)
│   ├── MotLet_<Company>_<Position>.pdf
│   ├── build.log                  # LaTeX log of the last compile (read by check-letter)
│   ├── <default documents>.pdf    # CV + certificates from [application] default_documents
│   ├── <further documents>.pdf    # only the ones that make sense for this job (profile.md "Documents")
│   └── Application_<Company>_<Position>_merged.pdf   # letter + CV + certificates in one file (+ compressed version if > 5 MB)
├── job_suggestions.xlsx           # always-current + archived list of suggestions
├── src/bot/                       # pipeline code (Python package, one entry point per stage)
│   ├── common/                    # _vocabulary (shared types/enums), _config, _paths, _io, _naming
│   ├── model/                     # _job, _ranking, _applied, _report, _writer, _run_report, _link_log, _enrich
│   ├── sources/                   # _arbeitsagentur, _gmail_alerts, _merge (Stage 2a–2c)
│   ├── browser/                   # _chrome, _linkedin_session, _linkedin_enrich, _company_enrich (Stages 1, 2e, 2g)
│   └── core/                      # _verify_jobs, _ranking, _applications, _pdf_merge, _excel, _verification_log
└── logs/
    ├── runs/<run id>/             # report.json, orchestrator.log, enrich_ids.txt, company_urls.txt, screenshots (git-ignored)
    └── xlsx_backups/              # copy of job_suggestions.xlsx before every rewrite (git-ignored)
```

Naming: `<Company>_<Position>` is ASCII-only with `_` instead of spaces and umlauts transliterated
(ä→ae, ö→oe, ü→ue, ß→ss), max ~80 characters, e.g. `Acme-Tech_Consultant_Data_Science`.
Dates are always ISO `YYYY-MM-DD`.

## 5. Pipeline stages

The whole pipeline is started by one entry point, `scripts/orchestrate.sh [--days N]` (N = lookback in days, default 1;
e.g. `--days 7` to catch up on a week; every stage-2 tool takes the same `--days N`) (scheduled daily later, e.g. via
launchd or cron). It runs `uv sync --locked`, then starts the **Claude orchestrator**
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
Long-running tools are started with `scripts/bg.sh start …` and polled with `scripts/bg.sh wait …`, so the
orchestrator's command time limits can't kill them.

### Stage 1 – LinkedIn login
Tool: `uv run linkedin-session [--run-dir DIR] [--login-timeout S]`
(`src/bot/browser/_linkedin_session.py`). Prints one JSON object; exit code 0 logged in, 2 needs owner, 1 error.
- LinkedIn has **no public API for searching jobs on a personal account** (the official APIs are partner-only),
  so Playwright drives the installed **Google Chrome** over the DevTools protocol (CDP).
- **Dedicated bot profile** at `~/Library/Application Support/BewerbungenBot/ChromeProfile` (outside the repo), DevTools port
  **9333** on `127.0.0.1` (see `config/settings.toml`). Chrome ≥ 136 refuses automation of the default profile,
  and the owner's personal Chrome must never be touched; it runs as a separate process.
- Window rules: bot Chrome closed → start it on LinkedIn. Bot Chrome open → reuse a window whose tabs are all
  LinkedIn (empty new-tab pages don't count); otherwise open a **new window** and leave the existing ones alone.
- Login is manual, once: the tool opens the login page and waits (default 300 s) for the owner. The session
  cookie stays in the bot profile, so later runs are logged in automatically. No password is stored.
- Logged in = on `/feed` **and** LinkedIn's `li_at` session cookie exists; the global nav is reported as
  `nav_visible`. On CAPTCHA, 2FA or `/checkpoint`: wait for / hand over to the owner, never work around it.

### Stage 2 – Collect jobs from the last 24 h (hybrid)
LinkedIn search is **not** scraped (User Agreement §8.2, account risk). Instead (details: `docs/stage2-job-collection.md`):

| Step | Tool | Source |
|---|---|---|
| 2a | `uv run collect-ba --date D` | Bundesagentur für Arbeit job search API (unofficial public key; search `pc/v6/jobs`, descriptions `pc/v4/jobdetails`), one search per `[arbeitsagentur] queries` term, full descriptions → `ba_jobs.json` |
| 2b | `uv run collect-alerts --date D` | LinkedIn **job-alert emails** read from Gmail (API, read-only; one-time `gmail-auth`) → `alert_jobs.json`. Parses the email's text part; stores clean `linkedin.com/jobs/view/<id>/` URLs (the email links carry one-time login tokens) |
| 2c | `uv run merge-jobs --date D` | merges, applies `exclude_companies`, drops jobs with a known country outside `[region] countries`, deduplicates (job_id, then normalised company + title; the entry with a description wins, then the one with a country), sets `seen_before` → `raw_jobs.json` |
| 2d | orchestrator | preselects ≤ 15 (≤ 30 if `--days` > 1, `max_jobs_multi_day`, ) LinkedIn alert jobs that fit the profile (title/company/location only) → `enrich_ids.txt` |
| 2e | `uv run linkedin-enrich --date D --ids-file F` | the logged-in bot opens only those postings, each in a new tab, **random pause of 120 s × Beta(1.2, 6)** (median ~16 s) between them, reads description + Easy-Apply flag, the posting date LinkedIn shows (`listed_at`), whether it is closed ("no longer accepting applications" → `closed`) and the employer link behind "Apply on company website" (`external_apply_url`), saves after every posting. `--check`: post-ranking check of ranked jobs not opened yet |
| 2f | orchestrator (Claude web search) | for preselected (and BA) jobs still without a description: finds the posting on the employer's careers site / ATS; only if no official posting exists, the same posting on a job board → `company_urls.txt` |
| 2g | `uv run company-enrich --date D --urls-file F --linkedin-fallback` | reads those employer pages in new tabs (JSON-LD `JobPosting`, else main text; title must match). Fallback for LinkedIn jobs: the "Apply on company website" button's target, clicked only if needed. Application forms are rejected; `--refresh` replaces a description judged invalid (or removes it). Unsolved jobs stay as `unresolved`, never dropped |

- Region: DACH, Benelux, DK/SE/NO, UK & IE (`[region] countries`). The Arbeitsagentur covers DE (+ some AT/CH);
  everything else comes from LinkedIn alerts (one alert per country, `docs/setup-linkedin-alerts.md`).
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
  (DACH, Benelux, Nordics, UK_IE) without an entry, add that group's best valid posting. Fit wins over headcount: a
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
- Exclude postings the owner has already applied to (same company + similar role), and anything
  excluded in the config.
- **Exclude postings already suggested on an earlier day**: a job in `top` of an earlier
  `data/jobs/<date>/ranking.json` (same `job_id`, or same company + similar role) counts as applied or not wanted →
  `reason = "already_suggested"`; `select-ranking --drop-unavailable` drops it and promotes the reserve.
- Score every remaining posting (0–100) on: skill and experience fit, seniority fit, location/remote fit,
  how similar it is to roles the owner has applied to before, and realistic chances of success.
  Give a 2–3 sentence explanation for each ranked job, plus the matching profile points and any gaps.
- **Degree rule:** exclude PhD positions (roles offered to obtain a
  doctorate, including doctoral studentships and Doktorand positions). Also exclude **any role** requiring a
  mathematics (including applied mathematics/statistics) or computer science PhD without accepting physics,
  a broad field including physics, or related/similar fields ("or equivalent" also counts). Use `reason = "degree"`
  with quoted evidence. Optional/preferred PhDs do not exclude. A role requiring an existing PhD is not itself
  a PhD position. Other degree mismatches are only named in `gaps` (not penalised); the owner decides case by case.
- Output `data/jobs/<date>/ranking.json` with 10–16 entries (fewer than 10 only if fewer valid postings exist; log why).

### Stage 4 – Writer agents (one fresh agent per job)
- Each job gets its own new agent instance (separate context), so details of one company never end up in another letter.
- Tools: `scripts/write_application.sh D <rank> [run dir]` runs `prepare-application` (folder, `job_posting.json`, letter
  template, default documents), a fresh writer agent (`claude -p` in the folder, read access to `data/`, `resources/`, `LaTeX_sample/`, prompt
  `orchestrator/writer_prompt.md`), `scripts/build_letter.sh` (compile + `check-letter`; failed checks go back to the
  writer, at most 2 fix rounds) and `finish-application --writer-json` (merged PDF in the writer's `documents` order +
  folder checks; the writer result and every check land in `<run dir>/writer_<rank>.*`). Code: `src/bot/core/_applications.py`.
  Deliberately unlike the old Codex pipeline, a fix round resumes the writer's own session instead of starting a new
  agent: it keeps the posting and profile facts it already read and changes only what the check names.
- A job whose letter/folder check still fails after one retry is replaced:
  `select-ranking --drop <job_id> --reason letter_failed` moves its folder to `applications/D/_withdrawn/`, promotes
  the next reserve job, and the orchestrator writes that one (at most 3 replacements per run; logged as a warning).
- `prepare-application` copies `LaTeX_sample/main.tex` to `MotLet_<Company>_<Position>.tex` and adds a preamble:
  UTF-8 input, T1 fonts + Latin Modern (real umlaut glyphs; the OT1 default puts them together from accent + letter,
  which shows up as "a¨" in the PDF text), babel (`ngerman`/`english`), **A4 paper** (set in the letter, since
  `brownletter.cls` stays unchanged) and `\subjectname` = "Betreff" for German letters. The writer then replaces:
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
- Compile with `latexmk -pdf` (MacTeX). Remove aux files afterwards. Length: 450–650 words (like the
  owner's sent letters), at most 2 pages.
- `check-letter` checks: LaTeX errors/missing glyphs, A4, 1–2 pages, ≥ 380 words, umlauts (no accent artefacts, every umlaut word
  of the source in the PDF text, no ae/oe/ue spellings in German letters), language (de/en only, as ranked),
  German "Betreff"/"Sehr geehrte"/"Mit freundlichen Grüßen", template leftovers (`[application] template_leftovers`), placeholders,
  other companies from `applied.json`, company name and exact job title.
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
- Sheet **`Current`**: today's ranked jobs (10–16), overwritten on every run.
- Sheet **`Archive`**: append-only history of all suggestions from all runs. Never delete or reorder rows there.
- Columns: `date, rank, score, company, position, location, workplace_type, posted_at, linkedin_url,
  apply_url, deadline, submission_format, application_folder (hyperlink), reasoning, status, notes, job_id, slot` (`slot` = `top`/`rnd`/`region`: why the job is listed).
  `job_id` is the row key together with `date` (Arbeitsagentur jobs have no LinkedIn URL). `deadline`,
  `submission_format` and `apply_url` come from the bullet lines of the folder's `requirements.md`; `apply_url` is the
  first specific employer link (not linkedin.com, not a bare homepage) of: `requirements.md`, the `company_site`
  `description_url`, `external_apply_url`; the LinkedIn URL only if none exists (e.g. Easy Apply).
- `status` (`suggested / applied / rejected / interview / offer / skipped`) and `notes` are maintained **by the owner**.
  The pipeline must keep existing values when it rewrites the file, and must feed `status = applied` back into `data/applied.json`
  (also `interview`/`offer`/`rejected`, which imply a sent application). The owner may edit either sheet; a value set in
  `Current` wins over the default in `Archive`.
- Write with `openpyxl`. Before overwriting, back up the previous file to `logs/xlsx_backups/<timestamp>.xlsx`.
  If the file is open in Excel (locked), write `job_suggestions_<timestamp>.xlsx` and warn instead of failing; the next
  run merges such fallback files back into the main file and moves them to `logs/xlsx_backups/`.
  Each run also writes `job_suggestions_current.csv` and `job_suggestions_archive.csv` (plain-text, read-only mirrors
  of the two sheets for VS Code; owner edits go into the `.xlsx`). The workbook and the CSVs are personal data and git-ignored.

## 6. Supervisor / verification agent

One orchestrating agent runs the pipeline and checks every stage. Every check is logged in
`data/jobs/<date>/verification.log`. If a check fails: retry the stage once, then stop and report. Never
quietly continue with bad data.

| Stage | Checks |
|---|---|
| Login | logged-in state confirmed; no checkpoint/CAPTCHA page |
| Scrape | JSON is valid and matches the schema; every `posted_at` is ≤ N + 1 days old (N = `--days`, default 1); no duplicate `job_id`s; required fields present; description isn't empty or cut off (every preselected job has one, or is listed as `unresolved` with a reason); `company_site`/`job_board` descriptions match title + company, and `job_board` is only used when no official posting was found; the count is plausible (warn if 0 or far above normal) |
| Ranking | 10–16 entries following the selection rule (top 10, ≥ 2 R&D, one per region group, or a warning why not); no closed or stale (> 14 days) posting; every `job_id` exists in `raw_jobs.json`; none of them is in `applied.json`; language rule (no required language above max(owner level, B1)); letter language de/en; scores and explanations present; the explanation refers to real profile facts |
| Letters | company, position and address match `job_posting.json`; no leftover text from the template or other companies (e.g. the example company in another company's letter); every claim can be traced back to the profile (no hallucinations); language matches the posting; LaTeX compiles without errors; PDF is 1–2 pages; spelling/grammar pass |
| Folders | the folder exists with the correct name; all files listed in `requirements.md` are present; PDFs open; merged PDF has the expected page count; size limits are respected |
| Excel | `Current` has exactly the ranked jobs; `Archive` only grew (row count before ≤ after); owner-edited columns kept; hyperlinks resolve to existing folders |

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
2. Never modify, move or delete anything in `resources/`, `LaTeX_sample/`, `Motivation_Letters/`, `Screenshots/`,
   or earlier `applications/<date>/` folders.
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

Search region DACH, Benelux, DK/SE/NO, UK & IE and the search terms (`config/search.toml`); LinkedIn via alert emails
+ short-list enrichment; manual LinkedIn login; A4 paper for every letter; letters only in German or English;
language rule and selection rule as in Stage 3 (top 10 + R&D minimum 2 + one job per region group); closed or
> 14-day-old postings excluded and replaced; employer link read from the LinkedIn "Apply on company website" button;
jobs from an earlier day's suggestion list are never suggested again.

## 10. Tech stack

macOS, Python 3.13 managed by **uv**, Playwright over CDP + Google Chrome, `pydantic` for data validation, Gmail API (`google-api-python-client`, `google-auth-oauthlib`), `pytest` (`uv run pytest`), `loguru`, `urllib3`, `trafilatura`, `openpyxl` for Excel,
`pypdf` + `Pillow` for PDF merging and compression, **MacTeX** (`latexmk`, `pdflatex`) for letters, Claude Code
CLI (`claude -p`) for the orchestrator, ranking and writer agents. Further dependencies are added with `uv add`.
