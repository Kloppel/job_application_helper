"""Docu"""

import datetime
import pathlib
import typing

import pypdf
import pytest

from bot.common import _config, _io, _paths, _vocabulary
from bot.core import _applications, _excel
from bot.model import _job, _ranking, _report, _writer

TEX_EN: str = (
    "\\documentclass[11pt]{brownletter}\n\\usepackage[english]{babel}\n\\begin{document}\n"
    "I am writing to apply.\n\\end{document}\n"
)
TEX_DE: str = (
    "\\documentclass[11pt]{brownletter}\n\\usepackage[ngerman]{babel}\n\\begin{document}\n"
    "ich bewerbe mich für die Stelle, weil ich über die Erfahrung verfüge und möchte. % Kommentar: Bär\n"
    "\\closing{Mit freundlichen Grüßen}\n\\end{document}\n"
)
TEXT_EN: str = (
    "Example Labs\nSamplestreet 1\n10115 Sampletown\nSubject: Data Scientist (m/w/d)\nDear Hiring Team,\n"
    "I am writing to apply for the role at Example Labs. In my work as a data scientist I have built models "
    "for the team and I am glad to share this with you. This is the role that I want, and I have the skills "
    "for it.\nKind regards,\nAlex Example"
)
TEXT_DE: str = (
    "Example Labs\nSamplestreet 1\n10115 Sampletown\nBetreff: Data Scientist (m/w/d)\n"
    "Sehr geehrte Damen und Herren,\n"
    "ich bewerbe mich für die Stelle bei Example Labs, weil ich über die Erfahrung verfüge "
    "und mit dem Team an den Aufgaben arbeiten möchte. Ich habe in der Forschung die Methoden gelernt, "
    "die Sie suchen, und bin auch im Umgang mit den Daten sicher.\nMit freundlichen Grüßen\nAlex Example"
)
A4: _applications.PageSize = _applications.PageSize(width=595.28, height=841.89)
BUILD_LOG_OK: str = "This is pdfTeX\nOutput written on MotLet.pdf (1 page).\n"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
@pytest.fixture
def example_job(job_factory: typing.Callable[..., _job.Job]) -> _job.Job:
    """Docu"""
    out: _job.Job = job_factory(
        title="Data Scientist (m/w/d)",
        company="Example Labs",
        description="We look for a data scientist.",
        description_source="linkedin_page",
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_application_settings() -> _config.ApplicationSettings:
    """Docu"""
    out: _config.ApplicationSettings = _config.ApplicationSettings(
        default_documents=["CV.pdf"],
        never_attach=[],
        template_leftovers=["Example Corp", "Sampleville"],
        max_merged_mb=5.0,
        min_words=20,
        max_pages=2,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _check(
    *,
    job: _job.Job,
    text: str,
    tex: str,
    page_sizes: list[_applications.PageSize] | None = None,
    build_log: str = BUILD_LOG_OK,
) -> _applications.LetterReport:
    """Docu"""
    checker: _applications.LetterChecker = _applications.LetterChecker(
        job=job, application=_build_application_settings(), applied_companies=["Other Corp", "AB"]
    )
    facts: _applications.LetterFacts = _applications.LetterFacts(
        tex=tex, text=text, page_sizes=page_sizes if page_sizes is not None else [A4], build_log=build_log
    )
    out: _applications.LetterReport = checker.check(facts=facts)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CleanCase(typing.NamedTuple):
    """Docu"""

    text: str
    tex: str
    expected: _applications.LetterReport


clean_cases: list[CleanCase] = [
    CleanCase(
        text=TEXT_EN,
        tex=TEX_EN,
        expected=_applications.LetterReport(
            errors=[], warnings=["letter has 67 words, the target is 450-650"], words=67, pages=1
        ),
    ),
    CleanCase(
        text=TEXT_DE,
        tex=TEX_DE,
        expected=_applications.LetterReport(
            errors=[], warnings=["letter has 66 words, the target is 450-650"], words=66, pages=1
        ),
    ),
]


@pytest.mark.parametrize("case", clean_cases)
def test_letter_without_findings_passes(case: CleanCase, example_job: _job.Job) -> None:
    """Docu"""
    report: _applications.LetterReport = _check(job=example_job, text=case.text, tex=case.tex)
    assert report == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_too_few_words_is_an_error(example_job: _job.Job) -> None:
    """Docu"""
    report: _applications.LetterReport = _check(
        job=example_job, text="Example Labs Data Scientist (m/w/d)", tex=TEX_EN
    )
    assert "letter has 7 words, at least 20 are required" in report.errors


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LogCase(typing.NamedTuple):
    """Docu"""

    build_log: str
    expected: list[str]


log_cases: list[LogCase] = [
    LogCase(build_log="", expected=["build.log is missing or empty: compile with scripts/build_letter.sh"]),
    LogCase(
        build_log="! Undefined control sequence.\nl.12 \\foo\n",
        expected=["LaTeX error: ! Undefined control sequence."],
    ),
    LogCase(
        build_log="Missing character: There is no ä in font cmr10!\n",
        expected=["missing glyph: Missing character: There is no ä in font cmr10!"],
    ),
]


@pytest.mark.parametrize("case", log_cases)
def test_build_log_problems_are_errors(case: LogCase, example_job: _job.Job) -> None:
    """Docu"""
    report: _applications.LetterReport = _check(
        job=example_job, text=TEXT_EN, tex=TEX_EN, build_log=case.build_log
    )
    assert report.errors == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class PageCase(typing.NamedTuple):
    """Docu"""

    page_sizes: list[_applications.PageSize]
    expected: list[str]


page_cases: list[PageCase] = [
    PageCase(
        page_sizes=[_applications.PageSize(width=612.0, height=792.0)],
        expected=["letter is not A4: 612 x 792 pt"],
    ),
    PageCase(page_sizes=[A4, A4, A4], expected=["letter PDF has 3 pages, allowed are 1-2"]),
    PageCase(page_sizes=[], expected=["letter PDF has 0 pages, allowed are 1-2"]),
]


@pytest.mark.parametrize("case", page_cases)
def test_paper_size_and_page_count_problems_are_errors(case: PageCase, example_job: _job.Job) -> None:
    """Docu"""
    report: _applications.LetterReport = _check(
        job=example_job, text=TEXT_EN, tex=TEX_EN, page_sizes=case.page_sizes
    )
    assert report.errors == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_umlaut_built_from_accent_is_an_error(example_job: _job.Job) -> None:
    """Docu"""
    text: str = TEXT_DE.replace("für", "fu¨r")
    assert "fu¨r" in text

    report: _applications.LetterReport = _check(job=example_job, text=text, tex=TEX_DE)
    assert report.errors == [
        "umlauts are built from accent + letter (use T1 fonts): ['u¨']",
        "umlaut words of the .tex are missing in the PDF text: ['für']",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_transliterated_german_is_an_error(example_job: _job.Job) -> None:
    """Docu"""
    text: str = TEXT_DE.replace("über", "ueber").replace("möchte", "moechte")
    tex: str = TEX_DE.replace("über", "ueber").replace("möchte", "moechte")
    assert "ueber" in text

    report: _applications.LetterReport = _check(job=example_job, text=text, tex=tex)
    assert report.errors == ["German letter spells umlauts as ae/oe/ue/ss: ['moechte', 'ueber']"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_german_letter_without_salutation_is_an_error(example_job: _job.Job) -> None:
    """Docu"""
    text: str = TEXT_DE.replace("Sehr geehrte Damen und Herren,", "Hallo,")
    report: _applications.LetterReport = _check(job=example_job, text=text, tex=TEX_DE)
    assert report.errors == ["German letter lacks 'Sehr geehrte'"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_english_text_for_a_german_ranking_is_an_error(example_job: _job.Job) -> None:
    """Docu"""
    tex: str = TEX_EN.replace("english", "ngerman")
    report: _applications.LetterReport = _check(job=example_job, text=TEXT_EN, tex=tex)
    assert report.errors == [
        "letter is written in en, the ranking asks for de",
        "German letter lacks 'Betreff'",
        "German letter lacks 'Sehr geehrte'",
        "German letter lacks 'Mit freundlichen Grüßen'",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ContentCase(typing.NamedTuple):
    """Docu"""

    text: str
    expected: list[str]


content_cases: list[ContentCase] = [
    ContentCase(
        text=TEXT_EN.replace("Samplestreet 1", "Example Corp, Samplestreet 1"),
        expected=["template leftovers in the letter: ['Example Corp']"],
    ),
    ContentCase(
        text=TEXT_EN.replace("Dear Hiring Team,", "Dear [Company] team,"),
        expected=["placeholders in the letter: ['[Company]']"],
    ),
    ContentCase(
        text=TEXT_EN.replace("I am glad", "as at Other Corp, I am glad"),
        expected=["other companies from applied.json are named: ['Other Corp']"],
    ),
    ContentCase(
        text=TEXT_EN.replace("Subject: Data Scientist (m/w/d)", "Subject: Data Scientist"),
        expected=["exact job title is missing: 'Data Scientist (m/w/d)'"],
    ),
    ContentCase(
        text=TEXT_EN.replace("Example Labs", "Example Lab"),
        expected=["company name is missing: 'Example Labs'"],
    ),
]


@pytest.mark.parametrize("case", content_cases)
def test_content_problems_are_errors(case: ContentCase, example_job: _job.Job) -> None:
    """Docu"""
    report: _applications.LetterReport = _check(job=example_job, text=case.text, tex=TEX_EN)
    assert report.errors == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class NormalizeCase(typing.NamedTuple):
    """Docu"""

    text: str
    expected: str


normalize_cases: list[NormalizeCase] = [
    NormalizeCase(text="Ent-\nwicklung", expected="Entwicklung"),
    NormalizeCase(text="Data-\nScience", expected="Data-Science"),
    NormalizeCase(text="o\ufb00ice  and\n team", expected="office and team"),
]


@pytest.mark.parametrize("case", normalize_cases)
def test_normalize_pdf_text(case: NormalizeCase) -> None:
    """Docu"""
    assert _applications.normalize_pdf_text(text=case.text) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_german_preamble_follows_documentclass() -> None:
    """Docu"""
    template: str = "\\documentclass[11pt]{brownletter}\n\\name{Alex}\n"
    tex: str = _applications.build_letter_tex(
        template=template, letter_language=_vocabulary.LetterLanguage.de
    )
    assert tex == (
        "\\documentclass[11pt]{brownletter}\n"
        "% added by prepare-application: real umlaut glyphs (T1 + Latin Modern), language, A4 paper\n"
        "\\usepackage[utf8]{inputenc}\n"
        "\\usepackage[T1]{fontenc}\n"
        "\\usepackage{lmodern}\n"
        "\\usepackage[ngerman]{babel}\n"
        "\\usepackage{geometry}\n"
        "\\geometry{a4paper}\n"
        "\\renewcommand{\\subjectname}{Betreff}\n"
        "\\name{Alex}\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_template_without_documentclass_raises() -> None:
    """Docu"""
    with pytest.raises(ValueError) as exc_info:
        _applications.build_letter_tex(
            template="\\name{Alex}\n", letter_language=_vocabulary.LetterLanguage.en
        )
    assert "exactly one \\documentclass line" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_requirements_files_and_size_limit_are_read() -> None:
    """Docu"""
    requirements: str = (
        "# Application requirements\n\n- Size limit: 2,5 MB per file\n- Deadline: unknown\n\n"
        "## Files\n\n- MotLet_X.pdf\n- CV.pdf\n\n## Notes\n\n- not a file\n"
    )
    assert _applications.search_listed_files(requirements=requirements) == ["MotLet_X.pdf", "CV.pdf"]
    assert _excel.Requirements.from_markdown(text=requirements).size_limit_mb == pytest.approx(2.5)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_root(
    *,
    root: pathlib.Path,
    job: _job.Job,
    ranked_job: _ranking.RankedJob,
    write_blank_pdf: typing.Callable[..., None],
) -> _paths.Paths:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=root, date=datetime.date(2026, 12, 7))
    paths.latex_sample_dir().mkdir(parents=True)
    (paths.latex_sample_dir() / "main.tex").write_text("\\documentclass[11pt]{brownletter}\n\\name{Alex}\n")
    (paths.latex_sample_dir() / "brownletter.cls").write_text("% class\n")
    paths.resources_dir().mkdir()
    write_blank_pdf(path=paths.resources_dir() / "CV.pdf", pages=2)
    _job.save_jobs(path=paths.raw_jobs(), jobs=[job])
    ranking: _ranking.Ranking = _ranking.Ranking(
        date=paths.date, selected=[ranked_job], reserve=[], excluded=[], warnings=[]
    )
    _io.write_text_atomic(path=paths.ranking(), text=ranking.model_dump_json(indent=2))
    return paths


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_settings() -> _config.Settings:
    """Docu"""
    out: _config.Settings = _config.Settings(
        chrome=_config.ChromeSettings(
            exe=pathlib.Path("/chrome"),
            profile_dir=pathlib.Path("/profile"),
            port=9333,
            login_timeout_s=300,
            page_timeout_s=30,
        ),
        linkedin=_config.LinkedinSettings(pause_scale_s=120.0, pause_alpha=1.2, pause_beta=6.0),
        gmail=_config.GmailSettings(client_secret=pathlib.Path("/secret"), token=pathlib.Path("/token")),
        application=_build_application_settings(),
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _prepare(
    *,
    root: pathlib.Path,
    job: _job.Job,
    ranked_job: _ranking.RankedJob,
    write_blank_pdf: typing.Callable[..., None],
) -> _applications.PreparedApplication:
    """Docu"""
    paths: _paths.Paths = _build_root(
        root=root, job=job, ranked_job=ranked_job, write_blank_pdf=write_blank_pdf
    )
    out: _applications.PreparedApplication = _applications.prepare_application(
        paths=paths, settings=_build_settings(), rank=1
    )
    write_blank_pdf(path=out.tex.with_suffix(".pdf"), pages=1)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_prepare_application_creates_the_folder(
    tmp_path: pathlib.Path,
    example_job: _job.Job,
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
    write_blank_pdf: typing.Callable[..., None],
) -> None:
    """Docu"""
    paths: _paths.Paths = _build_root(
        root=tmp_path, job=example_job, ranked_job=ranked_job_factory(), write_blank_pdf=write_blank_pdf
    )
    prepared: _applications.PreparedApplication = _applications.prepare_application(
        paths=paths, settings=_build_settings(), rank=1
    )

    folder: pathlib.Path = tmp_path / "applications" / "2026-12-07" / "Example-Labs_Data_Scientist"
    assert prepared.folder == folder
    assert sorted(path.name for path in folder.iterdir()) == [
        "CV.pdf",
        "MotLet_Example-Labs_Data_Scientist.tex",
        "brownletter.cls",
        "job_posting.json",
        "requirements.md",
    ]
    assert (folder / "requirements.md").read_text() == (
        "# Application requirements: Data Scientist (m/w/d) at Example Labs\n\n"
        "- How to apply: unknown\n"
        "- Apply URL: https://www.linkedin.com/jobs/view/1/\n"
        "- Submission format: unknown\n"
        "- Size limit: unknown\n"
        "- Language: en\n"
        "- Deadline: unknown\n"
        "- Required documents: unknown\n"
        "- Still to add by the owner: none known\n\n"
        "## Files\n\n"
        "- MotLet_Example-Labs_Data_Scientist.pdf\n"
        "- CV.pdf\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_writer_result(*, documents: list[str], missing_documents: list[str]) -> _writer.WriterResult:
    """Docu"""
    out: _writer.WriterResult = _writer.WriterResult(
        posting_status=_vocabulary.PostingStatus.open,
        letter_language=_vocabulary.LetterLanguage.en,
        documents=documents,
        missing_documents=missing_documents,
        recipient_source="https://example-labs.com/contact",
        gaps=["no cloud experience"],
        notes="Check the address.",
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_finish_application_merges_letter_then_the_writer_documents(
    tmp_path: pathlib.Path,
    example_job: _job.Job,
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
    write_blank_pdf: typing.Callable[..., None],
) -> None:
    """Docu"""
    prepared: _applications.PreparedApplication = _prepare(
        root=tmp_path, job=example_job, ranked_job=ranked_job_factory(), write_blank_pdf=write_blank_pdf
    )
    write_blank_pdf(path=prepared.folder / "Publication_List.pdf", pages=3)
    writer_result: _writer.WriterResult = _build_writer_result(
        documents=["Publication_List.pdf", "CV.pdf"], missing_documents=["salary expectation"]
    )

    report: _report.CheckReport = _applications.finish_application(
        folder=prepared.folder, settings=_build_settings(), writer_result=writer_result
    )
    assert report == _report.CheckReport(
        errors=[], warnings=["documents the owner must still provide: ['salary expectation']"]
    )

    merged: pypdf.PdfReader = pypdf.PdfReader(
        prepared.folder / "Application_Example-Labs_Data_Scientist_merged.pdf"
    )
    assert len(merged.pages) == 1 + 3 + 2
    assert [item.title for item in merged.outline] == [
        "MotLet_Example-Labs_Data_Scientist",
        "Publication_List",
        "CV",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_finish_application_warns_about_a_pdf_left_out_of_the_merge(
    tmp_path: pathlib.Path,
    example_job: _job.Job,
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
    write_blank_pdf: typing.Callable[..., None],
) -> None:
    """Docu"""
    prepared: _applications.PreparedApplication = _prepare(
        root=tmp_path, job=example_job, ranked_job=ranked_job_factory(), write_blank_pdf=write_blank_pdf
    )
    writer_result: _writer.WriterResult = _build_writer_result(documents=[], missing_documents=[])
    assert (prepared.folder / "CV.pdf").exists()

    report: _report.CheckReport = _applications.finish_application(
        folder=prepared.folder, settings=_build_settings(), writer_result=writer_result
    )
    assert report == _report.CheckReport(
        errors=[], warnings=["PDFs in the folder that are not in the merged PDF: ['CV.pdf']"]
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_finish_application_reports_writer_documents_not_in_the_folder(
    tmp_path: pathlib.Path,
    example_job: _job.Job,
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
    write_blank_pdf: typing.Callable[..., None],
) -> None:
    """Docu"""
    prepared: _applications.PreparedApplication = _prepare(
        root=tmp_path, job=example_job, ranked_job=ranked_job_factory(), write_blank_pdf=write_blank_pdf
    )
    writer_result: _writer.WriterResult = _build_writer_result(
        documents=["CV.pdf", "References.pdf", "MotLet_Example-Labs_Data_Scientist.pdf"], missing_documents=[]
    )
    assert not (prepared.folder / "References.pdf").exists()

    report: _report.CheckReport = _applications.finish_application(
        folder=prepared.folder, settings=_build_settings(), writer_result=writer_result
    )
    assert report == _report.CheckReport(
        errors=[
            "documents of the writer result are not in the folder: ['References.pdf']",
            "documents of the writer result contain the letter: MotLet_Example-Labs_Data_Scientist.pdf",
        ],
        warnings=[],
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_finish_application_reports_missing_letter_pdf(
    tmp_path: pathlib.Path,
    example_job: _job.Job,
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
    write_blank_pdf: typing.Callable[..., None],
) -> None:
    """Docu"""
    prepared: _applications.PreparedApplication = _prepare(
        root=tmp_path, job=example_job, ranked_job=ranked_job_factory(), write_blank_pdf=write_blank_pdf
    )
    prepared.tex.with_suffix(".pdf").unlink()
    writer_result: _writer.WriterResult = _build_writer_result(documents=["CV.pdf"], missing_documents=[])

    report: _report.CheckReport = _applications.finish_application(
        folder=prepared.folder, settings=_build_settings(), writer_result=writer_result
    )
    assert report == _report.CheckReport(
        errors=[
            "letter PDF is missing: MotLet_Example-Labs_Data_Scientist.pdf",
            "files listed in requirements.md are missing: ['MotLet_Example-Labs_Data_Scientist.pdf']",
        ],
        warnings=[],
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_finish_application_rejects_a_never_attach_document(
    tmp_path: pathlib.Path,
    example_job: _job.Job,
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
    write_blank_pdf: typing.Callable[..., None],
) -> None:
    """Docu"""
    prepared: _applications.PreparedApplication = _prepare(
        root=tmp_path, job=example_job, ranked_job=ranked_job_factory(), write_blank_pdf=write_blank_pdf
    )
    write_blank_pdf(path=prepared.folder / "Reference_Acme.pdf", pages=1)
    writer_result: _writer.WriterResult = _build_writer_result(
        documents=["CV.pdf", "Reference_Acme.pdf"], missing_documents=[]
    )
    settings: _config.Settings = _build_settings()
    settings_with_never_attach: _config.Settings = settings.model_copy(
        update={"application": settings.application.model_copy(update={"never_attach": ["Reference_Acme"]})}
    )

    report: _report.CheckReport = _applications.finish_application(
        folder=prepared.folder, settings=settings_with_never_attach, writer_result=writer_result
    )
    assert report == _report.CheckReport(
        errors=["documents of the writer result match [application] never_attach: ['Reference_Acme.pdf']"],
        warnings=[],
    )
    assert not (prepared.folder / "Application_Example-Labs_Data_Scientist_merged.pdf").exists()
