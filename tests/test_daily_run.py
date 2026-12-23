"""Docu"""

import datetime
import os
import pathlib
import shutil
import subprocess
import typing
import unittest.mock

import loguru
import pytest

from bot.common import _paths, _vocabulary
from bot.core import _daily_run
from bot.model import _run_report

ORCHESTRATE_SH: pathlib.Path = pathlib.Path(__file__).parent.parent / "scripts" / "orchestrate.sh"
NOT_BEFORE: datetime.time = datetime.time(6, 0)
TOKEN_FRESH: _run_report.CheckResult = _run_report.CheckResult(
    check=_vocabulary.CheckName.gmail_token_fresh, is_ok=True, evidence="status ok"
)
TOKEN_EXPIRES_SOON: _run_report.CheckResult = _run_report.CheckResult(
    check=_vocabulary.CheckName.gmail_token_fresh, is_ok=False, evidence="status expires_soon"
)
OTHER_CHECK_FAILED: _run_report.CheckResult = _run_report.CheckResult(
    check="gmail-check output is valid JSON", is_ok=False, evidence="first attempt printed a traceback"
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DueCase(typing.NamedTuple):
    """Docu"""

    now: datetime.datetime
    last_run_date: datetime.date | None
    expected: bool


due_cases: list[DueCase] = [
    DueCase(
        now=datetime.datetime(2026, 12, 20, 6, 0, tzinfo=datetime.UTC), last_run_date=None, expected=True
    ),
    DueCase(
        now=datetime.datetime(2026, 12, 20, 5, 59, tzinfo=datetime.UTC), last_run_date=None, expected=False
    ),
    DueCase(
        now=datetime.datetime(2026, 12, 20, 9, 30, tzinfo=datetime.UTC),
        last_run_date=datetime.date(2026, 12, 19),
        expected=True,
    ),
    DueCase(
        now=datetime.datetime(2026, 12, 20, 9, 30, tzinfo=datetime.UTC),
        last_run_date=datetime.date(2026, 12, 20),
        expected=False,
    ),
]


@pytest.mark.parametrize("case", due_cases)
def test_run_is_due_once_per_day_from_the_start_time(case: DueCase) -> None:
    """Docu"""
    is_due: bool = _daily_run.is_run_due(
        now=case.now, last_run_date=case.last_run_date, not_before=NOT_BEFORE
    )
    assert is_due == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_report(
    *, overall_status: _vocabulary.StageStatus, stages: list[_run_report.StageReport]
) -> _run_report.RunReport:
    """Docu"""
    out: _run_report.RunReport = _run_report.RunReport(
        run_id="20261220T060000",
        date=datetime.date(2026, 12, 20),
        days=1,
        overall_status=overall_status,
        stages=stages,
        status_mails=None,
        summary="Acme GmbH letter ready.",
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_gmail_stage(
    *, status: _vocabulary.StageStatus, checks: list[_run_report.CheckResult]
) -> _run_report.StageReport:
    """Docu"""
    out: _run_report.StageReport = _run_report.StageReport(
        name=_run_report.StageName.gmail,
        status=status,
        attempts=1,
        checks=checks,
        details="run `uv run gmail-auth`",
        artifacts=[],
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class TextCase(typing.NamedTuple):
    """Docu"""

    report: _run_report.RunReport | None
    expected: str


text_cases: list[TextCase] = [
    TextCase(
        report=_build_report(overall_status=_vocabulary.StageStatus.passed, stages=[]),
        expected="Lauf 06:02 fertig: 12 neu",
    ),
    TextCase(
        report=_build_report(overall_status=_vocabulary.StageStatus.failed, stages=[]),
        expected="Lauf 06:02: Fehler",
    ),
    TextCase(
        report=_build_report(overall_status=_vocabulary.StageStatus.needs_owner, stages=[]),
        expected="Lauf 06:02: Fehler",
    ),
    TextCase(report=None, expected="Lauf 06:02: Fehler"),
    TextCase(
        report=_build_report(
            overall_status=_vocabulary.StageStatus.passed,
            stages=[
                _build_gmail_stage(status=_vocabulary.StageStatus.needs_owner, checks=[TOKEN_EXPIRES_SOON])
            ],
        ),
        expected="Lauf 06:02 fertig: 12 neu, Gmail-Login nötig",
    ),
    TextCase(
        report=_build_report(
            overall_status=_vocabulary.StageStatus.failed,
            stages=[
                _build_gmail_stage(status=_vocabulary.StageStatus.needs_owner, checks=[TOKEN_EXPIRES_SOON])
            ],
        ),
        expected="Lauf 06:02: Fehler, Gmail-Login nötig",
    ),
    TextCase(
        report=_build_report(
            overall_status=_vocabulary.StageStatus.passed,
            stages=[_build_gmail_stage(status=_vocabulary.StageStatus.passed, checks=[TOKEN_EXPIRES_SOON])],
        ),
        expected="Lauf 06:02 fertig: 12 neu, Gmail-Login läuft bald ab",
    ),
    TextCase(
        report=_build_report(
            overall_status=_vocabulary.StageStatus.passed,
            stages=[_build_gmail_stage(status=_vocabulary.StageStatus.failed, checks=[TOKEN_EXPIRES_SOON])],
        ),
        expected="Lauf 06:02 fertig: 12 neu, Gmail-Fehler",
    ),
    TextCase(
        report=_build_report(
            overall_status=_vocabulary.StageStatus.passed,
            stages=[_build_gmail_stage(status=_vocabulary.StageStatus.passed, checks=[TOKEN_FRESH])],
        ),
        expected="Lauf 06:02 fertig: 12 neu",
    ),
    TextCase(
        report=_build_report(
            overall_status=_vocabulary.StageStatus.passed,
            stages=[
                _build_gmail_stage(
                    status=_vocabulary.StageStatus.passed, checks=[TOKEN_FRESH, OTHER_CHECK_FAILED]
                )
            ],
        ),
        expected="Lauf 06:02 fertig: 12 neu",
    ),
]


@pytest.mark.parametrize("case", text_cases)
def test_notification_names_only_start_time_and_outcome(case: TextCase) -> None:
    """Docu"""
    text: str = _daily_run.build_notification_text(
        started=datetime.datetime(2026, 12, 20, 6, 2, 41, tzinfo=datetime.UTC),
        report=case.report,
        new_count=12,
    )
    assert text == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_click_opens_the_review_file_of_the_day(tmp_path: pathlib.Path) -> None:
    """Docu"""
    review_file: pathlib.Path = tmp_path / "applications" / "2026-12-20" / "review.md"
    review_file.parent.mkdir(parents=True)
    review_file.write_text("- [ ] ready to apply\n", encoding="utf-8")

    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 20))
    assert _daily_run.search_open_target(paths=paths) == review_file


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_click_opens_the_applications_folder_without_review_file(tmp_path: pathlib.Path) -> None:
    """Docu"""
    applications_dir: pathlib.Path = tmp_path / "applications" / "2026-12-20"
    applications_dir.mkdir(parents=True)

    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 20))
    assert _daily_run.search_open_target(paths=paths) == applications_dir


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_click_opens_nothing_without_applications_folder(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 20))
    assert _daily_run.search_open_target(paths=paths) is None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_orchestrate_starts_no_second_run_while_one_runs(tmp_path: pathlib.Path) -> None:
    """Docu"""
    (tmp_path / "scripts").mkdir()
    shutil.copy(ORCHESTRATE_SH, tmp_path / "scripts" / "orchestrate.sh")
    (tmp_path / "logs" / "run.lock").mkdir(parents=True)
    (tmp_path / "logs" / "run.lock" / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")

    result: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", tmp_path / "scripts" / "orchestrate.sh"], capture_output=True, text=True, check=False
    )
    assert result.returncode == _daily_run.EXIT_RUN_IN_PROGRESS
    assert f"run in progress (pid {os.getpid()})" in result.stderr
    assert (tmp_path / "logs" / "run.lock" / "pid").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_report_of_the_started_run_is_read(tmp_path: pathlib.Path) -> None:
    """Docu"""
    run_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261220T060000"
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(
        '{"run_id": "20261220T060000", "date": "2026-12-20", "days": 1, "overall_status": "passed",'
        ' "stages": [], "status_mails": null, "summary": "Acme GmbH letter ready."}',
        encoding="utf-8",
    )
    manual_dir: pathlib.Path = tmp_path / "logs" / "runs" / "manual_2026-12-20"
    manual_dir.mkdir()
    assert manual_dir.name > run_dir.name

    report: _run_report.RunReport | None = _daily_run.read_run_report(run_dir=run_dir)
    assert report == _build_report(overall_status=_vocabulary.StageStatus.passed, stages=[])


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_no_report_when_orchestrate_died_before_its_run_dir(tmp_path: pathlib.Path) -> None:
    """Docu"""
    yesterday_dir: pathlib.Path = tmp_path / "logs" / "runs" / "20261219T060000"
    yesterday_dir.mkdir(parents=True)
    (yesterday_dir / "report.json").write_text(
        '{"run_id": "20261219T060000", "date": "2026-12-19", "days": 1, "overall_status": "passed",'
        ' "stages": [], "status_mails": null, "summary": "done"}',
        encoding="utf-8",
    )

    report: _run_report.RunReport | None = _daily_run.read_run_report(
        run_dir=tmp_path / "logs" / "runs" / "20261220T060000"
    )
    assert report is None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failing_notifier_logs_an_error_naming_the_fix_and_does_not_stop_the_daily_run(
    tmp_path: pathlib.Path,
) -> None:
    """Docu"""
    notifier: pathlib.Path = tmp_path / "terminal-notifier"
    notifier.write_text(
        "#!/bin/sh\n"
        "echo 'Could not request notification permission:"
        " Notifications are not allowed for this application' >&2\n"
        "exit 3\n",
        encoding="utf-8",
    )
    notifier.chmod(0o755)
    errors: list[str] = []
    sink_id: int = loguru.logger.add(errors.append, level="ERROR", format="{message}")

    with unittest.mock.patch.dict("os.environ", {"PATH": str(tmp_path)}):
        _daily_run.send_notification(text="Lauf 06:02: Fehler", open_target=None)

    loguru.logger.remove(sink_id)
    assert errors == [
        f"notification failed: {notifier} exited with 3: Could not request notification permission:"
        " Notifications are not allowed for this application. Allow them in System Settings → Notifications"
        " → terminal-notifier → Allow Notifications\n"
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_notifier_that_exits_0_but_is_not_allowed_logs_an_error(tmp_path: pathlib.Path) -> None:
    """Docu"""
    notifier: pathlib.Path = tmp_path / "terminal-notifier"
    notifier.write_text(
        "#!/bin/sh\n"
        "echo 'Could not request notification permission:"
        " Notifications are not allowed for this application' >&2\n"
        "exit 0\n",
        encoding="utf-8",
    )
    notifier.chmod(0o755)
    errors: list[str] = []
    sink_id: int = loguru.logger.add(errors.append, level="ERROR", format="{message}")

    with unittest.mock.patch.dict("os.environ", {"PATH": str(tmp_path)}):
        _daily_run.send_notification(text="Lauf 06:02: Fehler", open_target=None)

    loguru.logger.remove(sink_id)
    assert errors == [
        f"notification failed: {notifier} exited with 0: Could not request notification permission:"
        " Notifications are not allowed for this application. Allow them in System Settings → Notifications"
        " → terminal-notifier → Allow Notifications\n"
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_relative_click_target_opens_its_absolute_path(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Docu"""
    notifier: pathlib.Path = tmp_path / "terminal-notifier"
    notifier.write_text(f'#!/bin/sh\necho "$@" > {tmp_path}/args.txt\n', encoding="utf-8")
    notifier.chmod(0o755)
    (tmp_path / "applications").mkdir()
    monkeypatch.chdir(tmp_path)

    with unittest.mock.patch.dict("os.environ", {"PATH": str(tmp_path)}):
        _daily_run.send_notification(
            text="Lauf 06:02 fertig: 3 neu", open_target=pathlib.Path("applications")
        )

    args: str = (tmp_path / "args.txt").read_text(encoding="utf-8")
    assert (
        args
        == f"-title Pipeline -message Lauf 06:02 fertig: 3 neu -group pipeline -open file://{tmp_path.resolve()}/applications\n"
    )
