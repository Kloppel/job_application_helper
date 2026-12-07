# Setup: LinkedIn job alerts (one-time)

The pipeline reads LinkedIn's daily job-alert emails instead of scraping LinkedIn search.
Create **one alert per country** with the same keyword string (11 alerts).

## Keyword string

Copy it exactly (the quotes and the capitalised `OR` matter; LinkedIn supports boolean search):

```
("data scientist" OR "machine learning" OR "research scientist" OR "research software engineer" OR "quantitative" OR "computational" OR physicist OR "IT Consulting" OR "Berater" OR "drug discovery" OR "molecular modelling" OR "molecular modeling" OR bioinformatics OR "R&D scientist")
```

The same string is in `config/search.toml` (`[linkedin_alerts] keywords`). If you change it there, update the alerts too.
**2026-10-13:** the R&D terms (`"drug discovery"` … `"R&D scientist"`) were added for the R&D slots of the ranking;
edit the 11 existing alerts and paste the new string.

## Countries

Germany · Austria · Switzerland · Netherlands · Belgium · Luxembourg · Denmark · Sweden · Norway · United Kingdom · Ireland

## Steps (repeat for each country)

1. Open <https://www.linkedin.com/jobs/> (personal Chrome or the bot Chrome; it's the same account).
2. Paste the keyword string into the search box and enter the country as the location (pick the country entry
   from the drop-down, not a city). Search.
3. Optional filters: *Experience level* (e.g. Entry level, Associate, Mid-Senior level). Leave *Date posted*
   alone; alerts only send new jobs anyway.
4. Switch on **"Set alert"** / **"Job alert"** at the top of the result list.
5. In the alert settings that appear (or later under *Jobs → Job alerts / Preferences → Job alerts*):
   - **Frequency: Daily**
   - **Notify via: Email** (the app notification is optional)

## Check the email settings once

*Me → Settings & Privacy → Communications (Notifications) → Email → Job seeking → Job alerts*: must be **on**.
The emails come from `jobalerts-noreply@linkedin.com` to the Gmail address of your LinkedIn account.

In Gmail, do not create filters that **delete** these emails (archiving or labels are fine; the pipeline finds
them in every folder, including the *Promotions* / *Updates* tabs).

## Notes

- The first emails arrive within about a day. Countries with few matching jobs may not send one every day.
- LinkedIn limits the number of saved alerts (about 20 at the time of writing), so 11 fits.
- If an alert is too broad or too narrow, edit it on LinkedIn and in `config/search.toml`.
