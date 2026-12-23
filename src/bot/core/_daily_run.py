"""Docu"""

import argparse
import datetime
import pathlib
import shutil
import subprocess
import sys
import typing

import loguru
import pydantic

from bot.common import _io, _paths, _vocabulary
from bot.model import _ranking, _run_report

EXIT_RUN_IN_PROGRESS: int = 75


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_run_due(
    *, now: datetime.datetime, last_run_date: datetime.date | None, not_before: datetime.time
) -> bool:
    """Docu"""
    out: bool = now.time() >= not_before and last_run_date != now.date()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_gmail_note(*, report: _run_report.RunReport | None) -> str | None:
    """Docu"""
    # Without Gmail the run goes on without LinkedIn alerts and status mails; the owner must see that at once.
    stage: _run_report.StageReport | None = None
    if report is not None:
        stage = report.search_stage(_run_report.StageName.gmail)
    if stage is None:
        return None
    match stage.status:
        case _vocabulary.StageStatus.needs_owner:
            out: str | None = ", Gmail-Login nötig"
        case _vocabulary.StageStatus.failed:
            out = ", Gmail-Fehler"
        case _vocabulary.StageStatus.passed if stage.is_gmail_login_expiring():
            out = ", Gmail-Login läuft bald ab"
        case _vocabulary.StageStatus.passed | _vocabulary.StageStatus.skipped:
            out = None
        case _ as unreachable:  # pragma: no cover
            typing.assert_never(unreachable)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_notification_text(
    *, started: datetime.datetime, report: _run_report.RunReport | None, new_count: int
) -> str:
    """Docu"""
    # Seen on a screen at work: start time and outcome only, no company and nothing that says "application".
    start: str = started.strftime("%H:%M")
    if report is not None and report.overall_status == _vocabulary.StageStatus.passed:
        out: str = f"Lauf {start} fertig: {new_count} neu"
    else:
        out = f"Lauf {start}: Fehler"
    gmail_note: str | None = build_gmail_note(report=report)
    if gmail_note is not None:
        out += gmail_note
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_open_target(*, paths: _paths.Paths) -> pathlib.Path | None:
    """Docu"""
    if paths.review_file().exists():
        return paths.review_file()
    if paths.applications_dir().exists():
        return paths.applications_dir()
    return None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_run_report(*, run_dir: pathlib.Path) -> _run_report.RunReport | None:
    """Docu"""
    try:
        report_json: bytes = (run_dir / "report.json").read_bytes()
        out: _run_report.RunReport = _run_report.RunReport.model_validate_json(report_json)
    except (FileNotFoundError, pydantic.ValidationError):
        loguru.logger.exception(f"no valid report.json in {run_dir}")
        return None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def send_notification(*, text: str, open_target: pathlib.Path | None) -> None:
    """Docu"""
    notifier: str | None = shutil.which("terminal-notifier")
    if notifier is None:
        # osascript can't open a file on click; setup.sh --install-schedule installs terminal-notifier.
        command: list[str] = [
            "osascript",
            "-e",
            "on run argv",
            "-e",
            'display notification (item 1 of argv) with title "Pipeline"',
            "-e",
            "end run",
            text,
        ]
    else:
        command = [notifier, "-title", "Pipeline", "-message", text, "-group", "pipeline"]
        if open_target is not None:
            command.extend(["-open", open_target.resolve().as_uri()])
    # The notification is only a hint: a failing notifier must not change the run's exit code.
    result: subprocess.CompletedProcess[str] = subprocess.run(
        command, capture_output=True, text=True, check=False
    )
    output: str = f"{result.stdout}{result.stderr}".strip()
    # terminal-notifier 3.1.0 exits 0 when notifications are not allowed; only its message tells.
    if result.returncode != 0 or "not allowed" in output:
        loguru.logger.error(
            f"notification failed: {command[0]} exited with {result.returncode}: {output}. Allow them in"
            f" System Settings → Notifications → {pathlib.Path(command[0]).name} → Allow Notifications"
        )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Scheduled daily run: once per day from --not-before on, then a discreet notification"
    )
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path.cwd())
    parser.add_argument("--not-before", type=datetime.time.fromisoformat, required=True)
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    started: datetime.datetime = _io.compute_now()
    marker: pathlib.Path = args.root / "logs" / "last_daily_run"
    last_run_date: datetime.date | None = None
    if marker.exists():
        marker_text: str = marker.read_text(encoding="utf-8").strip()
        last_run_date = datetime.date.fromisoformat(marker_text)
    if not is_run_due(now=started, last_run_date=last_run_date, not_before=args.not_before):
        loguru.logger.info(f"no run due: {started=} {last_run_date=} not before {args.not_before}")
        return

    # Written before the run, so a crashed run is not started again on the next wake (resume it by hand).
    _io.write_text_atomic(path=marker, text=f"{started.date().isoformat()}\n")
    run_id: str = started.strftime("%Y%m%dT%H%M%S")
    status: int = subprocess.run(
        [args.root / "scripts" / "orchestrate.sh", "--run-id", run_id], cwd=args.root, check=False
    ).returncode
    if status == EXIT_RUN_IN_PROGRESS:
        loguru.logger.warning("another run is in progress; no second run started, no notification")
        sys.exit(status)

    # _____________________________________________________________________________________________________
    paths: _paths.Paths = _paths.Paths(root=args.root, date=started.date())
    report: _run_report.RunReport | None = read_run_report(run_dir=args.root / "logs" / "runs" / run_id)
    new_count: int = 0
    if paths.ranking().exists():
        ranking: _ranking.Ranking = _ranking.Ranking.from_file(path=paths.ranking())
        new_count = len(ranking.selected)
    text: str = build_notification_text(started=started, report=report, new_count=new_count)
    loguru.logger.info(f"orchestrate.sh exited with {status}; notification: {text}")
    send_notification(text=text, open_target=search_open_target(paths=paths))
    sys.exit(status)
