import json
from datetime import date, datetime, timezone

import pytest

import bot.verify_jobs as vj
from bot.models import Job, save_jobs

NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)
TEXT = "Tasks and requirements. " * 20


def job(job_id, **kw):
    base = dict(job_id=job_id, source="linkedin_alert" if job_id.startswith("li:") else "arbeitsagentur",
                url="https://x", title="Data Scientist", company="Acme", posted_at=date(2026, 10, 12),
                description=TEXT, scraped_at=NOW)
    return Job(**{**base, **kw})


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(vj, "JOBS_DIR", tmp_path / "jobs")
    return tmp_path


def write(env, jobs, links=(), files=None):
    folder = env / "jobs" / "2026-10-12"
    save_jobs(folder / "raw_jobs.json", jobs)
    (folder / "links.jsonl").write_text("".join(json.dumps(l) + "\n" for l in links))
    paths = {}
    for name, content in (files or {}).items():
        path = env / name
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        paths[name] = str(path)
    return paths


def view(job_id, ts="2026-10-12T12:00:00+00:00"):
    return {"ts": ts, "kind": "linkedin_view", "job_id": job_id, "result": "ok"}


def test_ok_with_run_files(env):
    p = write(env, [job("ba:1"), job("li:1"), job("li:2", description=None), job("li:3", description_source="job_board")],
              links=[view("li:1", "2026-10-11T12:00:00+00:00"),  # earlier run: not counted
                     view("li:1"), view("li:2"),
                     {"ts": "2026-10-12T12:05:00+00:00", "kind": "employer_page", "job_id": "li:3", "result": "ok"}],
              files={"ids.txt": "li:1  fits\nli:2  fits\nli:3  fits\n",
                     "enrich.out": {"page_views": 2},
                     "urls.txt": "li:2  -  nothing found\nli:3  https://board.example/3  job board: no official posting found\n",
                     "company.out": {"enriched": [{"job_id": "li:3", "via": "search", "job_board": True}],
                                     "unresolved": [{"job_id": "li:2", "reason": "no_url"}],
                                     "linkedin_fallback_jobs": 0, "linkedin_page_views": 0}})
    result = vj.verify("2026-10-12", "2026-10-12T11:30:00+00:00", p["ids.txt"], p["enrich.out"], p["urls.txt"],
                       p["company.out"])
    assert result["ok"], result
    assert any("li:2" in w and "unresolved" in w for w in result["warnings"])
    assert result["counts"]["linkedin_views"]["links_log"] == 2


def test_errors(env):
    p = write(env, [job("ba:1", posted_at=date(2026, 10, 1)), job("ba:2", description=None),
                    job("li:1", description=None), job("li:2", description_source="job_board")],
              links=[view("li:1")],
              files={"ids.txt": "li:1\n", "enrich.out": {"page_views": 16},
                     "urls.txt": "li:2  https://board.example/2  official\n",
                     "company.out": {"enriched": [{"job_id": "li:2", "via": "search", "job_board": True}],
                                     "unresolved": [], "linkedin_fallback_jobs": 0, "linkedin_page_views": 1}})
    errors = " | ".join(vj.verify("2026-10-12", "2026-10-12_000000", p["ids.txt"], p["enrich.out"], p["urls.txt"],
                                  p["company.out"])["errors"])
    for expected in ("posted more than 2 days", "1/2 Arbeitsagentur jobs without description",
                     "li:1 has no description", "does not say that no official posting", "opened 16 postings",
                     "1 LinkedIn views for 0 fallback", "linkedin_view lines", "no employer_page line"):
        assert expected in errors, expected


def test_duplicates_and_plausibility(env):
    save_jobs(env / "jobs" / "2026-10-11" / "raw_jobs.json", [job("ba:9")])
    write(env, [job("ba:1"), job("ba:1")] + [job(f"ba:{i}") for i in range(10, 70)])
    result = vj.verify("2026-10-12")
    assert any("duplicate job_id" in e for e in result["errors"])
    assert any("previous day had 1" in w for w in result["warnings"])
    assert any("no jobs from linkedin_alert" in w for w in result["warnings"])


def test_ba_description_at_api_limit_is_a_warning(env):
    write(env, [job("ba:1", description="x" * vj.DESCRIPTION_LIMIT + " […]")])
    result = vj.verify("2026-10-12")
    assert result["ok"], result
    assert any("ba:1" in w and "cut off by the API" in w for w in result["warnings"])


def test_enrich_summaries_of_first_attempt_and_retry_are_added_up(env):
    p = write(env, [job("li:1"), job("li:2"), job("li:3")],
              links=[view("li:1"), view("li:2"), view("li:3")],
              files={"enrich.out": {"page_views": 2, "status": "error"}, "enrich_retry.out": {"page_views": 1}})
    since = "2026-10-12T11:30:00+00:00"
    assert not vj.verify("2026-10-12", since, enrich_summary=p["enrich.out"])["ok"]
    result = vj.verify("2026-10-12", since, enrich_summary=[p["enrich.out"], p["enrich_retry.out"]])
    assert result["ok"], result
    assert result["counts"]["linkedin_views"]["linkedin_enrich"] == 3


def test_multi_day_lookback(env):
    # A week-long run (orchestrate.sh --days 7): older posted_at and more LinkedIn views are allowed.
    p = write(env, [job("ba:1", posted_at=date(2026, 10, 6)), job("li:1")],
              files={"enrich.out": {"page_views": 25}})
    daily = vj.verify("2026-10-12", enrich_summary=p["enrich.out"])
    assert any("posted more than 2 days" in e for e in daily["errors"])
    assert any("opened 25 postings (max 15)" in e for e in daily["errors"])
    week = vj.verify("2026-10-12", enrich_summary=p["enrich.out"], days=7)
    assert not any("posted more than" in e or "opened" in e for e in week["errors"]), week


def test_application_form_description_is_an_error(env):
    form = ("Personal data\nFirst name\nLast name\nEmail address/login\nDate of birth\nResume\nUpload\n"
            "Please confirm\nContinue\nCancel\n") * 3
    write(env, [job("ba:1"), job("li:1", description=form, description_source="company_site",
                                  description_url="https://ats.example.com/Vacancies/1/Application/New/2")])
    result = vj.verify("2026-10-12")
    assert any("application form" in e and "li:1" in e for e in result["errors"]), result
