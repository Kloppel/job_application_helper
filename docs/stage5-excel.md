# Stage 5 – Excel suggestion list

`uv run update-excel --date D` writes `job_suggestions.xlsx`; `uv run verify-excel --date D` checks it.
Code: `src/bot/core/_excel.py`.

## Sheets and columns

- `Current`: the ranked jobs of `data/jobs/D/ranking.json`, rewritten on every run.
- `Archive`: every suggestion of every run. Rows are only added or refreshed, never deleted or reordered.
- Columns (derived from `SuggestionRow`): `date, rank, score, company, position, location, workplace_type,
  posted_at, linkedin_url, apply_url, deadline, submission_format, application_folder, reasoning, status, notes,
  mail_hint, job_id, slot`. Row key: `date` + `job_id`. A workbook written before `mail_hint` existed is still
  read; the column is added at the end.
- `application_folder` is the folder path relative to the repo, with a hyperlink. The folder is found by the
  `job_id` in its `job_posting.json`; empty if the letter for that job failed.
- Columns you add yourself are left alone: they keep their place and their cells (matched by row key). A column
  you add to one sheet also appears, empty, in the other. Deleted pipeline columns come back at the end.

## Values from `requirements.md`

Bullet lines `- Key: value` (bold keys allowed) are read:
- `deadline`: the first bullet whose key contains "deadline".
- `submission_format`: the first bullet whose key contains "submission" or "format".
- `apply_url`: the first specific employer link (not linkedin.com, not a bare homepage) of: the URLs in the bullet
  lines (parentheses inside a URL are kept, an unbalanced closing one is cut), the `description_url` of a `company_site` description, `external_apply_url`. Without one: the posting URL
  (LinkedIn for Easy Apply, else the Arbeitsagentur page).

## Owner columns

`status` (dropdown in both sheets: `suggested / applied / rejected / interview / offer / skipped`; case-insensitive,
empty = `suggested`) and
`notes` belong to the owner. A value set in one place wins over the default in the other: `Current` over
`Archive`, a newer file over an older one. The default never erases a value the owner set (so a status cannot be
reset to `suggested` through the sheet).
Every `Archive` row with `applied`, `interview`, `offer` or `rejected` goes into `data/applied.json` (once per
`job_id`; a later status change updates the entry).

## Status from mails

Confirmation, rejection and invitation mails set the status, so the owner records nothing after sending. The
orchestrator runs these steps as its first stage `status_mails` (before the login and before `update-excel`, so
`verify-excel` checks only what `update-excel` changed). A failed step is retried once, then it is a warning and the
run goes on.
1. `uv run collect-status-mails --date D [--days N]` (`src/bot/sources/_status_mails.py`) reads the same Gmail
   account as `collect-alerts` (read-only scope, same token). It searches mails received since the last applied run
   (`data/status_mails_state.json`; the first run looks back `N` days) that name a company of a suggestion with
   status `suggested`, `applied` or `interview` (legal form like GmbH/AG cut off; LinkedIn alerts and sent mail
   left out; a company whose name is empty without the legal form is skipped with a warning) and writes
   `data/jobs/D/status_mails.json`: those suggestions plus each mail's sender, subject, date and plain-text part
   (cut at 4000 characters; Gmail's snippet for HTML-only mails; none if neither exists). Mail text is never logged.
2. `scripts/match_mails.sh D`: a read-only Claude agent (`orchestrator/status_mails_prompt.md`, schema from
   `bot.model._status_mail.AgentMailMatches`) assigns each mail to at most one suggestion (`job_id`) with `kind`
   (`confirmation` / `rejection` / `invitation`), a verbatim `evidence` line and `is_certain`;
   `uv run read-mail-agent --date D --envelope F` checks the agent's answer and writes `status_mails.agent.json`.
   Skipped when there are no mails.
3. `uv run apply-status-mails --date D` (`src/bot/core/_status_mail_apply.py`) checks every match (mail and job exist, the quote is in the mail's subject or
   text, whitespace runs count as one space; any failure: nothing is written) and applies it:
   - certain and the status is still `suggested`: `status` = `applied` / `rejected` / `interview`;
   - otherwise (uncertain, or a status the owner set): a line `<kind>? <date> <sender>: <subject>` in the pipeline
     column `mail_hint` (once per mail; a missing sender or subject is left out); the owner decides with the status
     dropdown. A match whose status is already that status changes nothing.
   - A status the pipeline set from a mail is not `suggested` any more, so a later mail for it (e.g. a rejection
     after the confirmation) also only becomes a hint.
   `notes` is never touched. The new status goes into `data/applied.json` as above, and the locked-file fallback
   works the same way. Only then is the state file moved to the end of the mail window, so a failed run reads the
   same mails again. The result counts `statuses_set` and `hints_added`; the orchestrator copies them into the
   `status_mails` field of `report.json`, and `write-verification-log` prints them in the run block.

## Files

- Before a rewrite: copy to `logs/xlsx_backups/<timestamp>.xlsx`.
- File open in Excel (`~$job_suggestions.xlsx` exists, or the save fails): write `job_suggestions_<timestamp>.xlsx`
  and warn. The next run merges every such file (newest wins) and moves it to `logs/xlsx_backups/`.
- Every run also writes `job_suggestions_current.csv` and `job_suggestions_archive.csv` (read-only mirrors, UTF-8,
  LF line endings, same columns as the sheets).

## `verify-excel`

Checks the newest workbook (main file or fallback): `Current` holds exactly the ranked jobs of `D`, each in
`Archive`; a folder link must point to an existing folder (a row without a folder is a warning); compared with the newest backup, `Archive` lost no row and the owner
columns are as the merge rule says (`status`, `notes` and `mail_hint` unchanged). Limit: a fallback file merged in the same run can make the owner-column check
report a change that is in fact the newer value.

`verify-excel` checks the diff of the last write against the newest backup, so run it right after `update-excel --date D`
(same `D`). Run later, after another write, it compares with the wrong backup. Without `data/jobs/D/ranking.json` it
fails with an error that names the missing file (exit 1).
