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
| A **LinkedIn** account and a **Gmail** account that receives LinkedIn's job-alert emails | |

Then run once: `scripts/setup.sh` (installs Python 3.13 and the locked dependencies, checks Chrome, TeX and `claude`).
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
- `main.tex`: replace the fictional example with one of your own finished letters (7–9 paragraphs, 450–650 words,
  at most 2 pages). Keep the `\documentclass[11pt]{brownletter}` line and the `\name`, `\signature`, `\subject`,
  `letter` environment, `\opening` and `\closing` structure. The writer agents copy it for every job and imitate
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
   (`docs/setup-gmail-api.md`).
3. **LinkedIn login in the bot Chrome:** run `uv run linkedin-session` and log in by hand in the window
   that opens (once; the session cookie stays in the bot profile). No password is stored.

## 4. Running

```bash
scripts/orchestrate.sh              # collect the last 24 h, rank, write letters, update the Excel list
scripts/orchestrate.sh --days 7     # catch up on a week
scripts/orchestrate.sh --resume <run id>   # continue a crashed/stopped run
```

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
