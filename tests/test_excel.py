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
from bot.core import _excel
from bot.model import _applied, _job, _report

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
    assert archive_values[0] == headers
    assert archive_values[1] == owner_row
    assert archive_values[2][16] is None
    assert current_header == headers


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
