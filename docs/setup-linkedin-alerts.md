# LinkedIn job alerts (once)

The pipeline does not search LinkedIn. It reads the job-alert emails LinkedIn sends, so the alerts decide what
LinkedIn contributes.

1. Log in to LinkedIn, open *Jobs*, and search with your keyword string, e.g.
   `("data scientist" OR "machine learning" OR "AI engineer" OR scientist)`.
2. Set the location to one target country (e.g. `Germany`) and the filter *Date posted* to *Past 24 hours*.
3. Switch on *Set alert*, then in the alert settings choose **Daily** and **Email** (not only notifications).
4. Repeat for every country in `[region] countries` (DE, AT, CH, NL, BE, LU, DK, SE, NO, GB, IE): one alert per
   country.
5. Make sure the emails arrive from `jobalerts-noreply@linkedin.com` in the Gmail account of `gmail-auth`
   (`[linkedin_alerts] sender`). Don't let a filter archive them into a label the query can't reach; the query
   searches all mail of that sender.

Set the LinkedIn interface (and thus the emails) to English or German; the parser knows the English and German
wording of the noise lines. The alert's location is part of the email ("Ihre Jobbenachrichtigung für … in Schweden")
and gives the country of every job whose location names none ("Göteborg"), so keep the location a country.
After the first alert emails arrive, run `uv run collect-alerts` and compare `alert_jobs.json` with the emails.
