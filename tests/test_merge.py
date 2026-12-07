from datetime import datetime, timezone

import pytest

import bot.config
import bot.sources.merge as merge_mod
from bot.models import Job, load_jobs, save_jobs

NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)


def job(job_id, title, company, description=None, source=None):
    return Job(job_id=job_id, source=source or ("arbeitsagentur" if job_id.startswith("ba:") else "linkedin_alert"),
               url=f"https://example.com/{job_id}", title=title, company=company, description=description,
               scraped_at=NOW)


@pytest.fixture
def jobs_root(tmp_path, monkeypatch):
    monkeypatch.setattr(bot.config, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(merge_mod, "JOBS_DIR", tmp_path)
    return tmp_path


def test_normalise_strips_gender_tags_and_legal_forms():
    assert merge_mod.normalise("Data Scientist (m/w/d)") == merge_mod.normalise("Data Scientist (f/m/d)")
    assert merge_mod.normalise("Dirk Rossmann GmbH") == "dirk rossmann"


def test_cross_source_duplicate_prefers_description(jobs_root):
    day = jobs_root / "2026-10-12"
    save_jobs(day / "ba_jobs.json", [job("ba:1", "Data Scientist (m/w/d)", "Acme GmbH", description="long text")])
    save_jobs(day / "alert_jobs.json", [job("li:9", "Data Scientist (f/m/d)", "Acme", None),
                                        job("li:8", "ML Engineer", "Other")])
    merged, summary = merge_mod.merge("2026-10-12", [])
    assert {j.job_id for j in merged} == {"ba:1", "li:8"}
    assert summary["duplicates"] == 1


def test_exclude_and_seen_before(jobs_root):
    save_jobs(jobs_root / "2026-10-11" / "raw_jobs.json", [job("li:8", "ML Engineer", "Other")])
    day = jobs_root / "2026-10-12"
    save_jobs(day / "alert_jobs.json", [job("li:8", "ML Engineer", "Other"), job("li:7", "Analyst", "Bad Corp AG")])
    merged, summary = merge_mod.merge("2026-10-12", ["Bad Corp"])
    assert [j.job_id for j in merged] == ["li:8"]
    assert merged[0].seen_before is True
    assert summary["excluded"] == 1


def test_rerun_keeps_enriched_description(jobs_root):
    day = jobs_root / "2026-10-12"
    save_jobs(day / "alert_jobs.json", [job("li:5", "Physicist", "Lab")])
    merged, _ = merge_mod.merge("2026-10-12", [])
    merged[0].description = "enriched text"
    merged[0].description_source = "linkedin_page"
    save_jobs(day / "raw_jobs.json", merged)
    again, _ = merge_mod.merge("2026-10-12", [])
    assert again[0].description == "enriched text"
    assert again[0].description_source == "linkedin_page"


def test_rerun_keeps_company_site_description(jobs_root):
    day = jobs_root / "2026-10-12"
    save_jobs(day / "alert_jobs.json", [job("li:6", "Data Scientist", "Acme")])
    merged, _ = merge_mod.merge("2026-10-12", [])
    merged[0].description = "text from the careers site"
    merged[0].description_source = "company_site"
    merged[0].description_url = merged[0].external_apply_url = "https://jobs.acme.example/42"
    save_jobs(day / "raw_jobs.json", merged)
    again, _ = merge_mod.merge("2026-10-12", [])
    assert again[0].description_source == "company_site"
    assert again[0].description_url == again[0].external_apply_url == "https://jobs.acme.example/42"


def test_read_ids(tmp_path):
    from bot.browser.linkedin_enrich import read_ids
    f = tmp_path / "ids.txt"
    f.write_text("# header\nli:123  fits ML profile\n456 # reason\n123\n\n", encoding="utf-8")
    assert read_ids(str(f)) == ["123", "456"]
