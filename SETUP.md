# Setup guide

This repository contains the code of an automated job-search and application-preparation pipeline. It collects job
postings every day, has an AI agent rank them against your profile, writes a tailored LaTeX motivation letter per job
and keeps an Excel list of suggestions. **It never submits anything**: you review and send every application yourself.
The full design is in `AGENTS.md` (also the brief for the AI agents); this file only says what you need to put where.

No personal data is included. You add your own documents, profile and letter template as described below. Every
file that holds personal data is git-ignored.

## 1. Requirements

| What | Notes |
|---|---|
| **macOS**, or **Linux / Windows WSL2** | Everything runs natively in the terminal. On Windows everything runs *inside* WSL2, Chrome included (Linux Chrome via WSLg: the DevTools port of a Windows Chrome is not reachable from WSL). On Linux/WSL install `uv`, `google-chrome`, `jq`, `latexmk`, `texlive-lang-german`, `texlive-fonts-recommended` with apt/the installers, and use the Linux paths noted at the top of `config/settings.toml` |
| **uv** | `brew install uv` |
| **Google Chrome** | Path in `config/settings.toml` → `[chrome] exe` (default `/Applications/Google Chrome.app/…`) |
| **MacTeX** | `brew install --cask mactex-no-gui` (provides `latexmk`, `pdflatex`) |
| **Claude Code CLI** | `claude` on the `PATH`, logged in. Models are set in `scripts/claude.sh` (`CLAUDE_MODEL`, default `opus`; `CLAUDE_FALLBACK_MODEL`, default `sonnet`) |
| **humanizer plugin** for Claude Code | Every letter gets a pass with its skill `humanizer:humanizer`: `claude plugin marketplace add blader/humanizer`, then `claude plugin install humanizer@humanizer` (in a session: `/plugin install humanizer`) |
| A **LinkedIn** account and a **Gmail** account that receives LinkedIn's job-alert emails | |

Then run once: `scripts/setup.sh` (installs Python 3.13 and the locked dependencies, checks Chrome, TeX, `claude` and the humanizer plugin).
Tests: `uv run pytest`.

## 2. Where to put what

```
<repo>/
├── resources/                       ← YOUR DOCUMENTS (PDF), see resources/README.md
│   ├── CV.pdf                         always attached; name must start with "CV"
│   ├── Degree_Certificate.pdf         always attached (default list, editable)
│   ├── Reference_Letter.pdf           always attached (default list, editable)
│   └── Publication_List.pdf, …        optional, attached when data/profile.md says so
├── data/
│   ├── profile.md                   ← YOUR PROFILE: copy data/profile.example.md and fill it in
│   └── applied.json                 ← YOUR APPLICATION HISTORY: copy data/applied.example.json (or start with [])
├── LaTeX_sample/
│   ├── main.tex                     ← YOUR EXAMPLE LETTER: replace the fictional one with a finished letter of yours
│   └── brownletter.cls              ← YOUR SENDER BLOCK: name, address, email, phone (header + footer)
├── Motivation_Letters/              ← optional: earlier letters (PDF), used as style reference and history
├── Screenshots/                     ← optional: application confirmations, used to build applied.json
└── config/
    ├── settings.toml                ← Chrome path, bot profile, Gmail OAuth files, [application] documents
    └── search.toml                  ← search terms, countries, languages, ranking rules
```

### 2.1 `resources/` – your documents
Put your CV, certificates and reference letters here as PDF. The ones in `config/settings.toml` →
`[application] default_documents` (default `CV.pdf`, `Degree_Certificate.pdf`, `Reference_Letter.pdf`) are copied into
every application folder in that order, after the letter. Change the list to your own file names. A document that
must never be attached automatically (e.g. a reference addressed to one employer) goes into `never_attach` (file-name
prefix).

### 2.2 `data/profile.md` – your profile
`cp data/profile.example.md data/profile.md` and fill in every section. The agents use **only** this file for facts
about you, so be complete: degrees with grades and thesis topics, each job with methods and results, projects,
skills, languages, preferred location, target roles, domains you don't want ("Not interested in"), which documents
to add for which roles, and honest gaps.

### 2.3 `data/applied.json` – where you have already applied
`cp data/applied.example.json data/applied.json` and replace the examples with your applications (or write `[]`).
Jobs at the same company with a similar role are not suggested again. An entry with `"position": "unknown (…)"`
blocks every job at that company. Later, when you set `status = applied` in `job_suggestions.xlsx`, the pipeline adds
the entry here by itself.

### 2.4 `LaTeX_sample/` – letter template and letterhead
- `brownletter.cls`: replace the fictional sender (`Alex Example`, address, email, phone) in the **header** block
  (`\departmenthead`) and the **footer** block (`\departmentfoot`) with your details. Change nothing else.
- `main.tex`: replace the fictional example with one of your own finished letters (the writer keeps
  it to 1 page: 5–6 paragraphs, 300–340 words of body text). Keep the `\documentclass[11pt]{brownletter}` line and the `\name`,
  `\signature`, `\subject`, `letter` environment, `\opening` and `\closing` structure. The writer agents copy it for every job and imitate
  its tone and structure.
- Then update `config/settings.toml` → `[application] template_leftovers` with the distinctive words of your example
  letter (its company, street, city, job title). `check-letter` rejects new letters that still contain them.

