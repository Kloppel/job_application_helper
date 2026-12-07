import json
import os
from datetime import date, datetime, timezone

import pytest
from openpyxl import load_workbook

import bot.excel as excel
from bot.applications import folder_name
from bot.models import Job, save_jobs

NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)
REQUIREMENTS = """# Acme GmbH – Job 1
- Posting: https://example.org/1 (description from: same URL)
- How to apply: employer portal https://jobs.acme.example/apply/1).
- Format: separate PDFs; size limit: 10 MB
- Language of the application: en
- Deadline: 2026-11-01
"""


def job(i: int) -> Job:
    return Job(job_id=f"li:{i}", source="linkedin_alert", url=f"https://www.linkedin.com/jobs/view/{i}/",
               title=f"Job {i}", company="Acme GmbH", location="Berlin", posted_at=date(2026, 10, 12),
               external_apply_url=f"https://acme.example/{i}", description="text", scraped_at=NOW)


def entry(rank: int, i: int) -> dict:
    return {"rank": rank, "job_id": f"li:{i}", "score": 90 - rank, "company": "Acme GmbH", "title": f"Job {i}",
            "letter_language": "en", "language_requirements": [], "reasoning": f"Fits {i}.",
            "matching_points": ["PyTorch"], "gaps": []}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(excel, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(excel, "APPLICATIONS_DIR", tmp_path / "applications")
    monkeypatch.setattr(excel, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(excel, "APPLIED_FILE", tmp_path / "applied.json")
    (tmp_path / "applied.json").write_text("[]")
    return tmp_path


def day(env, d: str, ids: list[int], folders: tuple[int, ...] = ()) -> None:
    save_jobs(env / "jobs" / d / "raw_jobs.json", [job(i) for i in ids])
    (env / "jobs" / d / "ranking.json").write_text(json.dumps(
        {"date": d, "top": [entry(r + 1, i) for r, i in enumerate(ids)], "excluded": [], "notes": ""}))
    for i in folders:
        folder = env / "applications" / d / folder_name("Acme GmbH", f"Job {i}")
        folder.mkdir(parents=True)
        (folder / "requirements.md").write_text(REQUIREMENTS, encoding="utf-8")


def rows(path, sheet):
    return excel.read_rows(load_workbook(path)[sheet])


def set_owner(path, sheet, job_id, **values):
    wb = load_workbook(path)
    ws = wb[sheet]
    cols = excel.header(ws)
    for r in excel.read_rows(ws):
        if r["job_id"] == job_id:
            for c, v in values.items():
                ws.cell(r["_row"], cols[c]).value = v
    wb.save(path)


def test_requirements_fields(env):
    day(env, "2026-10-12", [1], folders=(1,))
    folder = env / "applications" / "2026-10-12" / folder_name("Acme GmbH", "Job 1")
    assert excel.requirements_fields(folder) == {
        "deadline": "2026-11-01", "submission_format": "separate PDFs; size limit: 10 MB",
        "apply_url": "https://jobs.acme.example/apply/1"}
    assert excel.requirements_fields(None)["deadline"] == ""


def test_first_write_and_rerun(env):
    path = env / "job_suggestions.xlsx"
    day(env, "2026-10-12", [1, 2], folders=(1,))
    result = excel.update("2026-10-12", path)
    assert result["ok"], result
    assert result["backup"] is None and result["archive_after"] == 2
    wb = load_workbook(path)
    assert wb.sheetnames == ["Current", "Archive"]
    current = excel.read_rows(wb["Current"])
    assert [r["job_id"] for r in current] == ["li:1", "li:2"]
    assert current[0]["deadline"] == "2026-11-01" and current[0]["apply_url"] == "https://jobs.acme.example/apply/1"
    assert current[1]["apply_url"] == "https://acme.example/2"
    assert current[0]["status"] == "suggested"
    assert any("no application folder" in w for w in result["warnings"])

    set_owner(path, "Current", "li:1", status="applied", notes="sent via portal")
    set_owner(path, "Archive", "li:2", notes="ask about remote")
    result = excel.update("2026-10-12", path)
    assert result["ok"], result
    assert result["archive_before"] == result["archive_after"] == 2  # rerun does not duplicate
    assert result["backup"] and os.path.exists(result["backup"])
    for sheet in ("Current", "Archive"):
        by_id = {r["job_id"]: r for r in rows(path, sheet)}
        assert by_id["li:1"]["status"] == "applied" and by_id["li:1"]["notes"] == "sent via portal"
        assert by_id["li:2"]["notes"] == "ask about remote"
    assert result["applied_added"] == [{"company": "Acme GmbH", "position": "Job 1", "date": "2026-10-12",
                                        "source_file": "job_suggestions.xlsx", "status": "applied"}]
    excel.update("2026-10-12", path)
    assert len(json.loads((env / "applied.json").read_text())) == 1  # added only once
    assert b"\r" not in (env / "applied.json").read_bytes()  # LF, like the committed file


def test_next_day_appends(env):
    path = env / "job_suggestions.xlsx"
    day(env, "2026-10-12", [1, 2])
    excel.update("2026-10-12", path)
    set_owner(path, "Current", "li:2", status="skipped")  # set in Current, then Current is replaced
    day(env, "2026-10-13", [3])
    result = excel.update("2026-10-13", path)
    assert result["ok"], result
    assert [r["job_id"] for r in rows(path, "Current")] == ["li:3"]
    archive = rows(path, "Archive")
    assert [(r["date"], r["job_id"]) for r in archive] == [
        ("2026-10-12", "li:1"), ("2026-10-12", "li:2"), ("2026-10-13", "li:3")]
    assert archive[1]["status"] == "skipped"


def test_locked_file_and_merge_back(env, monkeypatch):
    path = env / "job_suggestions.xlsx"
    day(env, "2026-10-12", [1])
    excel.update("2026-10-12", path)

    real_replace = os.replace

    def locked(src, dst):
        if os.fspath(dst) == os.fspath(path):
            raise PermissionError("in use")
        real_replace(src, dst)

    monkeypatch.setattr(excel.os, "replace", locked)
    day(env, "2026-10-13", [2])
    result = excel.update("2026-10-13", path)
    assert result["ok"], result
    assert result["written_to"] != str(path) and any("locked" in w for w in result["warnings"])
    fallback = excel.fallback_files(path)
    assert len(fallback) == 1
    set_owner(fallback[0], "Archive", "li:2", status="applied")

    monkeypatch.setattr(excel.os, "replace", real_replace)
    day(env, "2026-10-14", [3])
    result = excel.update("2026-10-14", path)
    assert result["ok"], result
    archive = rows(path, "Archive")
    assert [r["job_id"] for r in archive] == ["li:1", "li:2", "li:3"]
    assert archive[1]["status"] == "applied"
    assert excel.fallback_files(path) == []  # moved to the backup folder


def test_verify_detects_problems(env):
    path = env / "job_suggestions.xlsx"
    day(env, "2026-10-12", [1, 2], folders=(1,))
    excel.update("2026-10-12", path)
    before = excel.snapshot(path)
    wb = load_workbook(path)
    wb["Archive"].delete_rows(2)
    wb["Current"].delete_rows(3)
    wb.save(path)
    errors = " ".join(excel.verify(path, "2026-10-12", before)["errors"])
    assert "Archive shrank" in errors and "Current has" in errors


def test_csv_copies(env):
    import csv
    path = env / "job_suggestions.xlsx"
    day(env, "2026-10-12", [1, 2], folders=(1,))
    excel.update("2026-10-12", path)
    set_owner(path, "Current", "li:2", notes="Gehalt prüfen, \"remote\"")
    result = excel.update("2026-10-12", path)
    files = excel.csv_paths(path)
    assert sorted(result["csv"]) == sorted(str(p) for p in files.values())
    raw = files["Archive"].read_bytes()
    assert b"\r" not in raw
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    assert list(rows[0]) == excel.COLUMNS
    assert [r["job_id"] for r in rows] == ["li:1", "li:2"]
    assert rows[0]["application_folder"] == f"applications/2026-10-12/{folder_name('Acme GmbH', 'Job 1')} "
    assert rows[0]["linkedin_url"].endswith("/ ") and not rows[0]["linkedin_url"].endswith("  ")
    assert rows[1]["application_folder"] == "" and rows[1]["notes"] == "Gehalt prüfen, \"remote\""
    current = list(csv.DictReader(files["Current"].read_text(encoding="utf-8").splitlines()))
    assert len(current) == 2 and current[0]["deadline"] == "2026-11-01"


def test_apply_url_prefers_specific_employer_link():
    j = job(1)
    j.external_apply_url = "https://careers.acme.example/"  # homepage only
    j.description_source, j.description_url = "company_site", "https://acme.wd3.myworkdayjobs.com/acme/job/Berlin/1"
    assert excel.best_apply_url("https://www.linkedin.com/jobs/view/1/", j) == j.description_url
    assert excel.best_apply_url("https://jobs.acme.example/apply/1", j) == "https://jobs.acme.example/apply/1"
    j.description_source = "linkedin_page"
    j.external_apply_url = "https://acme.example/jobs/42"
    assert excel.best_apply_url("", j) == "https://acme.example/jobs/42"
    j.external_apply_url = None  # Easy Apply / nothing found: the LinkedIn posting
    assert excel.best_apply_url("", j) == j.url
    assert not excel.is_specific_url("https://www.acme.example")
    assert excel.is_specific_url("https://qm.teamme.link/?job=7")


def test_clean_url_match_keeps_balanced_parentheses():
    assert excel.clean_url_match("https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)") == \
        "https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)"
    assert excel.clean_url_match("https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)).") == \
        "https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)"
    assert excel.clean_url_match("https://example.com/job/1).") == "https://example.com/job/1"
