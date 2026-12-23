"""Docu"""

import argparse
import collections
import datetime
import pathlib
import sys

import loguru
import pydantic

from bot.common import _io, _paths, _vocabulary
from bot.core import _excel
from bot.model import _job, _ranking, _run_report


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class VerificationBlock(_vocabulary.BaseModel):
    """Docu"""

    text: str
    is_failed: bool


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_stage_lines(*, stage: _run_report.StageReport) -> list[str]:
    """Docu"""
    out: list[str] = [f"[{stage.status}] {stage.name} (attempts: {stage.attempts})"]
    out.extend(
        f"  [{'OK' if check.is_ok else 'FAIL'}] {check.check}: {check.evidence}" for check in stage.checks
    )
    if stage.details:
        out.append(f"  details: {stage.details}")
    if stage.artifacts:
        out.append(f"  artifacts: {', '.join(stage.artifacts)}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_gmail_lines(*, report: _run_report.RunReport) -> list[str]:
    """Docu"""
    # Without Gmail there are no LinkedIn alerts and no status mails: this goes on top, not under warnings.
    stage: _run_report.StageReport | None = report.search_stage(_run_report.StageName.gmail)
    if stage is None:
        return []
    if stage.status == _vocabulary.StageStatus.passed and not stage.is_gmail_login_expiring():
        return []
    out: list[str] = [f"GMAIL ({stage.status}): {stage.details}"]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_status_mails_line(*, counts: _run_report.StatusMailCounts | None) -> str:
    """Docu"""
    if counts is None:
        return "status mails: not applied"
    out: str = f"status mails: {counts.statuses_set} statuses set, {counts.hints_added} hints added"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_day_lines(*, paths: _paths.Paths) -> list[str]:
    """Docu"""
    if not paths.raw_jobs().exists():
        return ["jobs collected: no raw_jobs.json"]
    jobs: dict[str, _job.Job] = _job.load_jobs_by_id(path=paths.raw_jobs())
    sources: collections.Counter[str] = collections.Counter(job.source.value for job in jobs.values())
    per_source: str = ", ".join(f"{source} {count}" for source, count in sorted(sources.items()))
    out: list[str] = [f"jobs collected: {len(jobs)} ({per_source})"]
    if not paths.ranking().exists():
        return out

    ranking: _ranking.Ranking = _ranking.Ranking.from_file(path=paths.ranking())
    folders: dict[str, pathlib.Path] = _excel.search_application_folders(paths=paths)
    out.append("applications:")
    for ranked_job in ranking.selected:
        job: _job.Job | None = jobs.get(ranked_job.job_id)
        name: str = f"{job.company} – {job.title}" if job else ranked_job.job_id
        folder: pathlib.Path | None = folders.get(ranked_job.job_id)
        link: str = folder.relative_to(paths.root).as_posix() if folder else "(no application folder)"
        out.append(f"  {ranked_job.rank:>2}. {name} ({ranked_job.letter_language}) -> {link}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_outcome_lines(*, report: _run_report.RunReport) -> list[str]:
    """Docu"""
    warnings: list[str] = []
    failures: list[str] = []
    stages: list[_run_report.StageReport] = [
        stage for stage in report.stages if stage.name != _run_report.StageName.gmail
    ]
    for stage in stages:
        failed_checks: list[str] = [check.check for check in stage.checks if not check.is_ok]
        if stage.status == _vocabulary.StageStatus.passed:
            # A stage may pass with a failed check the orchestrator judged harmless; the owner should see it.
            warnings.extend(f"  {stage.name}: {check}" for check in failed_checks)
        else:
            failures.extend(f"  {stage.name} ({stage.status}): {check}" for check in failed_checks)

    out: list[str] = []
    if warnings:
        out.extend(["warnings:", *warnings])
    if failures:
        out.extend(["failures:", *failures])
    for status in [_vocabulary.StageStatus.skipped, _vocabulary.StageStatus.needs_owner]:
        names: list[str] = [stage.name for stage in stages if stage.status == status]
        if names:
            out.append(f"{status.value.replace('_', ' ')}: {', '.join(names)}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_report_block(
    *, report: _run_report.RunReport, paths: _paths.Paths, written_at: datetime.datetime
) -> VerificationBlock:
    """Docu"""
    lines: list[str] = [
        f"=== run {report.run_id} | {report.overall_status} | date {report.date.isoformat()}"
        f" | days {report.days} | written {written_at.isoformat(timespec='seconds')} ===",
    ]
    lines.extend(build_gmail_lines(report=report))
    for stage in report.stages:
        lines.extend(build_stage_lines(stage=stage))
    lines.append(build_status_mails_line(counts=report.status_mails))
    lines.extend(build_day_lines(paths=paths))
    lines.extend(build_outcome_lines(report=report))
    lines.append(f"summary: {report.summary}")

    is_failed: bool = report.overall_status != _vocabulary.StageStatus.passed
    out: VerificationBlock = VerificationBlock(text="\n".join(lines) + "\n", is_failed=is_failed)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_crash_block(
    *, run_dir: pathlib.Path, detail: str, written_at: datetime.datetime
) -> VerificationBlock:
    """Docu"""
    text: str = (
        f"=== run {run_dir.name} | written {written_at.isoformat(timespec='seconds')} ===\n"
        f"[failed] orchestrator crashed or stopped: no valid report.json in {run_dir}\n"
        f"  FAILURE: {detail}\n"
        f"  see {run_dir / 'orchestrator.log'}\n"
        f"  continue with: scripts/orchestrate.sh --resume {run_dir.name}\n"
    )
    out: VerificationBlock = VerificationBlock(text=text, is_failed=True)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def write_verification_log(*, run_dir: pathlib.Path, paths: _paths.Paths) -> VerificationBlock:
    """Docu"""
    written_at: datetime.datetime = datetime.datetime.now().astimezone()
    report_path: pathlib.Path = run_dir / "report.json"
    try:
        report: _run_report.RunReport = _run_report.RunReport.model_validate_json(report_path.read_bytes())
    except FileNotFoundError:
        block: VerificationBlock = build_crash_block(
            run_dir=run_dir, detail="report.json is missing", written_at=written_at
        )
    except pydantic.ValidationError as exc:
        block = build_crash_block(
            run_dir=run_dir, detail=f"report.json is invalid: {exc}", written_at=written_at
        )
    else:
        block = build_report_block(report=report, paths=paths, written_at=written_at)

    log_path: pathlib.Path = paths.verification_log()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(f"{block.text}\n")
    loguru.logger.info(f"appended run block to {log_path}")
    return block


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Append the run report to verification.log"
    )
    parser.add_argument("--run-dir", type=pathlib.Path, required=True)
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    block: VerificationBlock = write_verification_log(run_dir=args.run_dir, paths=paths)
    sys.stdout.write(block.text)
    sys.exit(1 if block.is_failed else 0)
