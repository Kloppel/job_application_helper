# Owner profile – <Full Name>

Copy this file to `data/profile.md` and fill it in from your CV, certificates and publication list.
It is the **only** source of facts the ranking and writer agents may use about you: anything not written here will not
appear in a letter, and anything written here may. Be complete and precise (dates, grades, tools, results); never
write something you could not back up in an interview. Delete these instructions and all `<…>` placeholders.

## Contact (also hard-coded in `LaTeX_sample/brownletter.cls`)
- <City, Country> (preferred work location: <city / region; remote yes/no>)
- <email> · <phone>

## Languages
- <German>: <C2 / native>
- <English>: <C1>
- <other>: <A2>
(Keep in sync with `[languages] owner` in `config/search.toml`.)

## Education
- <MM/YYYY–MM/YYYY> <Degree, field>, <University>, grade <x.x>. Thesis: <title, methods, one-sentence result>.
- <…>

## Work experience
- <MM/YYYY–MM/YYYY> <Role>, <Employer>, <City>: <what you did, methods/tools, results, responsibility>.
- <…>

## Projects and publications
- <Project name>: <problem, method, your contribution, outcome>.
- <Publication: authors, title, journal, year>.

## Talks and awards
- <…>

## Skills
- Programming: <Python, SQL, …>
- Methods: <statistics, machine learning, simulation, …>
- Tools: <Git, LaTeX, cloud, …>

## Volunteering and leadership
- <…>

## Target roles
- <e.g. Data Science / ML, consulting, quantitative finance, research institutes, …>
- Seniority: <graduate / junior / mid>

## Not interested in / domain exclusions
(Roles whose actual work is in one of these domains are excluded by the ranking, `ranking_prompt.md` Step 1.7.)
- <e.g. semiconductor device physics, robotics R&D, sales, …>

## Documents in `resources/`
- Always attached (`[application] default_documents` in `config/settings.toml`): `CV.pdf`, `Degree_Certificate.pdf`,
  `Reference_Letter.pdf`.
- Add for research positions: `Publication_List.pdf`.
- Only if the posting asks for it: `<…>.pdf`.
- Never attach without asking me: `<…>.pdf` (also list its prefix in `[application] never_attach`).

## Gaps (be honest about these)
- <e.g. no professional experience with X; PhD not finished yet (expected MM/YYYY); …>
