# Stage 5 – Excel suggestion list

`scripts/uv.sh run update-excel --date D` writes the ranked jobs of `data/jobs/D/ranking.json` into
`job_suggestions.xlsx` (repo root, git-ignored). The orchestrator runs it as stage `excel` after the letters.
`scripts/uv.sh run verify-excel --date D` re-checks the file without changing it.

## Sheets

| Sheet | Content |
|---|---|
| `Current` | today's ranked jobs, replaced on every run |
| `Archive` | every suggestion of every run; rows are only appended, never deleted or reordered. A rerun on the same day refreshes its own rows instead of adding them twice |

Columns: `date, rank, score, company, position, location, workplace_type, posted_at, linkedin_url, apply_url, deadline,
submission_format, application_folder, reasoning, status, notes, job_id, slot`.
`slot` says why a job is in the list: `top` (best 10), `rnd` (added for the R&D minimum) or `region` (added so every
region group has a job). `apply_url` is the most direct employer link known (see AGENTS.md Stage 5).

- Row key: `date` + `job_id`. Don't change these two cells.
- `application_folder` links to `applications/D/<Company>_<Position>/` (relative link, so the folder opens from Excel);
  "(no application folder)" if the letter for that job failed.
- `apply_url`, `deadline`, `submission_format` come from the `How to apply`, `Deadline` and `Format` lines of the
  folder's `requirements.md`; without a folder, `apply_url` is the posting's apply link.

## CSV copies

Every run also writes both sheets as plain CSV next to the workbook, for VS Code or any text editor:
`job_suggestions_current.csv` and `job_suggestions_archive.csv` (UTF-8, comma-separated, LF line endings,
`application_folder` as the relative folder path). They are read-only mirrors: they are overwritten on every run,
so edit `status`/`notes` in the `.xlsx` only.

## Owner columns

`status` (dropdown: `suggested / applied / rejected / interview / offer / skipped`) and `notes` are yours. Edit them in
either sheet. The pipeline never overwrites them; if you changed a row in `Current`, that value is copied into `Archive`
on the next run (before `Current` is replaced). Columns you add yourself are left alone.

Rows with `applied`, `interview`, `offer` or `rejected` are added to `data/applied.json` once
(`source_file: "job_suggestions.xlsx"`), so the ranking won't suggest the same job again.

## Backups and a locked file

- Before every write the previous file is copied to `logs/xlsx_backups/<timestamp>.xlsx`.
- If the file is open in Excel, the run writes `job_suggestions_<timestamp>.xlsx` instead and reports a warning. Close
  Excel; the next run merges that file (its new Archive rows and your status/notes) back into `job_suggestions.xlsx`
  and moves it to the backup folder.

## Checks (AGENTS.md §6)

After writing, `update-excel` checks: `Current` = the ranked jobs in rank order, Archive did not shrink and kept the
order of old rows, owner values unchanged, no duplicate Archive rows, valid statuses, every folder link points to an
existing folder. Output: `{ok, file, written_to, backup, current_rows, archive_before, archive_after, applied_added,
errors, warnings}`; exit code 1 if a check failed.
