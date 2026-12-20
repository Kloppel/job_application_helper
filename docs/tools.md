# Tool contract

Every tool runs from the repository root as `uv run <tool> …`. It logs to **stderr** and prints **one JSON
object to stdout** (its result). Exit code 0 = ok, 1 = error or failed check, 2 = needs the owner (only
`linkedin-session`). Every tool takes `--date D` (ISO, default today) and `--root R` (default cwd).
`D` names the run's folders: `data/jobs/D/`, `applications/D/`.

Shared code: `bot.common` (`_vocabulary`, `_config`, `_paths`, `_io`, `_naming`) and `bot.model`
(`_job.Job`, `_ranking.Ranking`/`AgentRanking`, `_applied.AppliedEntry`, `_report.CheckReport`).
A check tool prints a `CheckReport` (`{"errors": [...], "warnings": [...]}`) and exits 1 when `errors` is not empty.

| Tool | Arguments | Reads | Writes | stdout |
|---|---|---|---|---|
| `linkedin-session` | `[--run-dir DIR] [--login-timeout S]` | `config/settings.toml` | screenshot in `DIR` on failure | `{"status": "logged_in"\|"needs_owner"\|"error", "url", "nav_visible", "detail"}` |
| `collect-ba` | `--date D [--days N]` | `config/search.toml` | `ba_jobs.json` | `{"count", "path"}` |
| `gmail-auth` | – | OAuth client file | OAuth token file | `{"token"}` |
| `collect-alerts` | `--date D [--days N]` | Gmail | `alert_jobs.json` | `{"count", "emails", "path"}` |
| `merge-jobs` | `--date D [--days N]` | `ba_jobs.json`, `alert_jobs.json`, earlier `raw_jobs.json` | `raw_jobs.json` | `{"count", "excluded", "duplicates", "seen_before", "too_old", "outside_region"}` |
| `linkedin-enrich` | `--date D [--days N] (--ids-file F \| --check) [--run-dir DIR]` | `raw_jobs.json` (`--check`: `ranking.json`) | `raw_jobs.json` (after every posting), `links.jsonl` | `{"opened", "enriched", "closed", "failed": [{"job_id", "reason"}]}` |
| `company-enrich` | `--date D --urls-file F [--linkedin-fallback] [--refresh]` | `raw_jobs.json` | `raw_jobs.json`, `links.jsonl` | `{"resolved": [{"job_id", "chars_before", "chars_after", "is_company_mentioned"}], "unresolved": [{"job_id", "reason"}], "linkedin_fallback_jobs", "linkedin_page_views"}` |
| `verify-scrape` | `--date D [--days N] [--since RUN_ID] [--ids-file F] [--enrich-summary F…] [--company-urls F] [--company-summary F…]` | `raw_jobs.json`, `links.jsonl`, previous day's `raw_jobs.json` | – | `CheckReport` + `counts` |
| `select-ranking` | `--date D [--drop-unavailable] [--drop JOB_ID --reason R]` | `ranking.agent.json`, `raw_jobs.json`, `ranking.json` | `ranking.json`; `--drop` moves the folder to `applications/D/_withdrawn/` | `{"ranking": {"selected": [...]}, "verify": CheckReport}` |
| `verify-ranking` | `--date D` | `ranking.json`, `raw_jobs.json`, `data/applied.json` | – | `CheckReport` |
| `prepare-application` | `--date D --rank R` | `ranking.json`, `raw_jobs.json`, `LaTeX_sample/`, `resources/` | `applications/D/<Company>_<Position>/` | `{"folder", "tex", "letter_language"}` |
| `check-letter` | `--folder F` | `MotLet_*.tex/.pdf`, `build.log`, `job_posting.json` | – | `{"errors", "warnings", "words", "pages"}` |
| `finish-application` | `--folder F --writer-json W` | the folder | `Application_*_merged.pdf` (+ `_compressed.pdf` if > 5 MB) | `CheckReport` |
| `merge-pdfs` | `[--compress] -o OUT a.pdf b.pdf …` | the PDFs | `OUT` (+ `OUT_compressed.pdf`) | `{"output", "pages", "size_mb"}` |
| `update-excel` | `--date D` | `ranking.json`, folders, `job_suggestions.xlsx` | `job_suggestions.xlsx` (+ backup), CSV mirrors, `data/applied.json` | `{"current", "archive_added", "applied_added", "fallback_file"}` |
| `verify-excel` | `--date D` | `job_suggestions.xlsx`, `ranking.json` | – | `CheckReport` |
| `write-verification-log` | `--run-dir R --date D` | `R/report.json` | appends to `verification.log` | the run summary text block |

Shell scripts (macOS, `scripts/`): `orchestrate.sh [--days N] [--resume RUN_ID]`, `rank.sh D [--days N]`,
`write_application.sh D RANK [RUN_DIR]`, `build_letter.sh FOLDER`, `merge_pdfs.sh`, `bg.sh start|wait`, `setup.sh`.
`claude.sh` (sourced) holds `CLAUDE_MODEL` (default `opus`), `CLAUDE_FALLBACK_MODEL` (default `sonnet`) and
`claude_run` (= `claude -p --model … --fallback-model …`).

Input files written by the orchestrator into its run directory `logs/runs/<run id>/`: `enrich_ids.txt` (one
`job_id` per line, optionally followed by a reason), `company_urls.txt` (`<job_id>  <url or ->  <note>` per line,
the first line per job wins).
