from datetime import datetime, timezone
from pathlib import Path

from bot.config import enrich_cap
from bot.sources.gmail_alerts import (guess_country, jobs_from_email, lookback_hours, parse_alert_name, parse_text,
                                      workplace_of)

# Real LinkedIn alert email (text part), redacted: query parameters and the owner's name removed.
REAL_DE = (Path(__file__).parent / "fixtures" / "linkedin_alert_de.txt").read_text(encoding="utf-8")
NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)

# Synthetic English variant, modelled on the German layout (no real English alert available yet).
SYNTHETIC_EN = """Your job alert for data scientist in Sweden
New jobs match your preferences.

Data Scientist (Hybrid)
Example AB
Stockholm, Stockholm County, Sweden (Hybrid)

3 connections
View job: https://www.linkedin.com/comm/jobs/view/1111111111/?trackingId=x&otpToken=secret

---------------------------------------------------------

ML Engineer
Other AB
Gothenburg, Sweden

Actively recruiting
View job: https://www.linkedin.com/comm/jobs/view/2222222222/?otpToken=secret

---------------------------------------------------------
See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search-results/
"""


def test_parse_real_german_alert():
    jobs = parse_text(REAL_DE)
    assert len(jobs) == 6
    first = jobs["4472611379"]
    assert first["title"] == "Mathematiker/ Physiker/ Wirtschaftswissenschaftler (m/w/d) – Modellentwicklung & Data Science"
    assert first["company"] == "Sparkassen Rating und Risikosysteme"
    assert first["location"] == "Berlin"
    # No noise line ("ehemalige Kolleg:innen", "aktiv auf Personalsuche") ends up in a field.
    for info in jobs.values():
        for value in info.values():
            assert value is None or not any(w in value for w in ("Kolleg", "Personalsuche", "bewerben", "http"))


def test_alert_name():
    assert parse_alert_name(REAL_DE) == "Physiker in Berlin"
    assert parse_alert_name(SYNTHETIC_EN) == "data scientist in Sweden"
    assert parse_alert_name("Something else\n") is None


def test_jobs_from_real_email():
    jobs = jobs_from_email(REAL_DE, "subject", NOW, NOW, default_country="Germany")
    assert len(jobs) == 6
    job = next(j for j in jobs if j.job_id == "li:4472611379")
    assert job.url == "https://www.linkedin.com/jobs/view/4472611379/"
    assert job.country == "Germany"  # "Berlin" alone -> default country
    assert job.alert_name == "Physiker in Berlin"
    assert job.source == "linkedin_alert"
    assert str(job.posted_at) == "2026-10-12"


def test_english_variant_and_tokens_dropped():
    jobs = {j.job_id: j for j in jobs_from_email(SYNTHETIC_EN, "s", NOW, NOW, default_country="Germany")}
    assert set(jobs) == {"li:1111111111", "li:2222222222"}
    first = jobs["li:1111111111"]
    assert first.title == "Data Scientist"
    assert first.company == "Example AB"
    assert first.location == "Stockholm, Stockholm County, Sweden"
    assert first.country == "Sweden"
    assert first.workplace_type == "hybrid"
    assert all("otpToken" not in j.url and "?" not in j.url for j in jobs.values())


def test_helpers():
    assert guess_country("Zürich, Schweiz") == "Switzerland"
    assert guess_country("Dublin, County Dublin, Ireland") == "Ireland"
    assert guess_country("Berlin") is None
    assert workplace_of("Berlin (Remote)") == "remote"
    assert workplace_of("Berlin (On-site)") == "onsite"
    assert workplace_of("Berlin") == "unknown"


# Synthetic German-UI alert for a country (the owner's new alerts look like this; no real one received yet).
SYNTHETIC_DE_COUNTRY = """Ihre Jobbenachrichtigung für ("data scientist" OR "machine learning" OR physicist) in Schweden
Neue Jobs entsprechen Ihren Einstellungen.

Data Scientist
Example AB
Stockholm, Stockholm, Schweden (Hybrid)

Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/3333333333/?otpToken=secret

---------------------------------------------------------

ML Engineer
Other AB
Göteborg

Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4444444444/?otpToken=secret

---------------------------------------------------------
"""


