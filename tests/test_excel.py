"""Docu"""

import datetime
import json
import pathlib
import shutil
import typing

import openpyxl
import openpyxl.worksheet.datavalidation
import openpyxl.worksheet.worksheet
import pytest

from bot.common import _paths
from bot.core import _excel, _status_mail_apply
from bot.model import _applied, _job, _report, _status_mail

HEADERS: list[str] = [
    "date",
    "rank",
    "score",
    "company",
    "position",
    "location",
    "workplace_type",
    "posted_at",
    "linkedin_url",
    "apply_url",
    "deadline",
    "submission_format",
    "application_folder",
    "reasoning",
    "status",
    "notes",
    "job_id",
    "slot",
]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _row(*, date: str, job_id: str, status: str, notes: str | None) -> list[str | int | None]:
    """Docu"""
    out: list[str | int | None] = [
        date,
        1,
        70,
        "Oldco",
        "Analyst",
        None,
        None,
        date,
        None,
        None,
        None,
        None,
        None,
        "old reasoning",
        status,
        notes,
        job_id,
        "top",
    ]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_workbook(
    *,
    path: pathlib.Path,
    current: list[list[str | int | None]],
    archive: list[list[str | int | None]],
    headers: list[str] = HEADERS,
) -> None:
    """Docu"""
    workbook: openpyxl.Workbook = openpyxl.Workbook()
    current_sheet: openpyxl.worksheet.worksheet.Worksheet = workbook.active
    current_sheet.title = "Current"
    current_sheet.append(headers)
    for row in current:
        current_sheet.append(row)
    archive_sheet: openpyxl.worksheet.worksheet.Worksheet = workbook.create_sheet("Archive")
    archive_sheet.append(headers)
    for row in archive:
        archive_sheet.append(row)
    workbook.save(path)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_run(*, root: pathlib.Path, date: str, job_id: str) -> _paths.Paths:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=root, date=datetime.date.fromisoformat(date))
    job: dict[str, str | None] = {
        "job_id": job_id,
        "source": "linkedin",
        "url": f"https://www.linkedin.com/jobs/view/{job_id[3:]}/",
        "title": "Data Scientist",
        "company": "Acme",
        "posted_at": date,
        "scraped_at": f"{date}T08:00:00+01:00",
        "external_apply_url": "https://acme.example.com/",
    }
    ranked: dict[str, str | int | bool | list[str]] = {
        "job_id": job_id,
        "score": 81,
        "is_rnd": False,
        "region_group": "DACH",
        "letter_language": "en",
        "language_requirements": [],
        "reasoning": "Fits the profile.",
        "matching_points": [],
        "gaps": [],
        "rank": 1,
        "slot": "top",
    }
    ranking: dict[str, str | list[dict[str, str | int | bool | list[str]]] | list[str]] = {
        "date": date,
        "selected": [ranked],
        "reserve": [],
        "excluded": [],
        "warnings": [],
    }
    paths.jobs_dir().mkdir(parents=True)
    paths.raw_jobs().write_text(json.dumps([job]))
    paths.ranking().write_text(json.dumps(ranking))

    folder: pathlib.Path = paths.applications_dir() / "Acme_Data_Scientist"
    folder.mkdir(parents=True)
    (folder / "job_posting.json").write_text(json.dumps(job))
    (folder / "requirements.md").write_text(
        "# Requirements\n\n"
        "- **How to apply:** portal https://careers.acme.com/jobs/123\n"
        "- **Deadline:** 2026-12-31\n"
        "- **Submission format:** single PDF\n"
    )
    return paths


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_current_row_takes_requirements_and_folder(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    expected: _excel.SuggestionRow = _excel.SuggestionRow(
        date=datetime.date(2026, 12, 7),
        rank=1,
        score=81,
        company="Acme",
        position="Data Scientist",
        posted_at=datetime.date(2026, 12, 7),
        linkedin_url="https://www.linkedin.com/jobs/view/1/",
        apply_url="https://careers.acme.com/jobs/123",
        deadline="2026-12-31",
        submission_format="single PDF",
        application_folder="applications/2026-12-07/Acme_Data_Scientist",
        reasoning="Fits the profile.",
        job_id="li:1",
        slot="top",
    )
    assert sheets.current == [expected]
    assert sheets.archive == [expected]
    assert _excel.ExcelVerifier(paths=paths).verify().errors == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_owner_edits_in_archive_are_kept_on_a_new_day(tmp_path: pathlib.Path) -> None:
    """Docu"""
    old_row: list[str | int | None] = _row(
        date="2026-12-01", job_id="li:9", status="interview", notes="call Mon"
    )
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[], archive=[old_row])
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert [row.job_id for row in sheets.current] == ["li:1"]
    assert sheets.archive[0].job_id == "li:9"
    assert sheets.archive[0].status == "interview"
    assert sheets.archive[0].notes == "call Mon"
    assert _excel.ExcelVerifier(paths=paths).verify().errors == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_verify_without_a_ranking_for_the_date_names_the_missing_file(tmp_path: pathlib.Path) -> None:
    """Docu"""
    _excel.ExcelUpdater(paths=_write_run(root=tmp_path, date="2026-12-06", job_id="li:1")).update()
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 7))
    assert not paths.ranking().exists()

    report: _report.CheckReport = _excel.ExcelVerifier(paths=paths).verify()

    assert report == _report.CheckReport(
        errors=[f"no ranking for 2026-12-07: {tmp_path}/data/jobs/2026-12-07/ranking.json is missing"],
        warnings=[],
    )
    assert report.compute_exit_code() == 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_status_set_in_current_wins_over_archive_default(tmp_path: pathlib.Path) -> None:
    """Docu"""
    current_row: list[str | int | None] = _row(date="2026-12-07", job_id="li:1", status="Skipped", notes=None)
    archive_row: list[str | int | None] = _row(
        date="2026-12-07", job_id="li:1", status="suggested", notes=None
    )
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[current_row], archive=[archive_row])
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    result: _excel.UpdateResult = _excel.ExcelUpdater(paths=paths).update()

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert result.archive_added == 0
    assert sheets.current[0].status == "skipped"
    assert sheets.archive[0].status == "skipped"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_archive_only_grows_and_the_old_file_is_backed_up(tmp_path: pathlib.Path) -> None:
    """Docu"""
    first: _paths.Paths = _write_run(root=tmp_path, date="2026-12-06", job_id="li:1")
    second: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:2")

    _excel.ExcelUpdater(paths=first).update()
    result: _excel.UpdateResult = _excel.ExcelUpdater(paths=second).update()

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert result.archive_added == 1
    assert [row.job_id for row in sheets.archive] == ["li:1", "li:2"]
    assert [row.job_id for row in sheets.current] == ["li:2"]
    assert len(list((tmp_path / "logs" / "xlsx_backups").glob("*.xlsx"))) == 1
    assert _excel.ExcelVerifier(paths=second).verify().errors == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_applied_status_is_fed_back_into_applied_json_once(tmp_path: pathlib.Path) -> None:
    """Docu"""
    old_row: list[str | int | None] = _row(date="2026-12-01", job_id="li:9", status="applied", notes=None)
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[], archive=[old_row])
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    first: _excel.UpdateResult = _excel.ExcelUpdater(paths=paths).update()
    second: _excel.UpdateResult = _excel.ExcelUpdater(paths=paths).update()

    expected: _applied.AppliedEntry = _applied.AppliedEntry(
        company="Oldco",
        position="Analyst",
        date=datetime.date(2026, 12, 1),
        source_file="job_suggestions.xlsx",
        status="applied",
        job_id="li:9",
    )
    assert first.applied_added == 1
    assert second.applied_added == 0
    assert _applied.load_applied(path=tmp_path / "data" / "applied.json") == [expected]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_locked_workbook_writes_a_fallback_file(tmp_path: pathlib.Path) -> None:
    """Docu"""
    old_row: list[str | int | None] = _row(date="2026-12-01", job_id="li:9", status="suggested", notes=None)
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[], archive=[old_row])
    (tmp_path / "~$job_suggestions.xlsx").write_text("lock")
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    result: _excel.UpdateResult = _excel.ExcelUpdater(paths=paths).update()

    main_sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    fallback_files: list[pathlib.Path] = list(tmp_path.glob("job_suggestions_*.xlsx"))
    assert result.fallback_file == str(fallback_files[0])
    assert len(fallback_files) == 1
    assert [row.job_id for row in main_sheets.archive] == ["li:9"]
    assert len(result.warnings) == 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_fallback_file_is_merged_back_and_moved_to_backups(tmp_path: pathlib.Path) -> None:
    """Docu"""
    main_row: list[str | int | None] = _row(date="2026-12-01", job_id="li:9", status="suggested", notes=None)
    fallback_row: list[str | int | None] = _row(date="2026-12-01", job_id="li:9", status="offer", notes="yes")
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[], archive=[main_row])
    _write_workbook(
        path=tmp_path / "job_suggestions_20261202T080000000000.xlsx", current=[], archive=[fallback_row]
    )
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert sheets.archive[0].status == "offer"
    assert sheets.archive[0].notes == "yes"
    assert list(tmp_path.glob("job_suggestions_*.xlsx")) == []
    assert (tmp_path / "logs" / "xlsx_backups" / "job_suggestions_20261202T080000000000.xlsx").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_owner_column_keeps_its_place_and_content(tmp_path: pathlib.Path) -> None:
    """Docu"""
    headers: list[str] = [*HEADERS[:16], "priority", *HEADERS[16:]]
    old_row: list[str | int | None] = _row(date="2026-12-01", job_id="li:9", status="suggested", notes=None)
    owner_row: list[str | int | None] = [*old_row[:16], "high", *old_row[16:]]
    assert headers[16] == "priority"
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[], archive=[owner_row], headers=headers)
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    workbook: openpyxl.Workbook = openpyxl.load_workbook(tmp_path / "job_suggestions.xlsx")
    archive_values: list[list[str | int | None]] = [
        list(row) for row in workbook["Archive"].iter_rows(values_only=True)
    ]
    current_header: list[str | int | None] = [cell.value for cell in workbook["Current"][1]]
    assert archive_values[0] == [*headers, "mail_hint"]
    assert archive_values[1] == [*owner_row, None]
    assert archive_values[2][16] is None
    assert current_header == [*headers, "mail_hint"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_status_column_has_a_dropdown_of_the_statuses(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    workbook: openpyxl.Workbook = openpyxl.load_workbook(tmp_path / "job_suggestions.xlsx")
    validations: list[openpyxl.worksheet.datavalidation.DataValidation] = workbook[
        "Archive"
    ].data_validations.dataValidation
    assert len(validations) == 1
    assert validations[0].formula1 == '"applied,interview,offer,rejected,skipped,suggested"'
    assert str(validations[0].sqref) == "O2:O1048576"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_csv_mirrors_use_lf_line_endings(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    current_csv: bytes = (tmp_path / "job_suggestions_current.csv").read_bytes()
    assert current_csv.count(b"\n") == 2
    assert b"\r" not in current_csv


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_missing_application_folder_is_a_warning(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")
    shutil.rmtree(paths.applications_dir() / "Acme_Data_Scientist")

    _excel.ExcelUpdater(paths=paths).update()

    assert _excel.ExcelVerifier(paths=paths).verify() == _report.CheckReport(
        errors=[], warnings=["Current row has no application folder: row.job_id='li:1'"]
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_status_set_from_a_mail_passes_verify(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")
    _excel.ExcelUpdater(paths=paths).update()
    candidates: _status_mail.StatusMailCandidates = _status_mail.StatusMailCandidates.model_validate(
        {
            "checked_until": "2026-12-07T09:00:00+01:00",
            "suggestions": [],
            "mails": [
                {
                    "mail_id": "m1",
                    "received": "2026-12-07",
                    "sender": "jobs@acme.com",
                    "subject": "Application received",
                    "text": "We received your application.",
                }
            ],
        }
    )
    matches: _status_mail.AgentMailMatches = _status_mail.AgentMailMatches.model_validate(
        {
            "matches": [
                {
                    "mail_id": "m1",
                    "job_id": "li:1",
                    "kind": "confirmation",
                    "evidence": "We received your application.",
                    "is_certain": True,
                }
            ]
        }
    )

    result: _status_mail_apply.MailApplyResult = _status_mail_apply.StatusMailApplier(paths=paths).apply(
        candidates=candidates, agent_matches=matches
    )
    _excel.ExcelUpdater(paths=paths).update()

    assert result.statuses_set == 1
    assert _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx").archive[0].status == "applied"
    assert _excel.ExcelVerifier(paths=paths).verify().errors == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class VerifyCase(typing.NamedTuple):
    """Docu"""

    before_status: str
    before_hint: str | None
    after_status: str
    after_hint: str | None
    expected_errors: list[str]


verify_cases: list[VerifyCase] = [
    VerifyCase(
        before_status="applied",
        before_hint="rejection? 2026-12-08",
        after_status="applied",
        after_hint="rejection? 2026-12-08",
        expected_errors=[],
    ),
    VerifyCase(
        before_status="suggested",
        before_hint=None,
        after_status="applied",
        after_hint=None,
        expected_errors=[
            "owner columns changed: key='2026-12-07|li:1'"
            " expected_row.status=<SuggestionStatus.suggested: 'suggested'>"
            " after_row.status=<SuggestionStatus.applied: 'applied'>"
            " expected_row.notes=None after_row.notes=None"
            " expected_row.mail_hint=None after_row.mail_hint=None"
        ],
    ),
    VerifyCase(
        before_status="suggested",
        before_hint="rejection? 2026-12-08",
        after_status="suggested",
        after_hint=None,
        expected_errors=[
            "owner columns changed: key='2026-12-07|li:1'"
            " expected_row.status=<SuggestionStatus.suggested: 'suggested'>"
            " after_row.status=<SuggestionStatus.suggested: 'suggested'>"
            " expected_row.notes=None after_row.notes=None"
            " expected_row.mail_hint='rejection? 2026-12-08' after_row.mail_hint=None"
        ],
    ),
]


@pytest.mark.parametrize("case", verify_cases)
def test_verify_reports_a_changed_status_or_a_lost_mail_hint(
    tmp_path: pathlib.Path, case: VerifyCase
) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")
    headers: list[str] = [*HEADERS, "mail_hint"]
    before: list[str | int | None] = [
        *_row(date="2026-12-07", job_id="li:1", status=case.before_status, notes=None),
        case.before_hint,
    ]
    after: list[str | int | None] = [
        *_row(date="2026-12-07", job_id="li:1", status=case.after_status, notes=None),
        case.after_hint,
    ]
    (tmp_path / "logs" / "xlsx_backups").mkdir(parents=True)
    _write_workbook(
        path=tmp_path / "logs" / "xlsx_backups" / "20261207T080000000000.xlsx",
        current=[before],
        archive=[before],
        headers=headers,
    )
    _write_workbook(path=tmp_path / "job_suggestions.xlsx", current=[after], archive=[after], headers=headers)

    assert _excel.ExcelVerifier(paths=paths).verify().errors == case.expected_errors


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_review_file_lists_each_job_with_its_boxes(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")

    _excel.ExcelUpdater(paths=paths).update()

    assert paths.review_file().read_text(encoding="utf-8") == (
        "# Review 2026-12-07\n"
        "\n"
        "Untick a CV Change you do not want. Tick a box and save."
        " ready to apply: builds the Job CV and the merged PDF,"
        " then opens the folder and the application page."
        " write recruiter: copies the Recruiter Message and opens a LinkedIn search"
        " for the company's recruiters."
        " Each box acts once; a box that failed acts again after you untick it, save, tick it and save."
        " The status lives only in job_suggestions.xlsx."
        " A rerun of the pipeline rewrites this file and keeps only the boxes; other edits are lost.\n"
        "\n"
        "## 1. Acme: Data Scientist (score 81)\n"
        "\n"
        "<!-- job_id: li:1 -->\n"
        "[Folder](Acme_Data_Scientist/)\n"
        "\n"
        "- [ ] ready to apply\n"
        "- [ ] write recruiter\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_review_file_keeps_the_ticks_on_a_rewrite(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")
    _excel.ExcelUpdater(paths=paths).update()
    ticked: str = paths.review_file().read_text(encoding="utf-8").replace("- [ ] write", "- [x] write")
    paths.review_file().write_text(ticked, encoding="utf-8")

    _excel.ExcelUpdater(paths=paths).update()

    assert paths.review_file().read_text(encoding="utf-8") == ticked


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_review_file_keeps_the_rejected_cv_changes_on_a_rewrite(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")
    folder: pathlib.Path = paths.applications_dir() / "Acme_Data_Scientist"
    (folder / "cv_changes.json").write_text(
        '{"keywords": ["Airflow"], "changes": ['
        '{"action": "add", "term": "Apache Airflow", "group": "Tools", "evidence": "Airflow"},'
        '{"action": "remove", "term": "Fortran", "group": "Tools", "evidence": null}]}'
    )
    (folder / "keyword_score.json").write_text(
        '{"keywords": ["Airflow"], "before": 0.0, "after": 1.0,'
        ' "missing_before": ["Airflow"], "missing_after": []}'
    )
    _excel.ExcelUpdater(paths=paths).update()
    review_text: str = paths.review_file().read_text(encoding="utf-8")
    assert review_text.endswith(
        "[Folder](Acme_Data_Scientist/)\n"
        "[CV diff](Acme_Data_Scientist/CV_diff.pdf), Keyword Score 0% before, 100% after"
        " all proposed CV Changes\n\n"
        "- [x] CV add: Apache Airflow\n- [x] CV remove: Fortran\n"
        "- [ ] ready to apply\n- [ ] write recruiter\n"
    )
    unticked: str = review_text.replace("- [x] CV remove", "- [ ] CV remove")
    paths.review_file().write_text(unticked, encoding="utf-8")

    _excel.ExcelUpdater(paths=paths).update()

    assert paths.review_file().read_text(encoding="utf-8") == unticked


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_review_file_has_no_boxes_without_application_folder(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_run(root=tmp_path, date="2026-12-07", job_id="li:1")
    shutil.rmtree(paths.applications_dir() / "Acme_Data_Scientist")

    _excel.ExcelUpdater(paths=paths).update()

    review_text: str = paths.review_file().read_text(encoding="utf-8")
    assert review_text.endswith(
        "## 1. Acme: Data Scientist (score 81)\n\n<!-- job_id: li:1 -->\nNo application folder.\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class UrlCase(typing.NamedTuple):
    """Docu"""

    markdown: str
    expected: list[str]


url_cases: list[UrlCase] = [
    UrlCase(
        markdown="- How to apply: https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)\n",
        expected=["https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)"],
    ),
    UrlCase(
        markdown="- How to apply: (https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)).\n",
        expected=["https://jobs.zalando.com/en/jobs/1-Scientist-(all-genders)"],
    ),
    UrlCase(
        markdown="- How to apply: portal (https://example.com/job/1).\n",
        expected=["https://example.com/job/1"],
    ),
]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.mark.parametrize("case", url_cases)
def test_requirements_link_keeps_balanced_parentheses(case: UrlCase) -> None:
    """Docu"""
    assert _excel.Requirements.from_markdown(text=case.markdown).links == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ApplyUrlCase(typing.NamedTuple):
    """Docu"""

    links: list[str]
    description: str | None
    description_source: str | None
    description_url: str | None
    external_apply_url: str | None
    expected: str


apply_url_cases: list[ApplyUrlCase] = [
    ApplyUrlCase(
        links=["https://www.linkedin.com/jobs/view/1/", "https://jobs.acme.com/123"],
        description="text",
        description_source="company_site",
        description_url="https://acme.com/careers/ds",
        external_apply_url=None,
        expected="https://jobs.acme.com/123",
    ),
    ApplyUrlCase(
        links=["https://acme.com/"],
        description="text",
        description_source="company_site",
        description_url="https://acme.com/careers/ds",
        external_apply_url="https://acme.workday.com/apply/7",
        expected="https://acme.com/careers/ds",
    ),
    ApplyUrlCase(
        links=[],
        description="text",
        description_source="job_board",
        description_url="https://board.example.com/ds",
        external_apply_url="https://acme.workday.com/apply/7",
        expected="https://acme.workday.com/apply/7",
    ),
    ApplyUrlCase(
        links=[],
        description=None,
        description_source=None,
        description_url=None,
        external_apply_url=None,
        expected="https://www.linkedin.com/jobs/view/1/",
    ),
]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.mark.parametrize("case", apply_url_cases)
def test_apply_url_is_the_first_specific_employer_link(
    case: ApplyUrlCase, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        description=case.description,
        description_source=case.description_source,
        description_url=case.description_url,
        external_apply_url=case.external_apply_url,
    )
    requirements: _excel.Requirements = _excel.Requirements(links=case.links)

    assert _excel.build_apply_url(requirements=requirements, job=job) == case.expected
