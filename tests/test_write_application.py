"""Docu"""

import json
import pathlib
import shutil
import subprocess
import typing

import pydantic
import pytest

SCRIPTS: pathlib.Path = pathlib.Path(__file__).parent.parent / "scripts"
ORCHESTRATOR: pathlib.Path = pathlib.Path(__file__).parent.parent / "orchestrator"
SKILL_CALL: str = (
    '{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Skill",'
    ' "input": {"skill": "humanizer:humanizer"}}]}}'
)
SKILL_OK: str = (
    '{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1",'
    ' "content": "Launching skill: humanizer:humanizer"}]}}'
)
SKILL_ERROR: str = (
    '{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1",'
    ' "is_error": true, "content": "Unknown skill: humanizer:humanizer"}]}}'
)
NO_SKILL_CALL: str = (
    '{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Read",'
    ' "input": {"file_path": "MotLet_Acme_Data_Scientist.tex"}}]}}'
)
# The CLI may print a plain warning line into the stream-json log; the check must read past it.
NOT_JSON: str = "warning: plugin cache is stale"
LETTER: str = "\\subject{Data Scientist}\n\\opening{Dear Hiring Team,}\nbody\n\\closing{Kind regards,}\n"
FRAME_ERROR: str = (
    "the humanizer pass changed the letter outside its body (from the start through the \\opening line, from"
    " \\closing on): restore that part exactly as you wrote it"
)
# write_application.sh: exit 3 = setup or agent failed.
EXIT_AGENT_FAILED: int = 3
PAGE_ERROR: str = "letter PDF has 2 pages, the limit is 1: shorten the letter (now 520 words)"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_root(*, root: pathlib.Path) -> None:
    """Docu"""
    (root / "scripts").mkdir()
    shutil.copy2(SCRIPTS / "write_application.sh", root / "scripts" / "write_application.sh")
    shutil.copy2(SCRIPTS / "claude.sh", root / "scripts" / "claude.sh")
    (root / "orchestrator").mkdir()
    shutil.copy2(ORCHESTRATOR / "humanizer_prompt.md", root / "orchestrator" / "humanizer_prompt.md")
    (root / "orchestrator" / "writer_prompt.md").write_text("Write the letter.\n", encoding="utf-8")
    folder: pathlib.Path = root / "applications" / "Acme_Data_Scientist"
    (root / "letter.tex").write_text(LETTER, encoding="utf-8")
    # A page break in the .tex stands for a letter that no longer fits on one page.
    build_letter: pathlib.Path = root / "scripts" / "build_letter.sh"
    build_letter.write_text(
        "#!/bin/sh\n"
        'if grep -q newpage "$1"/MotLet_*.tex; then\n'
        f'    echo \'{{"errors": ["{PAGE_ERROR}"], "warnings": [], "words": 520, "pages": 2}}\'\n'
        "    exit 1\n"
        "fi\n"
        'echo \'{"errors": [], "warnings": [], "words": 400, "pages": 1}\'\n',
        encoding="utf-8",
    )
    build_letter.chmod(0o755)
    (root / "bin").mkdir()
    fake_uv: pathlib.Path = root / "bin" / "uv"
    fake_uv.write_text(
        "#!/bin/sh\n"
        'case "$2" in\n'
        f'    prepare-application) mkdir -p "{folder}"\n'
        f'        cp "{root}/letter.tex" "{folder}/MotLet_Acme_Data_Scientist.tex"\n'
        f'        echo \'{{"folder": "{folder}", "tex": "{folder}/MotLet_Acme_Data_Scientist.tex",'
        ' "ranked_job": {}}\' ;;\n'
        '    finish-application) echo \'{"errors": [], "warnings": []}\' ;;\n'
        "    *) echo '{}' ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    fake_claude: pathlib.Path = root / "bin" / "claude"
    fake_claude.write_text(
        "#!/bin/sh\n"
        'case " $* " in\n'
        '    *" stream-json "*)\n'
        f'        echo humanizer >> "{root}/claude.log"\n'
        f'        printf "%s\\n" "$@" > "{root}/humanizer_args.txt"\n'
        '        printf "%s\\n" "$FAKE_HUMANIZER_LOG"\n'
        '        sed "$FAKE_HUMANIZER_SED" MotLet_Acme_Data_Scientist.tex > edited.tex\n'
        "        mv edited.tex MotLet_Acme_Data_Scientist.tex\n"
        '        exit "${FAKE_HUMANIZER_STATUS:-0}" ;;\n'
        "    *)\n"
        f'        echo writer >> "{root}/claude.log"\n'
        "        printf '%s' '{\"session_id\": \"sess-1\",'\n"
        '        printf \'%s\' \' "structured_output": {"posting_status": "open"}}\' ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    fake_claude.chmod(0o755)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _run(
    *, root: pathlib.Path, humanizer_log: str, humanizer_sed: str, humanizer_status: int
) -> subprocess.CompletedProcess[str]:
    """Docu"""
    env: dict[str, str] = {
        "PATH": f"{root / 'bin'}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(root),
        "CLAUDE_BIN": str(root / "bin" / "claude"),
        "FAKE_HUMANIZER_LOG": humanizer_log,
        "FAKE_HUMANIZER_SED": humanizer_sed,
        "FAKE_HUMANIZER_STATUS": str(humanizer_status),
    }
    out: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", str(root / "scripts" / "write_application.sh"), "2026-12-23", "1"],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class HumanizerCase(typing.NamedTuple):
    """Docu"""

    humanizer_log: str
    humanizer_sed: str
    humanizer_status: int
    expected_returncode: int
    expected_claude_log: str
    expected_errors: list[str]


humanizer_cases: list[HumanizerCase] = [
    HumanizerCase(
        humanizer_log=f"{NOT_JSON}\n{SKILL_CALL}\n{SKILL_OK}",
        humanizer_sed="s/^body$/plainer body/",
        humanizer_status=0,
        expected_returncode=0,
        expected_claude_log="writer\nhumanizer\n",
        expected_errors=[],
    ),
    HumanizerCase(
        humanizer_log=f"{SKILL_CALL}\n{SKILL_OK}",
        humanizer_sed="s/^body/body \\\\newpage/",
        humanizer_status=0,
        expected_returncode=1,
        expected_claude_log="writer\nhumanizer\nwriter\nhumanizer\nwriter\nhumanizer\n",
        expected_errors=[PAGE_ERROR],
    ),
    HumanizerCase(
        humanizer_log=f"{SKILL_CALL}\n{SKILL_OK}",
        humanizer_sed="s/^\\\\subject{\\(.*\\)}$/\\\\subject{\\1 (all genders)}/",
        humanizer_status=0,
        expected_returncode=1,
        expected_claude_log="writer\nhumanizer\nwriter\nhumanizer\nwriter\nhumanizer\n",
        expected_errors=[FRAME_ERROR],
    ),
]


@pytest.mark.parametrize("case", humanizer_cases)
def test_letter_is_done_only_after_humanizer_and_a_passed_check(
    tmp_path: pathlib.Path, case: HumanizerCase
) -> None:
    """Docu"""
    _write_root(root=tmp_path)

    result: subprocess.CompletedProcess[str] = _run(
        root=tmp_path,
        humanizer_log=case.humanizer_log,
        humanizer_sed=case.humanizer_sed,
        humanizer_status=case.humanizer_status,
    )

    assert result.returncode == case.expected_returncode, result.stderr
    assert (tmp_path / "claude.log").read_text(encoding="utf-8") == case.expected_claude_log
    summary: dict[str, pydantic.JsonValue] = json.loads(result.stdout)
    assert summary["errors"] == case.expected_errors


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class HumanizerFailureCase(typing.NamedTuple):
    """Docu"""

    humanizer_log: str
    humanizer_status: int


humanizer_failure_cases: list[HumanizerFailureCase] = [
    HumanizerFailureCase(humanizer_log=NO_SKILL_CALL, humanizer_status=0),
    HumanizerFailureCase(humanizer_log=SKILL_CALL, humanizer_status=0),
    HumanizerFailureCase(humanizer_log=f"{SKILL_CALL}\n{SKILL_ERROR}", humanizer_status=0),
    HumanizerFailureCase(humanizer_log=f"{SKILL_CALL}\n{SKILL_OK}", humanizer_status=1),
]


@pytest.mark.parametrize("case", humanizer_failure_cases)
def test_humanizer_that_did_not_run_the_skill_is_an_agent_failure(
    tmp_path: pathlib.Path, case: HumanizerFailureCase
) -> None:
    """Docu"""
    _write_root(root=tmp_path)

    result: subprocess.CompletedProcess[str] = _run(
        root=tmp_path,
        humanizer_log=case.humanizer_log,
        humanizer_sed="s/^body$/plainer body/",
        humanizer_status=case.humanizer_status,
    )

    assert result.returncode == EXIT_AGENT_FAILED, result.stderr
    assert (tmp_path / "claude.log").read_text(encoding="utf-8") == "writer\nhumanizer\n"
    humanizer_log: pathlib.Path = (
        tmp_path / "logs" / "runs" / "manual_2026-12-23" / "writer_1.humanizer_0.log"
    )
    summary: dict[str, pydantic.JsonValue] = json.loads(result.stdout)
    assert summary["errors"] == [
        f"the humanizer step failed or did not run the skill humanizer:humanizer, see {humanizer_log}"
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_humanizer_gets_only_the_skill_read_and_edit_tools(tmp_path: pathlib.Path) -> None:
    """Docu"""
    _write_root(root=tmp_path)

    result: subprocess.CompletedProcess[str] = _run(
        root=tmp_path,
        humanizer_log=f"{SKILL_CALL}\n{SKILL_OK}",
        humanizer_sed="s/^body$/plainer body/",
        humanizer_status=0,
    )

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "humanizer_args.txt").read_text(encoding="utf-8").splitlines() == [
        "-p",
        "--model",
        "opus",
        "--fallback-model",
        "sonnet",
        "--output-format",
        "stream-json",
        "--verbose",
        "--tools",
        "Skill",
        "Read",
        "Edit",
        "--allowedTools",
        "Skill(humanizer:humanizer)",
        "Read",
        "Edit",
        "--permission-mode",
        "acceptEdits",
    ]