### 2.5 `config/search.toml` – what to search for
Edit the search terms (`[arbeitsagentur] queries`; the LinkedIn keyword string lives in the alerts themselves,
`docs/setup-linkedin-alerts.md`), the target countries and region groups, `default_country` (your own country, which LinkedIn leaves out of locations), your language levels
(`[languages] owner`, CEFR) and the ranking rules (`[ranking]`). `[filters] exclude_companies` drops companies
entirely.

### 2.6 `config/settings.toml` – machine settings
Check `[chrome] exe` (Chrome path). The bot uses its own Chrome profile under `~/Library/Application Support/BewerbungenBot/`
(outside the repo), so your personal Chrome is never touched. The Gmail OAuth client and token are stored there as well.

## 3. One-time accounts setup

1. **LinkedIn job alerts:** create one alert per target country with your keyword string, daily, by email
   (`docs/setup-linkedin-alerts.md`).
2. **Gmail API (read-only):** create a Google Cloud OAuth desktop client, save it as
   `~/Library/Application Support/BewerbungenBot/gmail_client_secret.json`, then run `uv run gmail-auth`
   (`docs/setup-gmail-api.md`). The login expires after 7 days: run `uv run gmail-auth` again when the notification
   says "Gmail-Login läuft bald ab" or "Gmail-Login nötig".
3. **Gmail filters (optional):** in Gmail → Settings → Filters and Blocked Addresses → *Import filters*, choose
   `config/gmail_filters.xml`, tick *Apply new filters to existing email*, then *Create filters*. Filter 1 moves the
   job-alert emails (LinkedIn, Stepstone, Indeed, kununu) out of the inbox into the neutral label `alerts`; filter 2
   puts application mails (applicant-tracking senders, "Deine Bewerbung", "your application", …) into the label
   `Bewerbung` and leaves them in the inbox, so an invitation is not missed. Nothing is deleted: `collect-alerts` and
   `collect-status-mails` search all mail, so archived emails are still found, and the pipeline's Gmail access stays
   read-only.
4. **LinkedIn login in the bot Chrome:** run `uv run linkedin-session` and log in by hand in the window
   that opens (once; the session cookie stays in the bot profile). No password is stored.

## 4. Running

```bash
scripts/orchestrate.sh              # collect the last 24 h, rank, write letters, update the Excel list
scripts/orchestrate.sh --days 7     # catch up on a week
scripts/orchestrate.sh --resume <run id>   # continue a crashed/stopped run
```

### Daily run at 06:00

```bash
scripts/setup.sh --install-schedule        # terminal-notifier (brew), launchd jobs (daily run, Review File watcher) + wake at 05:55 (asks for your password once, for pmset)
scripts/setup.sh --uninstall-schedule      # remove all of them again
```

- The Mac must be on power and you must be logged in (launchd runs the job in your user session). Run the install
  again after you move the repository or change your `PATH`; the job keeps the `PATH` of the shell it was installed from.
- A run missed while the Mac slept or was off is caught up once on wake or at login; never before 06:00 and never
  twice a day (`logs/last_daily_run`). While a run is going, `orchestrate.sh` starts no second one (exit code 75).
- At the end a silent notification titled "Pipeline" says only the start time and the result, e.g.
  "Lauf 06:00 fertig: 12 neu" or "Lauf 06:00: Fehler". A click opens the day's Review File
  (`applications/<date>/review.md`) or else the day's applications folder. The click needs `terminal-notifier`,
  which `--install-schedule` installs with Homebrew (without Homebrew it warns; install it by hand). The install
  sends one test notification; if it says notifications are off, allow them in System Settings → Notifications →
  terminal-notifier → Allow Notifications (a run that can't notify logs an error with the same fix in `logs/daily.log`).
- Review File `applications/<date>/review.md`: tick a box and save. "ready to apply" opens the application folder
  and the application page; "write recruiter" copies the Recruiter Message to the clipboard and opens a LinkedIn
  search for the company's recruiters (paste and send it yourself). Each box acts once, for files of the last 7 days
  (watcher log: `logs/review.log`). A box that failed shows "Review: Fehler, siehe Log"; untick it, save, tick it and
  save to try again. Keep the status in `job_suggestions.xlsx`.
- Log: `pipeline_<run id>.log` in the repository root shows the latest (or running) run: start line, stages, checks,
  warnings, summary, exit code. The scheduler's own log is `logs/daily.log`. `--uninstall-schedule` runs `sudo pmset repeat cancel`, which also removes other repeating
  wake events.

Results:
- `applications/<date>/<Company>_<Position>/`: letter (`.tex` + `.pdf`), `requirements.md` (how to apply, deadline,
  what you still need to add), your documents, and a merged application PDF.
- `job_suggestions.xlsx`: sheet `Current` (today's suggestions) and `Archive` (all of them). Maintain `status` and
  `notes` there yourself.
- `data/jobs/<date>/`: collected postings, ranking, verification log. `logs/runs/<run id>/`: run reports.

Single stages can be run by hand; see `AGENTS.md` §5 and the `docs/` folder.

## 5. Privacy

Your documents, profile, application history, collected jobs, generated applications, the Excel list and logs are
all git-ignored. Check `git status` before every commit anyway, and never push a repository that contains them to
a public remote.
