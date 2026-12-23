# Stage 2 – Job collection

LinkedIn search is not scraped (User Agreement §8.2). Postings come from two sources, are merged, and only a short list
is enriched in the browser. Tool interfaces: `docs/tools.md`.

| Step | Tool | Output |
|---|---|---|
| 2a | `uv run collect-ba --date D [--days N]` | `data/jobs/D/ba_jobs.json` |
| 2b | `uv run collect-alerts --date D [--days N]` | `data/jobs/D/alert_jobs.json` |
| 2c | `uv run merge-jobs --date D [--days N]` | `data/jobs/D/raw_jobs.json` |
| 2d–2g | orchestrator, `linkedin-enrich`, `company-enrich` | descriptions in `raw_jobs.json` |
| check | `uv run verify-scrape --date D [--days N] [--since RUN_ID] [--ids-file F] [--enrich-summary F…] [--company-urls F]` | `CheckReport` + `counts` |

## 2a Arbeitsagentur (`src/bot/sources/_arbeitsagentur.py`)

- Search: `GET https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs` with header
  `X-API-Key: jobboerse-jobsuche` (the public key of the Arbeitsagentur web app,
  https://github.com/bundesAPI/jobsuche-api), `veroeffentlichtseit=N` (days), `angebotsart=1` (jobs), `page`/`size`
  up to `max_pages` × `page_size` results; result list `ergebnisliste`, total `maxErgebnisse`. `/pc/v4/jobs` is
  switched off (403). Retries via `urllib3.Retry`.
- Three searches per `[arbeitsagentur] queries` term: around `[location]` (`wo = place`, `umkreis = radius_km`);
  nationwide, of which only postings with `homeofficemoeglich: true` are kept; and nationwide for `<term> remote`,
  all kept (remote postings without the flag: "AI Engineer remote" gave 28, 16 of them unflagged, 2026-12-23).
  The ranking agent decides whether a posting outside the radius is full remote. Deduplicated by `referenznummer`. Checked live on
  2026-12-23: `wo=Berlin&umkreis=50` gives only Berlin postings (6 of 58 "Data Scientist", 7 days);
  `arbeitszeit=ho` (documented as Heim-/Telearbeit) gives 0 postings for every query, `ho` is gone from the
  `arbeitszeit` facet; the `homeoffice` parameter exists but rejects every value tried (`true`, `1`, `ja`,
  `nv_true`, …: 400 "Wert ungültig"). Hence the `homeofficemoeglich` flag of the search result (8 of 58).
- Description: `GET …/pc/v4/jobdetails/<base64(referenznummer)>`, field `stellenangebotsBeschreibung`, at most
  N × `max_details_per_run` requests, `request_delay_s` apart (`[arbeitsagentur]`). A job without a description is
  kept with `unresolved_reason`. The API cuts descriptions at 10,000 characters; such a description ends in ` […]`.
- Mapping: `job_id = ba:<referenznummer>`, `title = stellenangebotsTitel`, `company = firma`, `location` = all
  `stellenlokationen[].adresse.ort` (joined with "; "), `country` from `adresse.land` (e.g. `DEUTSCHLAND`),
  `posted_at = veroeffentlichungszeitraum.von`, `external_apply_url = externeURL` (a homepage without scheme gets
  `https://`; free text and links to arbeitsagentur.de are dropped),
  `url` = the public page `https://www.arbeitsagentur.de/jobsuche/jobdetail/<referenznummer>`.
- Verified live on 2026-12-07 (search, paging, `veroeffentlichtseit` 1 vs 7 days, jobdetails for an own and an
  external posting).

## 2b LinkedIn alert emails (`src/bot/sources/_gmail_alerts.py`)

- Gmail API, read-only scope, one-time login with `uv run gmail-auth` (`docs/setup-gmail-api.md`).
- Query: `from:<[linkedin_alerts] sender> after:<D - (lookback_hours + 24 · (N - 1)) h>` (`lookback_hours` = 26: one
  day plus 2 h overlap). The text/plain part of each email is split at every
  `linkedin.com/(comm/)jobs/view/<id>` link; the last three meaningful lines before a link are title, company and
  location (or title and `company · location`). Lines like "actively hiring", "3 connections", "3 ehemalige
  Kolleg:innen", "Dieses Unternehmen ist aktiv auf Personalsuche." are dropped. A suffix `(Remote)`/`(Hybrid)`/
  `(On-site)` on the location or title sets `workplace_type` and is removed.
- URLs are rebuilt as `https://www.linkedin.com/jobs/view/<id>/`: the email links carry one-time login tokens.
- `alert_name` from the body ("Ihre Jobbenachrichtigung für Physiker in Berlin", "Your job alert for … in Sweden",
  also the confirmation of a new alert). `country` from the location, else from the alert name ("… in Schweden"),
  else `default_country` (LinkedIn leaves the owner's own country out: "Berlin").
- Below "Neue Jobs aus Ihren anderen Benachrichtigungen" the email lists jobs of the owner's other alerts under HTML
  headings with the truncated alert name: that heading is their `alert_name`, and without a country in the location
  their `country` stays `null` (their alert is unknown), unless the alert name names it. A job without a country
  fails the location rule of Stage 3, so every alert's location names the country (`docs/setup-linkedin-alerts.md`).
- `posted_at` = the email's receive date.
- Tested against real German alert emails (`tests/fixtures/linkedin_alert_*.txt`); the English variant is synthetic.

## 2c Merge (`src/bot/sources/_merge.py`)

- Duplicates: same `job_id`, or same company + title after normalising (ASCII, case, legal forms like GmbH/AG/Ltd,
  gender tags like `(m/w/d)`). The entry with a description wins, then the one with a known country; on a tie the
  earlier one stays (also against an entry already in `raw_jobs.json`).
- Drops `[filters] exclude_companies` (normalised substring match), postings older than N + 1 days, and jobs with a
  known country outside `[region] countries` (`outside_region` in the summary; unknown country is kept, but fails
  the location rule of Stage 3).
- `seen_before`: the job (by `job_id` or normalised key) is in an earlier day's `raw_jobs.json`.
- Re-running keeps every job already in `raw_jobs.json`, including enrichment (description, `listed_at`,
  `is_closed`, …), unless a new duplicate wins by the rule above; new jobs are added.

## 2d–2g Enrichment (`src/bot/browser/_linkedin_enrich.py`, `src/bot/browser/_company_enrich.py`)

- `linkedin-enrich`: cap `[enrich] max_jobs` (15), `max_jobs_multi_day` (30) with `--days N` > 1. Jobs that already
  have a description are skipped (a rerun does not open them again). The "… see more" button of the about box is
  expanded; the description starts after "About the job" / "Info zur Stelle" / "Details zum Jobangebot" and loses the
  heading and the "… mehr" label. `closed` and `listed_at` come only from the top card (the text above that heading),
  never from the similar-jobs block. On a checkpoint the tool stops and leaves the tab open for the owner.
- `company-enrich`: reads `company_urls.txt` (`<job_id>  <url or ->  <note>`, first line per job wins), serializes
  each page including open shadow roots (`getHTML`), follows a meta-refresh redirect page (e.g. Broadbean) once, and
  pauses `[company_enrich] delay_s` (3–8 s) before each page. A page is rejected if it is an application form (form
  labels such as first name/resume/continue and no tasks/profile section; `is_application_form`), an expired posting
  ("nicht mehr verfügbar"), shorter than `min_description` (200) or if less than
  `title_match` (0.5) of the job title's words are in the JSON-LD title, `<h1>` or page title (gender tags dropped,
  `Spezialist*in` = `SpezialistIn`). `clean_description` starts the text at the job title (first 25 %), cuts it at
  the first trailer heading (FAQ, Bewerbungstipps, Ähnliche Jobs, Datenschutz after the first 40 %), drops button
  lines and duplicate lines, keeps the contact block, and keeps the original text if it would cut more than half.
  Tracking parameters (`utm_*`, `etd`, `clickuid`, `feedId`, `piq_uuid`, `vendor`, …) are stripped from stored URLs.
- Link log `data/jobs/D/links.jsonl`: one line per page, `{ts, tool, kind, job_id, url, final_url, result, reason}`,
  `kind` = `linkedin_view` (`result` ok/blocked/error), `linkedin_button` (`result` link/click) or `employer_page`
  (`result` ok, or rejected with the rejection `reason`).
- The `company-enrich` summary reports `linkedin_fallback_jobs` and `linkedin_page_views`; `verify-scrape
  --company-summary` checks views ≤ fallback jobs and views = its `linkedin_view` lines in `links.jsonl`.

## Check (`src/bot/core/_verify_jobs.py`)

Errors: missing/invalid `raw_jobs.json`, duplicate `job_id`, `posted_at` more than N + 1 days old or after D, empty
title/company, `company_site`/`job_board` description without `description_url`, a preselected job (`--ids-file`)
missing or with neither description nor `unresolved_reason`.
Warnings: 0 postings, more than 500 per day, description shorter than 300 characters or ending in "…"/"see more",
`company_site`/`job_board` description naming neither title nor company.
