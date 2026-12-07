import json
from datetime import datetime, timezone

import pytest

import bot.verification_log as vl
from bot.models import Job, save_jobs

NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)
REPORT = {
    "run_id": "2026-10-12_153134", "overall_status": "passed", "summary": "Two letters are ready.",
    "stages": [
        {"name": "login", "status": "passed", "attempts": 1, "details": "", "artifacts": ["shot.png"],
         "checks": [{"check": "logged in", "ok": True, "evidence": "status logged_in"},
                    {"check": "nav visible", "ok": False, "evidence": "nav_visible false"}]},
        {"name": "letters", "status": "failed", "attempts": 2, "details": "rank 2 failed", "artifacts": [],
         "checks": [{"check": "rank 2 letter", "ok": False, "evidence": "3 pages"}]},
        {"name": "excel", "status": "skipped", "attempts": 0, "details": "", "artifacts": [], "checks": []},
    ],
}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(vl, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(vl, "APPLICATIONS_DIR", tmp_path / "applications")
    folder = tmp_path / "jobs" / "2026-10-12"
    save_jobs(folder / "raw_jobs.json", [
        Job(job_id="li:1", source="linkedin_alert", url="https://x", title="Data Scientist", company="Acme GmbH",
            description="text", scraped_at=NOW)])
    (folder / "ranking.json").write_text(json.dumps({"date": "2026-10-12", "excluded": [], "notes": "", "top": [
        {"rank": 1, "job_id": "li:1", "score": 88, "company": "Acme GmbH", "title": "Data Scientist",
         "letter_language": "en", "language_requirements": [], "reasoning": "Fits.", "matching_points": ["x"],
         "gaps": []}]}))
    (tmp_path / "applications" / "2026-10-12" / "Acme_Data_Scientist").mkdir(parents=True)
    run = tmp_path / "run"
    run.mkdir()
    return tmp_path, run


def test_report_appended(env):
    tmp_path, run = env
    (run / "report.json").write_text(json.dumps(REPORT))
    ok, printed = vl.write(run, "2026-10-12")
    assert ok
    ok, _ = vl.write(run, "2026-10-12")
    log = (tmp_path / "jobs" / "2026-10-12" / "verification.log").read_text(encoding="utf-8")
    assert log.count("Run 2026-10-12_153134 — passed") == 2  # appended, not overwritten
    assert "[OK] logged in — status logged_in" in log and "[FAIL] rank 2 letter — 3 pages" in log
    assert "jobs collected: 1 (linkedin_alert 1)" in printed
    assert "Acme GmbH – Data Scientist (en) -> " in printed and "Acme_Data_Scientist" in printed
    assert "login: nav visible" in printed  # failed check in a passed stage = warning
    assert "letters (failed): rank 2 letter" in printed
    assert "skipped: excel" in printed and "Two letters are ready." in printed


def test_missing_and_invalid_report(env):
    tmp_path, run = env
    ok, printed = vl.write(run, "2026-10-12")
    assert not ok and "orchestrator crashed" in printed
    (run / "report.json").write_text(json.dumps({**REPORT, "overall_status": "great"}))
    ok, printed = vl.write(run, "2026-10-12")
    assert not ok and "invalid report" in printed
