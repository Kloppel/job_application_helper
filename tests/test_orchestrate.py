"""Docu"""

import os
import pathlib
import shutil
import subprocess

from bot.core import _daily_run

ORCHESTRATE_SH: pathlib.Path = pathlib.Path(__file__).parent.parent / "scripts" / "orchestrate.sh"
RUN_ID: str = "20261223T060000"
# The fake Claude CLI exits with FAKE_CLAUDE_STATUS and records the root log it sees during the run.
FAKE_CLAUDE_SH: str = """\
CLAUDE_RESUMES=0
claude_run() { cat pipeline_*.log > seen_during_run.txt; return "${FAKE_CLAUDE_STATUS:-0}"; }
claude_usage_limit_wait() { return 1; }
"""
FAKE_UV: str = """\
#!/bin/sh
if [ "$1" = "sync" ]; then exit "${FAKE_UV_SYNC_STATUS:-0}"; fi
if [ "$2" = "write-verification-log" ]; then echo "=== run block | passed ==="; echo "summary: done"; fi
exit 0
"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_repo(*, root: pathlib.Path) -> pathlib.Path:
    """Docu"""
    (root / "scripts").mkdir()
    shutil.copy(ORCHESTRATE_SH, root / "scripts" / "orchestrate.sh")
    (root / "scripts" / "claude.sh").write_text(FAKE_CLAUDE_SH, encoding="utf-8")
    (root / "orchestrator").mkdir()
    (root / "orchestrator" / "orchestrator_prompt.md").write_text("# Orchestrator\n", encoding="utf-8")
    (root / "bin").mkdir()
    (root / "bin" / "uv").write_text(FAKE_UV, encoding="utf-8")
    (root / "bin" / "uv").chmod(0o755)
    (root / "pipeline_20261222T060000.log").write_text("yesterday\n", encoding="utf-8")
    out: pathlib.Path = root / "scripts" / "orchestrate.sh"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _run(
    *, script: pathlib.Path, args: list[str], claude_status: int, sync_status: int = 0
) -> subprocess.CompletedProcess[str]:
    """Docu"""
    env: dict[str, str] = {
        **os.environ,
        "PATH": f"{script.parent.parent / 'bin'}:/usr/bin:/bin",
        "FAKE_CLAUDE_STATUS": str(claude_status),
        "FAKE_UV_SYNC_STATUS": str(sync_status),
    }
    out: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", script, *args], capture_output=True, text=True, check=False, env=env
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_new_run_replaces_the_root_log_and_keeps_a_copy_in_its_run_dir(tmp_path: pathlib.Path) -> None:
    """Docu"""
    script: pathlib.Path = _build_repo(root=tmp_path)

    result: subprocess.CompletedProcess[str] = _run(script=script, args=["--run-id", RUN_ID], claude_status=0)

    assert result.returncode == 0
    assert sorted(path.name for path in tmp_path.glob("pipeline_*.log")) == [f"pipeline_{RUN_ID}.log"]
    root_log: str = (tmp_path / f"pipeline_{RUN_ID}.log").read_text(encoding="utf-8")
    seen_during_run: str = (tmp_path / "seen_during_run.txt").read_text(encoding="utf-8")
    assert seen_during_run.startswith(f"=== run {RUN_ID} started ")
    assert seen_during_run.endswith(" | days 1 | new ===\n")
    assert root_log.startswith(seen_during_run)
    assert "=== run block | passed ===\nsummary: done\n" in root_log
    assert root_log.endswith(" | exit code 0 ===\n")
    assert (tmp_path / "logs" / "runs" / RUN_ID / "pipeline.log").read_text(encoding="utf-8") == root_log


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_crashed_run_ends_its_root_log_with_the_exit_code(tmp_path: pathlib.Path) -> None:
    """Docu"""
    script: pathlib.Path = _build_repo(root=tmp_path)

    result: subprocess.CompletedProcess[str] = _run(script=script, args=["--run-id", RUN_ID], claude_status=3)

    assert result.returncode == 3
    root_log: str = (tmp_path / f"pipeline_{RUN_ID}.log").read_text(encoding="utf-8")
    assert (
        f"orchestrator exited with 3; continue with: scripts/orchestrate.sh --resume {RUN_ID}\n" in root_log
    )
    assert root_log.endswith(" | exit code 3 ===\n")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_resume_writes_on_in_the_log_of_the_same_run(tmp_path: pathlib.Path) -> None:
    """Docu"""
    script: pathlib.Path = _build_repo(root=tmp_path)
    crashed: subprocess.CompletedProcess[str] = _run(
        script=script, args=["--run-id", RUN_ID], claude_status=3
    )
    assert crashed.returncode == 3

    result: subprocess.CompletedProcess[str] = _run(script=script, args=["--resume", RUN_ID], claude_status=0)

    assert result.returncode == 0
    assert sorted(path.name for path in tmp_path.glob("pipeline_*.log")) == [f"pipeline_{RUN_ID}.log"]
    root_log: str = (tmp_path / f"pipeline_{RUN_ID}.log").read_text(encoding="utf-8")
    assert root_log.count(f"=== run {RUN_ID} started ") == 1
    assert root_log.count(f"=== run {RUN_ID} resumed ") == 1
    assert " | days 1 | resume ===\n" in root_log
    assert root_log.endswith(" | exit code 0 ===\n")
    assert (tmp_path / "logs" / "runs" / RUN_ID / "pipeline.log").read_text(encoding="utf-8") == root_log


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_run_refused_by_the_lock_leaves_the_root_log_alone(tmp_path: pathlib.Path) -> None:
    """Docu"""
    script: pathlib.Path = _build_repo(root=tmp_path)
    (tmp_path / "logs" / "run.lock").mkdir(parents=True)
    (tmp_path / "logs" / "run.lock" / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")

    result: subprocess.CompletedProcess[str] = _run(script=script, args=["--run-id", RUN_ID], claude_status=0)

    assert result.returncode == _daily_run.EXIT_RUN_IN_PROGRESS
    assert sorted(path.name for path in tmp_path.glob("pipeline_*.log")) == ["pipeline_20261222T060000.log"]
    assert (tmp_path / "pipeline_20261222T060000.log").read_text(encoding="utf-8") == "yesterday\n"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_uv_sync_still_leaves_a_root_log_with_the_exit_code(tmp_path: pathlib.Path) -> None:
    """Docu"""
    script: pathlib.Path = _build_repo(root=tmp_path)

    result: subprocess.CompletedProcess[str] = _run(
        script=script, args=["--run-id", RUN_ID], claude_status=0, sync_status=2
    )

    assert result.returncode == 2
    assert sorted(path.name for path in tmp_path.glob("pipeline_*.log")) == [f"pipeline_{RUN_ID}.log"]
    root_log: str = (tmp_path / f"pipeline_{RUN_ID}.log").read_text(encoding="utf-8")
    assert root_log.startswith(f"=== run {RUN_ID} started ")
    assert root_log.endswith(" | exit code 2 ===\n")
