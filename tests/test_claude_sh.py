"""Docu"""

import datetime
import pathlib
import subprocess
import typing

import pytest

CLAUDE_SH: pathlib.Path = pathlib.Path(__file__).parent.parent / "scripts" / "claude.sh"
ALLOWED_EVENT: str = (
    '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","resetsAt":1766070000}}'
)
REJECTED_PAST_EVENT: str = (
    '{"type":"rate_limit_event","rate_limit_info":{"status":"rejected","resetsAt":1700000000,'
    '"rateLimitType":"five_hour"}}'
)
LIMIT_RESULT: str = (
    '{"type":"result","subtype":"success","is_error":true,'
    '"result":"You\'ve hit your session limit \\u00b7 resets 3pm (Europe/Berlin)"}'
)
OK_RESULT: str = '{"type":"result","subtype":"success","is_error":false,"result":"done"}'


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _run_wait(*, tmp_path: pathlib.Path, log: str, offset: int) -> subprocess.CompletedProcess[str]:
    """Docu"""
    log_path: pathlib.Path = tmp_path / "orchestrator.log"
    log_path.write_text(log, encoding="utf-8")
    out: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", "-c", f'source "$0"; claude_usage_limit_wait "$1" {offset}', CLAUDE_SH, log_path],
        capture_output=True,
        text=True,
        check=False,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class WaitCase(typing.NamedTuple):
    """Docu"""

    log: str
    offset: int
    expected_stdout: str
    expected_returncode: int


wait_cases: list[WaitCase] = [
    WaitCase(
        log=f"{ALLOWED_EVENT}\n{REJECTED_PAST_EVENT}\n{LIMIT_RESULT}\n",
        offset=0,
        expected_stdout="120\n",
        expected_returncode=0,
    ),
    WaitCase(log=f"{LIMIT_RESULT}\n", offset=0, expected_stdout="1800\n", expected_returncode=0),
    WaitCase(log=f"{ALLOWED_EVENT}\n{OK_RESULT}\n", offset=0, expected_stdout="", expected_returncode=1),
    WaitCase(
        log=f"{REJECTED_PAST_EVENT}\n{LIMIT_RESULT}\n{OK_RESULT}\n",
        offset=117 + 1 + 128 + 1,
        expected_stdout="",
        expected_returncode=1,
    ),
]


@pytest.mark.parametrize("case", wait_cases)
def test_usage_limit_wait(tmp_path: pathlib.Path, case: WaitCase) -> None:
    """Docu"""
    result: subprocess.CompletedProcess[str] = _run_wait(tmp_path=tmp_path, log=case.log, offset=case.offset)
    assert result.stdout == case.expected_stdout
    assert result.returncode == case.expected_returncode


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_usage_limit_wait_runs_until_the_reset_plus_margin(tmp_path: pathlib.Path) -> None:
    """Docu"""
    resets_at: int = int(datetime.datetime.now(tz=datetime.UTC).timestamp()) + 3600
    event: str = (
        f'{{"type":"rate_limit_event","rate_limit_info":{{"status":"rejected","resetsAt":{resets_at}}}}}'
    )

    result: subprocess.CompletedProcess[str] = _run_wait(tmp_path=tmp_path, log=f"{event}\n", offset=0)
    assert int(result.stdout) == pytest.approx(3600 + 120, abs=5)
