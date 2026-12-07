import json
from datetime import datetime, timezone
from pathlib import Path

from bot.sources.arbeitsagentur import CUT_MARK, DESCRIPTION_LIMIT, clean_url, to_job

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_to_job_with_details():
    job = to_job(load("ba_search_item.json"), load("ba_jobdetails.json"), NOW)
    assert job.job_id == "ba:12942-1641983-1-S"
    assert job.source == "arbeitsagentur"
    assert job.company == "Dirk Rossmann GmbH"
    assert job.title.startswith("Data Scientist")
    assert job.location == "Burgwedel"
    assert job.country == "Germany"
    assert job.url.endswith("/jobdetail/12942-1641983-1-S")
    assert job.description and len(job.description) > 1000
    assert job.description_source == "arbeitsagentur"
    assert job.language == "de"
    assert str(job.posted_at) == "2026-10-12"


def test_to_job_without_details():
    job = to_job(load("ba_search_item.json"), None, NOW)
    assert job.description is None
    assert job.description_source is None


def test_clean_url():
    assert clean_url("www.rossmann.de") == "https://www.rossmann.de"
    assert clean_url("http://www.arbeitsagentur.de") is None
    assert clean_url("") is None
    assert clean_url("https://jobs.example.com/x?a=1") == "https://jobs.example.com/x?a=1"


def test_to_job_marks_description_cut_off_by_api():
    detail = {**load("ba_jobdetails.json"), "stellenangebotsBeschreibung": "a" * DESCRIPTION_LIMIT}
    job = to_job(load("ba_search_item.json"), detail, NOW)
    assert job.description.endswith(CUT_MARK)
    assert len(job.description) == DESCRIPTION_LIMIT + len(CUT_MARK)
