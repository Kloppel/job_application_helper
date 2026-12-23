# LinkedIn job alerts (once)

The pipeline does not search LinkedIn. It reads the job-alert emails LinkedIn sends, so the alerts decide what
LinkedIn contributes.

1. Log in to LinkedIn, open *Jobs*, and search with your keyword string, e.g.
   `("data scientist" OR "machine learning" OR "AI engineer" OR scientist)`.
2. Set the filter *Date posted* to *Past 24 hours*.
3. Switch on *Set alert*, then in the alert settings choose **Daily** and **Email** (not only notifications).
4. Do steps 1–3 twice, for exactly these two alerts, matching `[location]` in `config/search.toml` (Berlin,
   50 km, or full remote; no job abroad):
   - **Berlin area:** location `Berlin, Berlin, Germany` (pick it from the drop-down, so the country is part of
     the alert name), distance filter *50 km* (`[location] radius_km`).
   - **Germany remote:** location `Germany`, filter *Remote* (On-site/Remote → Remote).
   Delete every other alert (one per foreign country, as set up before 2026-12-23): `merge-jobs` drops their jobs
   anyway (`[region] countries = ["DE"]`).
5. Make sure the emails arrive from `jobalerts-noreply@linkedin.com` in the Gmail account of `gmail-auth`
   (`[linkedin_alerts] sender`). Don't let a filter archive them into a label the query can't reach; the query
   searches all mail of that sender.

Set the LinkedIn interface (and thus the emails) to English or German; the parser knows the English and German
wording of the noise lines. The alert's location is part of the email ("Ihre Jobbenachrichtigung für … in Schweden")
and gives the country of every job whose location names none ("Mitte"), so keep the country in the alert's
location. A job without a country fails the location rule of Stage 3 (`verify-ranking`: country not in `[region]
countries`). After the first alert emails arrive, run `uv run collect-alerts` and check in `alert_jobs.json` that
the jobs of both alerts have `country: "DE"`.
