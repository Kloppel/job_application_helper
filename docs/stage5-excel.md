# Stage 5 – Excel suggestion list

`uv run update-excel --date D` writes `job_suggestions.xlsx`; `uv run verify-excel --date D` checks it.
Code: `src/bot/core/_excel.py`.

## Sheets and columns

- `Current`: the ranked jobs of `data/jobs/D/ranking.json`, rewritten on every run.
- `Archive`: every suggestion of every run. Rows are only added or refreshed, never deleted or reordered.
- Columns (derived from `SuggestionRow`): `date, rank, score, company, position, location, workplace_type,
  posted_at, linkedin_url, apply_url, deadline, submission_format, application_folder, reasoning, status, notes,
  job_id, slot`. Row key: `date` + `job_id`.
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

## Files

- Before a rewrite: copy to `logs/xlsx_backups/<timestamp>.xlsx`.
- File open in Excel (`~$job_suggestions.xlsx` exists, or the save fails): write `job_suggestions_<timestamp>.xlsx`
  and warn. The next run merges every such file (newest wins) and moves it to `logs/xlsx_backups/`.
- Every run also writes `job_suggestions_current.csv` and `job_suggestions_archive.csv` (read-only mirrors, UTF-8,
  LF line endings, same columns as the sheets).

## `verify-excel`

Checks the newest workbook (main file or fallback): `Current` holds exactly the ranked jobs of `D`, each in
`Archive`; a folder link must point to an existing folder (a row without a folder is a warning); compared with the newest backup, `Archive` lost no row and the owner
columns are as the merge rule says. Limit: a fallback file merged in the same run can make the owner-column check
report a change that is in fact the newer value.
