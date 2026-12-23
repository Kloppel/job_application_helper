"""Docu"""

import datetime
import json
import pathlib
import typing

import pydantic
import pytest

from bot.common import _paths, _vocabulary
from bot.core import _verification_log
from bot.model import _run_report

REPORT_BEFORE_STATUS_MAILS: dict[str, pydantic.JsonValue] = {
    "run_id": "20261207T060000",
    "date": "2026-12-07",
    "days": 1,
    "overall_status": "passed",
    "summary": "Two letters are ready.",
    "stages": [
        {
            "name": "login",
            "status": "passed",
            "attempts": 1,
            "details": "",
            "artifacts": ["shot.png"],
            "checks": [
                {"check": "logged in", "is_ok": True, "evidence": "status logged_in"},
                {"check": "nav visible", "is_ok": False, "evidence": "nav_visible false"},
            ],
        },
        {
            "name": "letters",
            "status": "failed",
            "attempts": 2,
            "details": "rank 2 failed",
            "artifacts": [],
            "checks": [{"check": "rank 2 letter", "is_ok": False, "evidence": "3 pages"}],
        },
        {"name": "excel", "status": "skipped", "attempts": 0, "details": "", "artifacts": [], "checks": []},
    ],
}
REPORT: dict[str, pydantic.JsonValue] = {
    **REPORT_BEFORE_STATUS_MAILS,
    "status_mails": {"statuses_set": 2, "hints_added": 1},
}
JOB: dict[str, pydantic.JsonValue] = {
    "job_id": "li:1",
    "source": "linkedin",
    "url": "https://www.linkedin.com/jobs/view/1/",
    "title": "Data Scientist",
    "company": "Acme GmbH",
    "posted_at": "2026-12-07",
    "scraped_at": "2026-12-07T08:00:00+01:00",
}
RANKING: dict[str, pydantic.JsonValue] = {
    "date": "2026-12-07",
    "selected": [
        {
            "job_id": "li:1",
            "score": 88,
            "is_rnd": False,
            "region_group": "DACH",
            "letter_language": "en",
            "language_requirements": [],
            "reasoning": "Fits.",
            "matching_points": ["x"],
            "gaps": [],
            "rank": 1,
            "slot": "top",
        }
    ],
    "reserve": [],
    "excluded": [],
    "warnings": [],
}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_day(*, root: pathlib.Path) -> _paths.Paths:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=root, date=datetime.date(2026, 12, 7))
    paths.jobs_dir().mkdir(parents=True)
    paths.raw_jobs().write_text(json.dumps([JOB]))
    paths.ranking().write_text(json.dumps(RANKING))
    folder: pathlib.Path = paths.applications_dir() / "Acme-GmbH_Data_Scientist"
    folder.mkdir(parents=True)
    (folder / "job_posting.json").write_text(json.dumps(JOB))
    return paths


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_report_block_lists_checks_counts_and_application_folders(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_day(root=tmp_path)
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(json.dumps(REPORT))

    first: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )
    second: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    log: str = paths.verification_log().read_text(encoding="utf-8")
    assert not first.is_failed
    assert not second.is_failed
    assert log.count("=== run 20261207T060000 | passed |") == 2
    assert "[passed] login (attempts: 1)\n  [OK] logged in: status logged_in\n" in first.text
    assert "  [FAIL] nav visible: nav_visible false\n  artifacts: shot.png\n" in first.text
    assert "  details: rank 2 failed\n" in first.text
    assert "jobs collected: 1 (linkedin 1)\n" in first.text
    assert (
        "   1. Acme GmbH – Data Scientist (en) -> applications/2026-12-07/Acme-GmbH_Data_Scientist\n"
        in first.text
    )
    assert "warnings:\n  login: nav visible\n" in first.text
    assert "failures:\n  letters (failed): rank 2 letter\n" in first.text
    assert "skipped: excel\n" in first.text
    assert "status mails: 2 statuses set, 1 hints added\n" in first.text
    assert first.text.endswith("summary: Two letters are ready.\n")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_needs_owner_run_is_not_passed(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_day(root=tmp_path)
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    report: dict[str, pydantic.JsonValue] = {
        **REPORT,
        "overall_status": "needs_owner",
        "stages": [
            {
                "name": "login",
                "status": "needs_owner",
                "attempts": 1,
                "details": "checkpoint page",
                "artifacts": [],
                "checks": [{"check": "logged in", "is_ok": False, "evidence": "status needs_owner"}],
            }
        ],
    }
    (run_dir / "report.json").write_text(json.dumps(report))

    block: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    assert block.is_failed
    assert "failures:\n  login (needs_owner): logged in\n" in block.text
    assert "needs owner: login\n" in block.text


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_run_whose_status_mails_did_not_apply_says_so(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_day(root=tmp_path)
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(json.dumps({**REPORT, "status_mails": None}))

    block: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    assert "status mails: not applied\n" in block.text


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_report_written_before_status_mails_existed_still_loads(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_day(root=tmp_path)
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    assert "status_mails" not in REPORT_BEFORE_STATUS_MAILS
    (run_dir / "report.json").write_text(json.dumps(REPORT_BEFORE_STATUS_MAILS))

    block: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    assert not block.is_failed
    assert "status mails: not applied\n" in block.text


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_invalid_overall_status_writes_a_crash_block(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_day(root=tmp_path)
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(json.dumps({**REPORT, "overall_status": "great"}))

    block: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    assert block.is_failed
    assert "report.json is invalid" in block.text


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_missing_report_writes_a_crash_block(tmp_path: pathlib.Path) -> None:
    """Docu"""
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    assert not (run_dir / "report.json").exists()
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 7))

    block: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    assert block.is_failed
    assert "orchestrator crashed or stopped" in block.text
    assert "report.json is missing" in block.text
    assert "scripts/orchestrate.sh --resume 20261207T060000" in block.text


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailCase(typing.NamedTuple):
    """Docu"""

    status: _vocabulary.StageStatus
    checks: list[_run_report.CheckResult]
    expected: str


gmail_cases: list[GmailCase] = [
    GmailCase(
        status=_vocabulary.StageStatus.needs_owner,
        checks=[
            _run_report.CheckResult(
                check=_vocabulary.CheckName.gmail_token_fresh, is_ok=False, evidence="status needs_owner"
            )
        ],
        expected="GMAIL (needs_owner): Gmail login expired, run `uv run gmail-auth`",
    ),
    GmailCase(
        status=_vocabulary.StageStatus.passed,
        checks=[
            _run_report.CheckResult(
                check=_vocabulary.CheckName.gmail_token_fresh, is_ok=False, evidence="status expires_soon"
            )
        ],
        expected="GMAIL (passed): Gmail login expired, run `uv run gmail-auth`",
    ),
    GmailCase(
        status=_vocabulary.StageStatus.passed,
        checks=[
            _run_report.CheckResult(
                check=_vocabulary.CheckName.gmail_token_fresh, is_ok=True, evidence="status ok"
            )
        ],
        expected="[passed] gmail (attempts: 1)",
    ),
    GmailCase(
        status=_vocabulary.StageStatus.passed,
        checks=[
            _run_report.CheckResult(
                check=_vocabulary.CheckName.gmail_token_fresh, is_ok=True, evidence="status ok"
            ),
            _run_report.CheckResult(
                check="gmail-check output is valid JSON",
                is_ok=False,
                evidence="first attempt printed a traceback",
            ),
        ],
        expected="[passed] gmail (attempts: 1)",
    ),
]


@pytest.mark.parametrize("case", gmail_cases)
def test_gmail_problem_stands_right_below_the_run_line_and_not_under_warnings(
    tmp_path: pathlib.Path, case: GmailCase
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_day(root=tmp_path)
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261207T060000"
    run_dir.mkdir(parents=True)
    gmail_stage: _run_report.StageReport = _run_report.StageReport(
        name=_run_report.StageName.gmail,
        status=case.status,
        attempts=1,
        checks=case.checks,
        details="Gmail login expired, run `uv run gmail-auth`",
        artifacts=[],
    )
    (run_dir / "report.json").write_text(
        json.dumps({**REPORT, "stages": [gmail_stage.model_dump(mode="json")]})
    )

    block: _verification_log.VerificationBlock = _verification_log.write_verification_log(
        run_dir=run_dir, paths=paths
    )

    assert block.text.splitlines()[1] == case.expected
    assert "warnings:" not in block.text
    assert "failures:" not in block.text
    assert "needs owner:" not in block.text