def test_german_country_names():
    assert guess_country("Stockholm, Stockholm, Schweden") == "Sweden"
    assert guess_country("Amsterdam, Nordholland, Niederlande") == "Netherlands"
    assert guess_country("Kopenhagen, Dänemark") == "Denmark"
    assert guess_country("Oslo, Norwegen") == "Norway"
    assert guess_country("London, England, Vereinigtes Königreich") == "United Kingdom"
    assert guess_country("Belfast, Nordirland, Vereinigtes Königreich") == "United Kingdom"
    assert guess_country("Dublin, Irland") == "Ireland"
    assert guess_country("Brüssel, Belgien") == "Belgium"


def test_alert_country_beats_default():
    jobs = {j.job_id: j for j in jobs_from_email(SYNTHETIC_DE_COUNTRY, "s", NOW, NOW, default_country="Germany")}
    assert jobs["li:3333333333"].country == "Sweden"
    assert jobs["li:3333333333"].workplace_type == "hybrid"
    assert jobs["li:4444444444"].country == "Sweden"  # "Göteborg" alone -> alert's country, not Germany
    assert jobs["li:4444444444"].alert_name.endswith("in Schweden")


CONFIRMATION = """Alex: Ihre Jobbenachrichtigung für ("data Scientist" OR physicist) in Belgien wurde erstellt
Ihre Jobbenachrichtigung wurde erstellt: ("data Scientist" OR physicist) in Belgien.
Wir benachrichtigen Sie bei neuen Jobangeboten, die zu Ihren Suchkriterien passen.

Data Scientist - McKinsey Transformation
McKinsey & Company
Brüssel, Region Brüssel, Belgien

Dieses Unternehmen ist aktiv auf Personalsuche.
Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4468238899/?trackingId=x

---------------------------------------------------------

Data Scientist - GenAI
Artefact
Region Brüssel, Belgien
Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4371482652/?trackingId=y
"""


def test_alert_confirmation_email_header_is_not_a_job():
    jobs = parse_text(CONFIRMATION)
    assert jobs["4468238899"] == {"title": "Data Scientist - McKinsey Transformation", "company": "McKinsey & Company",
                                  "location": "Brüssel, Region Brüssel, Belgien"}
    assert jobs["4371482652"]["company"] == "Artefact"
    assert parse_alert_name(CONFIRMATION) == '("data Scientist" OR physicist) in Belgien'


# Real alert email (2026-10-14, redacted) with the 'Neue Jobs aus Ihren anderen Benachrichtigungen' section:
# jobs of other alerts (Ireland, Netherlands) under HTML headings with the truncated alert name.
OTHER_ALERTS_DE = (Path(__file__).parent / "fixtures" / "linkedin_alert_other_alerts_de.txt").read_text(encoding="utf-8")


def test_other_alerts_section_is_not_misparsed():
    jobs = {j.job_id: j for j in jobs_from_email(OTHER_ALERTS_DE, "s", NOW, NOW, default_country="Germany")}
    assert len(jobs) == 10
    for job in jobs.values():
        assert "<" not in job.title and "<" not in job.company and "<" not in (job.location or "")
        assert "Benachrichtigungen" not in job.title
    own = [j for j in jobs.values() if j.alert_name.endswith("in Dänemark")]
    assert len(own) == 6 and all(j.country == "Denmark" for j in own)
    other = {j.title: j for j in jobs.values() if j not in own}
    assert set(other) == {"Data Scientist", "Senior Data Scientist", "Machine learning Engineer",
                          "Senior Data Science Consultant"}
    ml = other["Machine learning Engineer"]
    assert (ml.company, ml.location) == ("Sia", "Rotterdam")
    # Their alert is unknown, so neither the email's country nor default_country may be used.
    assert all(j.country is None for j in other.values())
    assert all(j.alert_name.startswith('("data scientist"') for j in other.values())


def test_lookback_hours():
    assert lookback_hours(26) == 26
    assert lookback_hours(26, 1) == 26
    assert lookback_hours(26, 7) == 170  # 7 days plus the 2 h overlap


def test_enrich_cap():
    cfg = {"linkedin_enrich": {"max_jobs": 15, "max_jobs_multi_day": 30}}
    assert enrich_cap(cfg) == 15 and enrich_cap(cfg, 1) == 15 and enrich_cap(cfg, 7) == 30
    assert enrich_cap({"linkedin_enrich": {"max_jobs": 15}}, 7) == 15
