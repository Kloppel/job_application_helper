"""Docu"""

import datetime
import json
import pathlib
import shutil
import subprocess
import typing
import unittest.mock

import pydantic
import pypdf
import pytest

from bot.common import _config, _paths
from bot.core import _master_cv, _review_actions
from bot.model import _report

TODAY: datetime.date = datetime.date(2026, 12, 20)
MASTER_TEX: str = (
    "\\documentclass[a4paper]{article}\n\\begin{document}\n\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
    "\\cvlead{Tools} Python | SQL\n\\end{cvblock}\n\\end{document}\n"
)
PROFILE: str = "# Profile\n\nUsed Apache Spark for 3 years.\n"
PROPOSAL: str = json.dumps(
    {
        "keywords": ["Spark", "Docker", "Python"],
        "changes": [
            {"action": "add", "term": "Spark", "group": "Tools", "evidence": "Used Apache Spark"},
            {
                "action": "remove",
                "term": "SQL",
                "group": "Tools",
                "evidence": None,
                "reason": "SQL is listed twice in the Master CV",
            },
        ],
    }
)
REVIEW_TEXT: str = (
    "# Master CV review\n\n"
    f"{_master_cv.INTRO}\n\n"
    "[CV diff](CV_diff.pdf), Keyword Score 33% before, 67% after all proposed CV Changes\n\n"
    "- [x] CV add: Spark\n"
    '  Evidence: "Used Apache Spark"\n'
    "- [x] CV remove: SQL\n"
    '  Reason: "SQL is listed twice in the Master CV"\n'
    "\n- [ ] apply to Master CV\n"
)
LATEXMK_OK: str = (
    'for last; do :; done\ncp "$last" "{root}/compiled.tex"\n'
    'cp "{root}/cv_fixture.pdf" "${{last%.tex}}.pdf"\n'
)
LATEXMK_FAIL: str = "exit 1\n"
APPLICATION: _config.ApplicationSettings = _config.ApplicationSettings(
    default_documents=["CV.pdf", "Degree.pdf"],
    never_attach=[],
    template_leftovers=[],
    max_merged_mb=5.0,
    min_words=20,
    max_pages=2,
    cv_skills_section="SKILLS",
    tex_bin=pathlib.Path("/Library/TeX/texbin"),
)
NOTIFIED: str = "-title\nPipeline\n-message\nReview: Fehler, siehe Log\n-group\npipeline\n"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_root(*, root: pathlib.Path, write_blank_pdf: typing.Callable[..., None]) -> _paths.Paths:
    """Docu"""
    (root / "resources" / "cv").mkdir(parents=True)
    (root / "resources" / "cv" / "CV.tex").write_text(MASTER_TEX, encoding="utf-8")
    write_blank_pdf(path=root / "resources" / "CV.pdf", pages=1)
    write_blank_pdf(path=root / "cv_fixture.pdf", pages=2)
    (root / "data").mkdir()
    (root / "data" / "profile.md").write_text(PROFILE, encoding="utf-8")
    (root / "proposal.json").write_text(PROPOSAL, encoding="utf-8")
    out: _paths.Paths = _paths.Paths(root=root, date=TODAY)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_fake_latexmk(*, root: pathlib.Path, latexmk: str) -> list[str]:
    """Docu"""
    fake_latexmk: pathlib.Path = root / "fake_latexmk"
    fake_latexmk.write_text(f"#!/bin/sh\n{latexmk.format(root=root)}", encoding="utf-8")
    fake_latexmk.chmod(0o755)
    out: list[str] = [str(fake_latexmk)]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _propose(*, paths: _paths.Paths) -> _report.CheckReport:
    """Docu"""
    out: _report.CheckReport = _master_cv.propose_master_cv_review(
        paths=paths,
        application=APPLICATION,
        proposal=paths.root / "proposal.json",
        latexmk=_write_fake_latexmk(root=paths.root, latexmk=LATEXMK_OK),
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_existing_folder(*, root: pathlib.Path) -> pathlib.Path:
    """Docu"""
    folder: pathlib.Path = root / "applications" / "2026-12-19" / "Acme_Data_Scientist"
    folder.mkdir(parents=True)
    (folder / "job_posting.json").write_text("{}", encoding="utf-8")
    return folder


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_watcher(*, root: pathlib.Path, latexmk: str) -> _review_actions.ReviewWatcher:
    """Docu"""
    (root / "bin").mkdir(exist_ok=True)
    notifier: pathlib.Path = root / "bin" / "terminal-notifier"
    notifier.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{root}/notified.log"\n', encoding="utf-8")
    notifier.chmod(0o755)
    out: _review_actions.ReviewWatcher = _review_actions.ReviewWatcher(
        root=root,
        today=TODAY,
        application=APPLICATION,
        latexmk=_write_fake_latexmk(root=root, latexmk=latexmk),
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _tick_apply(*, paths: _paths.Paths, review_text: str) -> None:
    """Docu"""
    ticked: str = review_text.replace("- [ ] apply to Master CV", "- [x] apply to Master CV")
    paths.master_cv_review_file().write_text(ticked, encoding="utf-8")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_proposal_writes_review_file_with_ticked_cv_changes_diff_pdf_and_keyword_score(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_root(root=tmp_path, write_blank_pdf=write_blank_pdf)

    report: _report.CheckReport = _propose(paths=paths)

    assert report == _report.CheckReport(errors=[], warnings=[])
    assert paths.master_cv_review_file().read_text(encoding="utf-8") == REVIEW_TEXT
    review_dir: pathlib.Path = paths.master_cv_review_file().parent
    assert len(pypdf.PdfReader(review_dir / "CV_diff.pdf").pages) == 2
    assert "\\sout{SQL}" in (tmp_path / "compiled.tex").read_text(encoding="utf-8")
    score: dict[str, pydantic.JsonValue] = json.loads(
        (review_dir / "keyword_score.json").read_text(encoding="utf-8")
    )
    assert score["missing_after"] == ["Docker"]
    assert (tmp_path / "resources" / "cv" / "CV.tex").read_text(encoding="utf-8") == MASTER_TEX


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_proposal_with_an_unbacked_term_is_rejected_and_writes_no_review_file(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_root(root=tmp_path, write_blank_pdf=write_blank_pdf)
    unbacked: str = PROPOSAL.replace("Used Apache Spark", "Kubernetes expert")
    (tmp_path / "proposal.json").write_text(unbacked, encoding="utf-8")
    assert "Kubernetes expert" not in PROFILE

    report: _report.CheckReport = _propose(paths=paths)

    assert report.errors == [
        "CV change 'Spark': the evidence is not a quote from data/profile.md: 'Kubernetes expert'"
    ]
    assert not paths.master_cv_review_file().exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_proposal_removing_a_term_without_a_reason_is_rejected_and_writes_no_review_file(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_root(root=tmp_path, write_blank_pdf=write_blank_pdf)
    without_reason: str = PROPOSAL.replace('"SQL is listed twice in the Master CV"', "null")
    (tmp_path / "proposal.json").write_text(without_reason, encoding="utf-8")
    assert '"reason": null' in without_reason

    report: _report.CheckReport = _propose(paths=paths)

    assert report.errors == ["CV change 'SQL': a removal in the Master CV needs a reason"]
    assert not paths.master_cv_review_file().exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_apply_backs_up_then_replaces_master_cv_with_the_ticked_changes_once(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_root(root=tmp_path, write_blank_pdf=write_blank_pdf)
    _propose(paths=paths)
    _tick_apply(paths=paths, review_text=REVIEW_TEXT.replace("- [x] CV remove: SQL", "- [ ] CV remove: SQL"))
    folder: pathlib.Path = _write_existing_folder(root=tmp_path)

    _build_watcher(root=tmp_path, latexmk=LATEXMK_OK).run()

    new_tex: str = MASTER_TEX.replace("Python | SQL", "Python | SQL | Spark")
    assert (tmp_path / "resources" / "cv" / "CV.tex").read_text(encoding="utf-8") == new_tex
    assert (tmp_path / "compiled.tex").read_text(encoding="utf-8") == new_tex
    assert len(pypdf.PdfReader(tmp_path / "resources" / "CV.pdf").pages) == 2
    backups: list[pathlib.Path] = sorted((tmp_path / "logs" / "cv_backups").glob("*/*"))
    assert [backup.name for backup in backups] == ["CV.pdf", "CV.tex"]
    assert len(pypdf.PdfReader(backups[0]).pages) == 1
    assert backups[1].read_text(encoding="utf-8") == MASTER_TEX
    assert not (folder / "Master_CV.tex").exists()

    (tmp_path / "resources" / "cv" / "CV.tex").write_text(MASTER_TEX, encoding="utf-8")
    _build_watcher(root=tmp_path, latexmk=LATEXMK_OK).run()

    assert (tmp_path / "resources" / "cv" / "CV.tex").read_text(encoding="utf-8") == MASTER_TEX


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_unticked_apply_box_changes_nothing(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_root(root=tmp_path, write_blank_pdf=write_blank_pdf)
    _propose(paths=paths)
    (tmp_path / "compiled.tex").unlink()

    _build_watcher(root=tmp_path, latexmk=LATEXMK_OK).run()

    assert (tmp_path / "resources" / "cv" / "CV.tex").read_text(encoding="utf-8") == MASTER_TEX
    assert not (tmp_path / "compiled.tex").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_compile_keeps_the_master_cv_notifies_and_acts_again_after_untick_and_tick(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_root(root=tmp_path, write_blank_pdf=write_blank_pdf)
    _propose(paths=paths)
    _tick_apply(paths=paths, review_text=REVIEW_TEXT)

    with unittest.mock.patch.dict("os.environ", {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}):
        _build_watcher(root=tmp_path, latexmk=LATEXMK_FAIL).run()
        _build_watcher(root=tmp_path, latexmk=LATEXMK_FAIL).run()

    assert (tmp_path / "resources" / "cv" / "CV.tex").read_text(encoding="utf-8") == MASTER_TEX
    assert len(pypdf.PdfReader(tmp_path / "resources" / "CV.pdf").pages) == 1
    assert sorted(path.name for path in (tmp_path / "resources").iterdir()) == ["CV.pdf", "cv"]
    assert (tmp_path / "notified.log").read_text(encoding="utf-8") == NOTIFIED

    paths.master_cv_review_file().write_text(REVIEW_TEXT, encoding="utf-8")
    _build_watcher(root=tmp_path, latexmk=LATEXMK_OK).run()
    _tick_apply(paths=paths, review_text=REVIEW_TEXT)
    _build_watcher(root=tmp_path, latexmk=LATEXMK_OK).run()

    new_tex: str = MASTER_TEX.replace("Python | SQL", "Python | Spark")
    assert (tmp_path / "resources" / "cv" / "CV.tex").read_text(encoding="utf-8") == new_tex


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MasterCVShCase(typing.NamedTuple):
    """Docu"""

    claude_answer: str
    claude_exit: int
    reviews: list[str]
    expected_returncode: int
    expected_claude_log: str
    expected_review_calls: int


ANSWER_WITH_SESSION: str = '{"session_id": "sess-1", "structured_output": {"keywords": [], "changes": []}}'
ANSWER_WITHOUT_SESSION: str = '{"structured_output": {"keywords": [], "changes": []}}'
CHECK_FAILED: str = """echo '{"errors": ["CV change x: no evidence"], "warnings": []}'; exit 1"""
CHECK_PASSED: str = """echo '{"errors": [], "warnings": []}'; exit 0"""
REVIEW_CRASHED: str = "echo Traceback >&2; exit 1"

master_cv_sh_cases: list[MasterCVShCase] = [
    MasterCVShCase(
        claude_answer=ANSWER_WITH_SESSION,
        claude_exit=0,
        reviews=[CHECK_FAILED, CHECK_PASSED],
        expected_returncode=0,
        expected_claude_log="call\nresume:sess-1\ncall\n",
        expected_review_calls=2,
    ),
    MasterCVShCase(
        claude_answer=ANSWER_WITH_SESSION,
        claude_exit=1,
        reviews=[],
        expected_returncode=3,
        expected_claude_log="call\n",
        expected_review_calls=0,
    ),
    MasterCVShCase(
        claude_answer=ANSWER_WITH_SESSION,
        claude_exit=0,
        reviews=[REVIEW_CRASHED],
        expected_returncode=3,
        expected_claude_log="call\n",
        expected_review_calls=1,
    ),
    MasterCVShCase(
        claude_answer=ANSWER_WITHOUT_SESSION,
        claude_exit=0,
        reviews=[CHECK_FAILED],
        expected_returncode=3,
        expected_claude_log="call\n",
        expected_review_calls=1,
    ),
    MasterCVShCase(
        claude_answer=ANSWER_WITH_SESSION,
        claude_exit=0,
        reviews=[CHECK_FAILED, CHECK_FAILED, CHECK_FAILED],
        expected_returncode=1,
        expected_claude_log="call\nresume:sess-1\ncall\nresume:sess-1\ncall\n",
        expected_review_calls=3,
    ),
]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_master_cv_sh_root(*, root: pathlib.Path, reviews: list[str]) -> None:
    """Docu"""
    scripts: pathlib.Path = pathlib.Path(__file__).parent.parent / "scripts"
    (root / "scripts").mkdir()
    shutil.copy2(scripts / "master_cv.sh", root / "scripts" / "master_cv.sh")
    shutil.copy2(scripts / "claude.sh", root / "scripts" / "claude.sh")
    (root / "orchestrator").mkdir()
    (root / "orchestrator" / "master_cv_prompt.md").write_text("Propose CV Changes.\n", encoding="utf-8")
    (root / "bin").mkdir()
    fake_uv: pathlib.Path = root / "bin" / "uv"
    fake_uv.write_text(
        "#!/bin/sh\n"
        'if [ "$2" = python ]; then echo "{}"; exit 0; fi\n'
        f'echo review >> "{root}/review.log"\n'
        f'n=$(wc -l < "{root}/review.log" | tr -d " ")\n'
        f'. "{root}/review_$n.sh"\n',
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    fake_claude: pathlib.Path = root / "bin" / "claude"
    fake_claude.write_text(
        "#!/bin/sh\n"
        'prev=""\n'
        'prompt=""\n'
        "variadic=0\n"
        'for arg in "$@"; do\n'
        '    case "$prev" in\n'
        f'        --resume) echo "resume:$arg" >> "{root}/claude.log"; prev=""; continue ;;\n'
        '        --model|--fallback-model|--output-format|--json-schema|--session-id) prev=""; continue ;;\n'
        "    esac\n"
        '    case "$arg" in\n'
        "        --tools|--allowedTools|--add-dir) variadic=1 ;;\n"
        "        -*) variadic=0 ;;\n"
        '        *) [ "$variadic" = 1 ] || prompt="$arg" ;;\n'
        "    esac\n"
        '    prev="$arg"\n'
        "done\n"
        'if [ -z "$prompt" ] && [ -z "$(cat)" ]; then\n'
        '    echo "Error: Input must be provided either through stdin or as a prompt argument'
        ' when using --print" >&2\n'
        "    exit 1\n"
        "fi\n"
        f'echo call >> "{root}/claude.log"\n'
        'printf "%s" "$FAKE_CLAUDE_ANSWER"\n'
        'exit "$FAKE_CLAUDE_EXIT"\n',
        encoding="utf-8",
    )
    fake_claude.chmod(0o755)
    (root / "review.log").touch()
    for number, review in enumerate(reviews, start=1):
        (root / f"review_{number}.sh").write_text(f"{review}\n", encoding="utf-8")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.mark.parametrize("case", master_cv_sh_cases)
def test_master_cv_sh_fix_rounds_and_failures(tmp_path: pathlib.Path, case: MasterCVShCase) -> None:
    """Docu"""
    _write_master_cv_sh_root(root=tmp_path, reviews=case.reviews)
    env: dict[str, str] = {
        "PATH": f"{tmp_path / 'bin'}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "CLAUDE_BIN": str(tmp_path / "bin" / "claude"),
        "FAKE_CLAUDE_ANSWER": case.claude_answer,
        "FAKE_CLAUDE_EXIT": str(case.claude_exit),
    }

    result: subprocess.CompletedProcess[str] = subprocess.run(
        ["bash", str(tmp_path / "scripts" / "master_cv.sh")],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == case.expected_returncode, result.stderr
    assert (tmp_path / "claude.log").read_text(encoding="utf-8") == case.expected_claude_log
    review_calls: list[str] = (tmp_path / "review.log").read_text(encoding="utf-8").splitlines()
    assert len(review_calls) == case.expected_review_calls
