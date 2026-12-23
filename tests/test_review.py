"""Docu"""

import datetime
import json
import pathlib
import typing
import unittest.mock

import loguru
import pypdf
import pytest

from bot.common import _config, _vocabulary
from bot.core import _applications, _review, _review_actions
from bot.model import _cv

TODAY: datetime.date = datetime.date(2026, 12, 20)
SEARCH_URL: str = (
    "https://www.linkedin.com/search/results/people/"
    "?keywords=Acme%20%28recruiter%20OR%20%22talent%20acquisition%22%29"
)
MASTER_TEX: str = (
    "\\documentclass[a4paper]{article}\n\\begin{document}\n\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
    "\\cvlead{Tools} Python | SQL\n\\end{cvblock}\n\\end{document}\n"
)
CV_CHANGES: str = json.dumps(
    {
        "keywords": ["Spark"],
        "changes": [
            {"action": "add", "term": "Spark", "group": "Tools", "evidence": "Spark"},
            {"action": "remove", "term": "SQL", "group": "Tools", "evidence": None},
        ],
    }
)
LATEXMK_OK: str = (
    'for last; do :; done\ncp "$last" "{root}/compiled.tex"\n'
    'cp "{root}/job_cv_fixture.pdf" "${{last%.tex}}.pdf"\n'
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
READY_TO_APPLY: _review.ReviewTick = _review.ReviewTick(
    job_id="li:1", review_action=_vocabulary.ReviewAction.ready_to_apply
)
WRITE_RECRUITER: _review.ReviewTick = _review.ReviewTick(
    job_id="li:1", review_action=_vocabulary.ReviewAction.write_recruiter
)
NOTIFIED: str = "-title\nPipeline\n-message\nReview: Fehler, siehe Log\n-group\npipeline\n"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_day(*, root: pathlib.Path, date: str, boxes: str) -> pathlib.Path:
    """Docu"""
    day_dir: pathlib.Path = root / "applications" / date
    folder: pathlib.Path = day_dir / "Acme_Data_Scientist"
    folder.mkdir(parents=True)
    job: dict[str, str] = {
        "job_id": "li:1",
        "source": "linkedin",
        "url": "https://www.linkedin.com/jobs/view/1/",
        "title": "Data Scientist",
        "company": "Acme",
        "posted_at": date,
        "scraped_at": f"{date}T08:00:00+01:00",
    }
    (folder / "job_posting.json").write_text(json.dumps(job), encoding="utf-8")
    (folder / "requirements.md").write_text(
        "- **How to apply:** portal https://careers.acme.com/jobs/123\n", encoding="utf-8"
    )
    (folder / "recruiter_message.txt").write_text("Hello, I applied for Data Scientist.", encoding="utf-8")
    (day_dir / "review.md").write_text(
        f"# Review {date}\n\n## 1. Acme: Data Scientist (score 81)\n\n<!-- job_id: li:1 -->\n{boxes}",
        encoding="utf-8",
    )
    return folder


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_cv_files(
    *, root: pathlib.Path, folder: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> pathlib.Path:
    """Docu"""
    (root / "resources" / "cv").mkdir(parents=True)
    (root / "resources" / "cv" / "CV.tex").write_text(MASTER_TEX, encoding="utf-8")
    write_blank_pdf(path=root / "job_cv_fixture.pdf", pages=3)
    (folder / "cv_changes.json").write_text(CV_CHANGES, encoding="utf-8")
    write_blank_pdf(path=folder / "MotLet_Acme_Data_Scientist.pdf", pages=1)
    write_blank_pdf(path=folder / "CV.pdf", pages=2)
    write_blank_pdf(path=folder / "Degree.pdf", pages=1)
    writer: pypdf.PdfWriter = pypdf.PdfWriter()
    writer.append(folder / "MotLet_Acme_Data_Scientist.pdf", outline_item="MotLet_Acme_Data_Scientist")
    writer.append(folder / "CV.pdf", outline_item="CV")
    writer.append(folder / "Degree.pdf", outline_item="Degree")
    merged: pathlib.Path = folder / "Application_Acme_Data_Scientist_merged.pdf"
    writer.write(merged)
    return merged


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_watcher(*, root: pathlib.Path, latexmk: str = LATEXMK_OK) -> _review_actions.ReviewWatcher:
    """Docu"""
    fake_latexmk: pathlib.Path = root / "fake_latexmk"
    fake_latexmk.write_text(f"#!/bin/sh\n{latexmk.format(root=root)}", encoding="utf-8")
    fake_latexmk.chmod(0o755)
    opener: pathlib.Path = root / "fake_open"
    opener.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{root}/opened.log"\n', encoding="utf-8")
    opener.chmod(0o755)
    clipboard: pathlib.Path = root / "fake_pbcopy"
    clipboard.write_text(f'#!/bin/sh\ncat >> "{root}/clipboard.txt"\n', encoding="utf-8")
    clipboard.chmod(0o755)
    (root / "bin").mkdir(exist_ok=True)
    notifier: pathlib.Path = root / "bin" / "terminal-notifier"
    notifier.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{root}/notified.log"\n', encoding="utf-8")
    notifier.chmod(0o755)
    out: _review_actions.ReviewWatcher = _review_actions.ReviewWatcher(
        root=root,
        today=TODAY,
        application=APPLICATION,
        opener=[str(opener)],
        clipboard=[str(clipboard)],
        latexmk=[str(fake_latexmk)],
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_ready_to_apply_builds_job_cv_and_merged_pdf_then_opens_folder_and_apply_url(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path,
        date="2026-12-20",
        boxes="- [x] CV add: Spark\n- [ ] CV remove: SQL\n- [x] ready to apply\n- [ ] write recruiter\n",
    )
    merged: pathlib.Path = _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    assert len(pypdf.PdfReader(merged).pages) == 1 + 2 + 1

    _build_watcher(root=tmp_path).run()

    job_cv_tex: str = (
        "\\documentclass[a4paper]{article}\n\\begin{document}\n\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
        "\\cvlead{Tools} Python | SQL | Spark\n\\end{cvblock}\n\\end{document}\n"
    )
    assert (tmp_path / "compiled.tex").read_text(encoding="utf-8") == job_cv_tex
    assert (folder / "Job_CV.tex").read_text(encoding="utf-8") == job_cv_tex
    merged_reader: pypdf.PdfReader = pypdf.PdfReader(merged)
    assert [item.title for item in merged_reader.outline] == [
        "MotLet_Acme_Data_Scientist",
        "Job_CV",
        "Degree",
    ]
    assert len(merged_reader.pages) == 1 + 3 + 1
    opened: str = (tmp_path / "opened.log").read_text(encoding="utf-8")
    assert opened == f"{folder}\nhttps://careers.acme.com/jobs/123\n"
    assert not (tmp_path / "clipboard.txt").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_cv_without_ticked_cv_changes_is_the_master_cv(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path,
        date="2026-12-20",
        boxes="- [ ] CV add: Spark\n- [ ] CV remove: SQL\n- [x] ready to apply\n- [ ] write recruiter\n",
    )
    _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)

    _build_watcher(root=tmp_path).run()

    assert (tmp_path / "compiled.tex").read_text(encoding="utf-8") == MASTER_TEX


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_cv_of_a_folder_from_before_a_master_cv_update_starts_from_its_master_cv_copy(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path,
        date="2026-12-20",
        boxes="- [ ] CV add: Spark\n- [ ] CV remove: SQL\n- [x] ready to apply\n",
    )
    _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    old_master_tex: str = MASTER_TEX.replace("Python | SQL", "Python | SQL | Fortran")
    (folder / "Master_CV.tex").write_text(old_master_tex, encoding="utf-8")

    _build_watcher(root=tmp_path).run()

    assert (tmp_path / "compiled.tex").read_text(encoding="utf-8") == old_master_tex


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_cv_of_a_folder_without_master_cv_copy_starts_from_the_current_master_cv_and_logs_it(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path,
        date="2026-12-20",
        boxes="- [ ] CV add: Spark\n- [ ] CV remove: SQL\n- [x] ready to apply\n",
    )
    _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    assert not (folder / "Master_CV.tex").exists()
    warnings: list[str] = []
    sink_id: int = loguru.logger.add(warnings.append, level="WARNING", format="{message}")

    _build_watcher(root=tmp_path).run()

    loguru.logger.remove(sink_id)
    assert (tmp_path / "compiled.tex").read_text(encoding="utf-8") == MASTER_TEX
    assert warnings == [f"no Master_CV.tex in {folder}: the Job CV starts from the current Master CV\n"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_job_cv_build_opens_nothing_and_keeps_the_merged_pdf(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path, date="2026-12-20", boxes="- [x] CV add: Spark\n- [x] ready to apply\n"
    )
    merged: pathlib.Path = _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)

    watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path, latexmk=LATEXMK_FAIL)
    with unittest.mock.patch.dict("os.environ", {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}):
        watcher.run()

    assert not (tmp_path / "opened.log").exists()
    assert len(pypdf.PdfReader(merged).pages) == 1 + 2 + 1
    assert not (folder / "Job_CV.tex").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_write_recruiter_copies_message_and_opens_people_search(tmp_path: pathlib.Path) -> None:
    """Docu"""
    _write_day(root=tmp_path, date="2026-12-20", boxes="- [ ] ready to apply\n- [x] write recruiter\n")

    _build_watcher(root=tmp_path).run()

    assert (tmp_path / "clipboard.txt").read_text(encoding="utf-8") == "Hello, I applied for Data Scientist."
    assert (tmp_path / "opened.log").read_text(encoding="utf-8") == f"{SEARCH_URL}\n"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_a_tick_acts_once_even_after_untick_and_tick(tmp_path: pathlib.Path) -> None:
    """Docu"""
    _write_day(root=tmp_path, date="2026-12-20", boxes="- [ ] ready to apply\n- [x] write recruiter\n")
    watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path)
    watcher.run()
    review_file: pathlib.Path = tmp_path / "applications" / "2026-12-20" / "review.md"
    ticked_text: str = review_file.read_text(encoding="utf-8")
    review_file.write_text(ticked_text.replace("[x]", "[ ]"), encoding="utf-8")
    watcher.run()
    review_file.write_text(ticked_text, encoding="utf-8")

    watcher.run()

    assert (tmp_path / "opened.log").read_text(encoding="utf-8") == f"{SEARCH_URL}\n"
    assert (tmp_path / "clipboard.txt").read_text(encoding="utf-8") == "Hello, I applied for Data Scientist."


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_review_file_of_the_seventh_day_back_still_acts(tmp_path: pathlib.Path) -> None:
    """Docu"""
    assert TODAY - datetime.timedelta(days=6) == datetime.date(2026, 12, 14)
    _write_day(root=tmp_path, date="2026-12-14", boxes="- [ ] ready to apply\n- [x] write recruiter\n")

    _build_watcher(root=tmp_path).run()

    assert (tmp_path / "opened.log").read_text(encoding="utf-8") == f"{SEARCH_URL}\n"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_review_file_older_than_seven_days_acts_no_more(tmp_path: pathlib.Path) -> None:
    """Docu"""
    _write_day(root=tmp_path, date="2026-12-13", boxes="- [x] ready to apply\n- [x] write recruiter\n")

    _build_watcher(root=tmp_path).run()

    assert not (tmp_path / "opened.log").exists()
    assert not (tmp_path / "clipboard.txt").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_section_lists_cv_changes_ticked_unless_rejected_with_diff_and_keyword_score() -> None:
    """Docu"""
    entry: _review.ReviewEntry = _review.ReviewEntry(
        rank=1,
        company="Acme",
        position="Data Scientist",
        score=81,
        job_id="li:1",
        folder_name="Acme_Data_Scientist",
        cv_changes=[
            _cv.CVChange(
                action=_vocabulary.CVChangeAction.add,
                term="Apache Airflow",
                group="Tools",
                evidence="Airflow",
            ),
            _cv.CVChange(
                action=_vocabulary.CVChangeAction.remove, term="Fortran", group="Tools", evidence=None
            ),
        ],
        keyword_score=_cv.KeywordScore(
            keywords=["Python", "Airflow"],
            before=0.5,
            after=1.0,
            missing_before=["Airflow"],
            missing_after=[],
        ),
    )
    rejected: frozenset[_review.CVChangeTick] = frozenset(
        [_review.CVChangeTick(job_id="li:1", action=_vocabulary.CVChangeAction.remove, term="Fortran")]
    )

    section: str = entry.build_section(ticks=frozenset(), rejected=rejected)

    assert section == (
        "## 1. Acme: Data Scientist (score 81)\n\n<!-- job_id: li:1 -->\n"
        "[Folder](Acme_Data_Scientist/)\n"
        "[CV diff](Acme_Data_Scientist/CV_diff.pdf), Keyword Score 50% before, 100% after"
        " all proposed CV Changes\n\n"
        "- [x] CV add: Apache Airflow\n- [ ] CV remove: Fortran\n"
        "- [ ] ready to apply\n- [ ] write recruiter\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_rejected_cv_changes_are_the_unticked_cv_boxes() -> None:
    """Docu"""
    text: str = (
        "<!-- job_id: li:1 -->\n- [x] CV add: Apache Airflow\n- [ ] CV remove: Fortran\n"
        "- [ ] ready to apply\n"
        "<!-- job_id: li:2 -->\n- [ ] CV add: Spark & Streaming\n"
    )

    rejected: frozenset[_review.CVChangeTick] = _review.search_rejected_cv_changes(text=text)

    assert rejected == frozenset(
        [
            _review.CVChangeTick(job_id="li:1", action=_vocabulary.CVChangeAction.remove, term="Fortran"),
            _review.CVChangeTick(
                job_id="li:2", action=_vocabulary.CVChangeAction.add, term="Spark & Streaming"
            ),
        ]
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_tick_is_recorded_notifies_once_and_the_other_tick_still_acts(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path,
        date="2026-12-20",
        boxes="- [x] CV add: Spark\n- [x] ready to apply\n- [x] write recruiter\n",
    )
    _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path, latexmk=LATEXMK_FAIL)

    with unittest.mock.patch.dict("os.environ", {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}):
        watcher.run()
        watcher.run()

    record: _review_actions.TickRecord = _review_actions.TickRecord.from_file(
        path=tmp_path / "logs" / "review_done" / "2026-12-20.json"
    )
    assert record == _review_actions.TickRecord(
        done=frozenset([WRITE_RECRUITER]), failed=frozenset([READY_TO_APPLY])
    )
    assert (tmp_path / "clipboard.txt").read_text(encoding="utf-8") == "Hello, I applied for Data Scientist."
    assert (tmp_path / "opened.log").read_text(encoding="utf-8") == f"{SEARCH_URL}\n"
    assert (tmp_path / "notified.log").read_text(encoding="utf-8") == NOTIFIED


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_tick_acts_again_after_untick_and_tick(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path, date="2026-12-20", boxes="- [x] CV add: Spark\n- [x] ready to apply\n"
    )
    _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    failing_watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path, latexmk=LATEXMK_FAIL)
    with unittest.mock.patch.dict("os.environ", {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}):
        failing_watcher.run()
    review_file: pathlib.Path = tmp_path / "applications" / "2026-12-20" / "review.md"
    ticked_text: str = review_file.read_text(encoding="utf-8")
    review_file.write_text(ticked_text.replace("[x] ready", "[ ] ready"), encoding="utf-8")
    watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path)
    watcher.run()
    review_file.write_text(ticked_text, encoding="utf-8")

    watcher.run()

    opened: str = (tmp_path / "opened.log").read_text(encoding="utf-8")
    assert opened == f"{folder}\nhttps://careers.acme.com/jobs/123\n"
    record: _review_actions.TickRecord = _review_actions.TickRecord.from_file(
        path=tmp_path / "logs" / "review_done" / "2026-12-20.json"
    )
    assert record == _review_actions.TickRecord(done=frozenset([READY_TO_APPLY]), failed=frozenset())


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_tick_of_a_job_without_folder_fails_and_a_later_day_still_acts(tmp_path: pathlib.Path) -> None:
    """Docu"""
    earlier_day: pathlib.Path = tmp_path / "applications" / "2026-12-19"
    earlier_day.mkdir(parents=True)
    (earlier_day / "review.md").write_text("<!-- job_id: li:9 -->\n- [x] ready to apply\n", encoding="utf-8")
    _write_day(root=tmp_path, date="2026-12-20", boxes="- [ ] ready to apply\n- [x] write recruiter\n")
    watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path)

    with unittest.mock.patch.dict("os.environ", {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}):
        watcher.run()

    record: _review_actions.TickRecord = _review_actions.TickRecord.from_file(
        path=tmp_path / "logs" / "review_done" / "2026-12-19.json"
    )
    assert record == _review_actions.TickRecord(
        done=frozenset(),
        failed=frozenset(
            [_review.ReviewTick(job_id="li:9", review_action=_vocabulary.ReviewAction.ready_to_apply)]
        ),
    )
    assert (tmp_path / "opened.log").read_text(encoding="utf-8") == f"{SEARCH_URL}\n"
    assert (tmp_path / "notified.log").read_text(encoding="utf-8") == NOTIFIED


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_write_recruiter_without_recruiter_message_fails_and_copies_nothing(tmp_path: pathlib.Path) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(
        root=tmp_path, date="2026-12-20", boxes="- [ ] ready to apply\n- [x] write recruiter\n"
    )
    (folder / "recruiter_message.txt").unlink()
    watcher: _review_actions.ReviewWatcher = _build_watcher(root=tmp_path)

    with unittest.mock.patch.dict("os.environ", {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"}):
        watcher.run()

    record: _review_actions.TickRecord = _review_actions.TickRecord.from_file(
        path=tmp_path / "logs" / "review_done" / "2026-12-20.json"
    )
    assert record == _review_actions.TickRecord(done=frozenset(), failed=frozenset([WRITE_RECRUITER]))
    assert not (tmp_path / "clipboard.txt").exists()
    assert not (tmp_path / "opened.log").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_merged_pdf_rebuild_runs_again_with_the_job_cv(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(root=tmp_path, date="2026-12-20", boxes="")
    merged: pathlib.Path = _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    write_blank_pdf(path=folder / "Job_CV.pdf", pages=3)
    _applications.rebuild_merged_pdf_with_job_cv(folder=folder, application=APPLICATION)

    _applications.rebuild_merged_pdf_with_job_cv(folder=folder, application=APPLICATION)

    merged_reader: pypdf.PdfReader = pypdf.PdfReader(merged)
    assert [item.title for item in merged_reader.outline] == [
        "MotLet_Acme_Data_Scientist",
        "Job_CV",
        "Degree",
    ]
    assert len(merged_reader.pages) == 1 + 3 + 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_merged_pdf_rebuild_above_the_posting_size_limit_raises(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    folder: pathlib.Path = _write_day(root=tmp_path, date="2026-12-20", boxes="")
    _write_cv_files(root=tmp_path, folder=folder, write_blank_pdf=write_blank_pdf)
    write_blank_pdf(path=folder / "Job_CV.pdf", pages=3)
    (folder / "requirements.md").write_text("- Size limit: 0.0001 MB\n", encoding="utf-8")

    with pytest.raises(RuntimeError) as exc_info:
        _applications.rebuild_merged_pdf_with_job_cv(folder=folder, application=APPLICATION)
    assert "the posting allows 0.0001 MB" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_unticked_cv_change_with_a_padded_term_is_rejected() -> None:
    """Docu"""
    change: _cv.CVChange = _cv.CVChange.model_validate(
        {"action": "remove", "term": "Fortran ", "group": "Tools", "evidence": None}
    )
    entry: _review.ReviewEntry = _review.ReviewEntry(
        rank=1,
        company="Acme",
        position="Data Scientist",
        score=81,
        job_id="li:1",
        folder_name="Acme_Data_Scientist",
        cv_changes=[change],
        keyword_score=None,
    )
    section: str = entry.build_section(ticks=frozenset(), rejected=frozenset())

    rejected: frozenset[_review.CVChangeTick] = _review.search_rejected_cv_changes(
        text=section.replace("- [x] CV remove", "- [ ] CV remove")
    )

    expected: _review.CVChangeTick = _review.CVChangeTick(
        job_id="li:1", action=_vocabulary.CVChangeAction.remove, term="Fortran"
    )
    assert rejected == frozenset([expected])
    assert _review.CVChangeTick.from_change(job_id="li:1", change=change) == expected
