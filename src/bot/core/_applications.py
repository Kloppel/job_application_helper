"""Docu"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import sys
import unicodedata

import loguru
import pypdf
import pypdf.errors
import pypdf.generic

from bot.common import _config, _io, _naming, _paths, _vocabulary
from bot.core import _cv, _excel, _pdf_merge
from bot.model import _applied, _job, _ranking, _report, _writer

A4_TOLERANCE_PT: float = 2.0
MIN_LANGUAGE_WORDS: int = 10
MIN_COMPANY_NAME: int = 3
# The owner sends the message as the note of a LinkedIn connection request, which allows 300 characters.
MAX_RECRUITER_MESSAGE_CHARS: int = 300
BUILD_LOG_NAME: str = "build.log"
CLASS_NAME: str = "brownletter.cls"
TEMPLATE_NAME: str = "main.tex"
FILES_HEADING: str = "## Files"
MERGED_PREFIX: str = "Application_"
GERMAN_PHRASES: list[str] = ["Betreff", "Sehr geehrte", "Mit freundlichen Grüßen"]
LANGUAGE_BABEL: dict[_vocabulary.LetterLanguage, str] = {
    _vocabulary.LetterLanguage.de: "ngerman",
    _vocabulary.LetterLanguage.en: "english",
}
GERMAN_WORDS: frozenset[str] = frozenset(
    "der die das und ich nicht mit für ist zu ein eine sie ihr ihre mein meine bei als auch "
    "von den dem des sich wir sind habe hat in im auf aus über durch".split()
)
ENGLISH_WORDS: frozenset[str] = frozenset(
    "the and of to i in for with is you your my at as also from this that we are have has on "
    "by be was which an a our".split()
)
# ponytail: fixed list of frequent words, a full dictionary check if transliterations slip through.
TRANSLITERATED_WORDS: frozenset[str] = frozenset(
    "fuer ueber moechte moechten koennte koennen waehrend gruessen gruesse naechste naechsten "
    "moeglich moeglichkeit groesse loesung loesungen faehigkeit faehigkeiten unterstuetzen "
    "unterstuetzung zurueck spaeter haeufig pruefung uebersicht ueberblick qualitaet universitaet "
    "taetigkeit taetigkeiten fuehren fuehrung gegenueber geschaeft erklaeren erfuellen waere haette".split()
)
PLACEHOLDER_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:XXX+|TODO|TBD|PLACEHOLDER|Lorem ipsum)\b"
    r"|\[(?:company|position|name|date|address|firma|stelle)[^\]]*\]"
    r"|<(?:company|position|name|date|address)>",
    re.IGNORECASE,
)
UMLAUT_ARTEFACT_PATTERN: re.Pattern[str] = re.compile(r"[aouAOU] ?\u00a8|\u00a8 ?[aouAOU]|\u0308")
UMLAUT_WORD_PATTERN: re.Pattern[str] = re.compile(r"[A-Za-zÄÖÜäöüß]*[ÄÖÜäöüß][A-Za-zÄÖÜäöüß]*")
MESSAGE_PLACEHOLDER_PATTERN: re.Pattern[str] = re.compile(r"\b(?:COMPANY|ROLE|X)\b(?!-)")
BABEL_PATTERN: re.Pattern[str] = re.compile(r"\\usepackage\[(\w+)\]\{babel\}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class PreparedApplication(_vocabulary.BaseModel):
    """Docu"""

    folder: pathlib.Path
    tex: pathlib.Path
    ranked_job: _ranking.RankedJob


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class PageSize(_vocabulary.BaseModel):
    """Docu"""

    width: float
    height: float

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def is_a4(self) -> bool:
        """Docu"""
        out: bool = (
            abs(self.width - pypdf.PaperSize.A4.width) <= A4_TOLERANCE_PT
            and abs(self.height - pypdf.PaperSize.A4.height) <= A4_TOLERANCE_PT
        )
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LetterFacts(_vocabulary.BaseModel):
    """Docu"""

    tex: str
    text: str
    page_sizes: list[PageSize]
    build_log: str
    recruiter_message: str | None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def from_folder(*, folder: pathlib.Path) -> LetterFacts:
        """Docu"""
        tex_path: pathlib.Path = search_letter_tex(folder=folder)
        pdf_path: pathlib.Path = tex_path.with_suffix(".pdf")
        log_path: pathlib.Path = folder / BUILD_LOG_NAME

        text: str = ""
        page_sizes: list[PageSize] = []
        if pdf_path.exists():
            reader: pypdf.PdfReader = pypdf.PdfReader(pdf_path)
            text = "\n".join([page.extract_text() for page in reader.pages])
            page_sizes = [
                PageSize(width=float(page.mediabox.width), height=float(page.mediabox.height))
                for page in reader.pages
            ]

        build_log: str = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        message_path: pathlib.Path = folder / _paths.RECRUITER_MESSAGE_NAME
        recruiter_message: str | None = (
            message_path.read_text(encoding="utf-8").strip() if message_path.exists() else None
        )
        out: LetterFacts = LetterFacts(
            tex=tex_path.read_text(encoding="utf-8"),
            text=text,
            page_sizes=page_sizes,
            build_log=build_log,
            recruiter_message=recruiter_message,
        )
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LetterReport(_report.CheckReport):
    """Docu"""

    words: int
    pages: int


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LetterChecker(_vocabulary.BaseModel):
    """Docu"""

    job: _job.Job
    application: _config.ApplicationSettings
    applied_companies: list[str]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def check(self, *, facts: LetterFacts) -> LetterReport:
        """Docu"""
        letter_language: _vocabulary.LetterLanguage = search_letter_language(tex=facts.tex)
        text: str = normalize_pdf_text(text=facts.text)
        words: int = len(re.findall(r"\w+", text))

        errors: list[str] = []
        errors.extend(self._check_build(build_log=facts.build_log))
        errors.extend(self._check_pages(page_sizes=facts.page_sizes, words=words))
        errors.extend(self._check_umlauts(tex=facts.tex, raw_text=facts.text, text=text))
        errors.extend(self._check_language(text=text, letter_language=letter_language))
        errors.extend(self._check_content(text=text))
        errors.extend(
            self._check_recruiter_message(
                recruiter_message=facts.recruiter_message, letter_language=letter_language
            )
        )
        if words < self.application.min_words:
            errors.append(f"letter has {words} words, at least {self.application.min_words} are required")

        out: LetterReport = LetterReport(errors=errors, warnings=[], words=words, pages=len(facts.page_sizes))
        loguru.logger.debug(f"{out=}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_build(*, build_log: str) -> list[str]:
        """Docu"""
        if not build_log:
            return [f"{BUILD_LOG_NAME} is missing or empty: compile with scripts/build_letter.sh"]

        out: list[str] = []
        for line in build_log.splitlines():
            if line.startswith("!"):
                out.append(f"LaTeX error: {line}")
            if line.startswith("Missing character"):
                out.append(f"missing glyph: {line}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_pages(self, *, page_sizes: list[PageSize], words: int) -> list[str]:
        """Docu"""
        out: list[str] = []
        if not page_sizes:
            out.append("letter PDF has no pages")
        if len(page_sizes) > self.application.max_pages:
            out.append(
                f"letter PDF has {len(page_sizes)} pages, the limit is {self.application.max_pages}:"
                f" shorten the letter (now {words} words)"
            )
        not_a4: list[PageSize] = [page_size for page_size in page_sizes if not page_size.is_a4()]
        if not_a4:
            out.append(f"letter is not A4: {not_a4[0].width:.0f} x {not_a4[0].height:.0f} pt")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_umlauts(*, tex: str, raw_text: str, text: str) -> list[str]:
        """Docu"""
        out: list[str] = []
        artefacts: list[str] = UMLAUT_ARTEFACT_PATTERN.findall(raw_text)
        if artefacts:
            out.append(f"umlauts are built from accent + letter (use T1 fonts): {sorted(set(artefacts))}")

        body: str = tex.split("\\begin{document}", 1)[-1]
        code_lines: list[str] = [line.split("%", 1)[0] for line in body.splitlines()]
        source_words: set[str] = set(UMLAUT_WORD_PATTERN.findall("\n".join(code_lines)))
        text_casefold: str = text.casefold()
        missing: list[str] = sorted(word for word in source_words if word.casefold() not in text_casefold)
        if missing:
            out.append(f"umlaut words of the .tex are missing in the PDF text: {missing}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_language(*, text: str, letter_language: _vocabulary.LetterLanguage) -> list[str]:
        """Docu"""
        tokens: list[str] = re.findall(r"[a-zäöüß]+", text.casefold())
        german_count: int = sum(1 for token in tokens if token in GERMAN_WORDS)
        english_count: int = sum(1 for token in tokens if token in ENGLISH_WORDS)
        if max(german_count, english_count) < MIN_LANGUAGE_WORDS:
            return [f"letter is neither German nor English: {german_count=} {english_count=}"]

        detected: _vocabulary.LetterLanguage = (
            _vocabulary.LetterLanguage.de if german_count > english_count else _vocabulary.LetterLanguage.en
        )
        out: list[str] = []
        if detected != letter_language:
            out.append(f"letter is written in {detected}, the ranking asks for {letter_language}")
        if letter_language == _vocabulary.LetterLanguage.de:
            out.extend(f"German letter lacks {phrase!r}" for phrase in GERMAN_PHRASES if phrase not in text)
            transliterated: list[str] = sorted({token for token in tokens if token in TRANSLITERATED_WORDS})
            if transliterated:
                out.append(f"German letter spells umlauts as ae/oe/ue/ss: {transliterated}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_content(self, *, text: str) -> list[str]:
        """Docu"""
        text_casefold: str = text.casefold()
        out: list[str] = []
        if normalize_pdf_text(text=self.job.company).casefold() not in text_casefold:
            out.append(f"company name is missing: {self.job.company!r}")
        if normalize_pdf_text(text=self.job.title).casefold() not in text_casefold:
            out.append(f"exact job title is missing: {self.job.title!r}")

        leftovers: list[str] = [
            leftover
            for leftover in self.application.template_leftovers
            if leftover.casefold() in text_casefold
        ]
        if leftovers:
            out.append(f"template leftovers in the letter: {leftovers}")

        placeholders: list[str] = PLACEHOLDER_PATTERN.findall(text)
        if placeholders:
            out.append(f"placeholders in the letter: {placeholders}")

        other_companies: list[str] = sorted(
            company
            for company in set(self.applied_companies)
            if self._is_other_company_named(company=company, text=text)
        )
        if other_companies:
            out.append(f"other companies from applied.json are named: {other_companies}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_recruiter_message(
        self, *, recruiter_message: str | None, letter_language: _vocabulary.LetterLanguage
    ) -> list[str]:
        """Docu"""
        if recruiter_message is None:
            return [f"{_paths.RECRUITER_MESSAGE_NAME} is missing"]

        out: list[str] = []
        if len(recruiter_message) > MAX_RECRUITER_MESSAGE_CHARS:
            out.append(
                f"recruiter message has {len(recruiter_message)} characters,"
                f" at most {MAX_RECRUITER_MESSAGE_CHARS} are allowed"
            )
        if self.job.company not in recruiter_message:
            out.append(f"recruiter message lacks the company name: {self.job.company!r}")
        if self.job.title not in recruiter_message:
            out.append(f"recruiter message lacks the exact job title: {self.job.title!r}")
        if re.search(r"\bNAME\b", recruiter_message) is None:
            out.append("recruiter message lacks the placeholder NAME")
        # COMPANY, ROLE or X may be a word of the real company name or job title.
        message_without_title: str = recruiter_message.replace(self.job.title, "")
        message_without_facts: str = message_without_title.replace(self.job.company, "")
        placeholders: list[str] = [
            *PLACEHOLDER_PATTERN.findall(message_without_facts),
            *MESSAGE_PLACEHOLDER_PATTERN.findall(message_without_facts),
        ]
        if placeholders:
            out.append(f"placeholders in the recruiter message: {placeholders}")
        message_language: _vocabulary.LanguageCode | None = _job.detect_language(text=recruiter_message)
        if message_language is None:
            out.append(f"recruiter message language is unclear, the letter is in {letter_language}")
        elif message_language != letter_language:
            out.append(f"recruiter message is written in {message_language}, the letter in {letter_language}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _is_other_company_named(self, *, company: str, text: str) -> bool:
        """Docu"""
        if len(company) < MIN_COMPANY_NAME or company.casefold() == self.job.company.casefold():
            return False
        pattern: str = rf"\b{re.escape(company.casefold())}\b"
        out: bool = re.search(pattern, text.casefold()) is not None
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def normalize_pdf_text(*, text: str) -> str:
    """Docu"""
    # NFKC turns ligatures (U+FB00 "ff") back into letters; a hyphen before a lower-case line start is a
    # LaTeX word break, a hyphen before an upper-case one belongs to the word ("Data-\nScience").
    composed: str = unicodedata.normalize("NFKC", text)
    joined: str = re.sub(r"-\n(?=[a-zäöüß])", "", composed)
    hyphen_kept: str = re.sub(r"-\n(?=\S)", "-", joined)
    out: str = " ".join(hyphen_kept.split())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_letter_language(*, tex: str) -> _vocabulary.LetterLanguage:
    """Docu"""
    babel_languages: dict[str, _vocabulary.LetterLanguage] = {
        babel: language for language, babel in LANGUAGE_BABEL.items()
    }
    found: list[str] = BABEL_PATTERN.findall(tex)
    if len(found) != 1 or found[0] not in babel_languages:
        raise ValueError(f"letter needs exactly one babel language of {sorted(babel_languages)}: {found=}")
    out: _vocabulary.LetterLanguage = babel_languages[found[0]]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_letter_tex(*, folder: pathlib.Path) -> pathlib.Path:
    """Docu"""
    found: list[pathlib.Path] = sorted(folder.glob("MotLet_*.tex"))
    if len(found) != 1:
        raise ValueError(f"expected exactly one MotLet_*.tex in {folder}: {found=}")
    out: pathlib.Path = found[0]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_letter_tex(*, template: str, letter_language: _vocabulary.LetterLanguage) -> str:
    """Docu"""
    preamble: list[str] = [
        "% added by prepare-application: real umlaut glyphs (T1 + Latin Modern), language, A4 paper",
        "\\usepackage[utf8]{inputenc}",
        "\\usepackage[T1]{fontenc}",
        "\\usepackage{lmodern}",
        f"\\usepackage[{LANGUAGE_BABEL[letter_language]}]{{babel}}",
        "\\usepackage{geometry}",
        "\\geometry{a4paper}",
    ]
    if letter_language == _vocabulary.LetterLanguage.de:
        preamble.append("\\renewcommand{\\subjectname}{Betreff}")

    lines: list[str] = template.splitlines()
    class_lines: list[int] = [index for index, line in enumerate(lines) if line.startswith("\\documentclass")]
    if len(class_lines) != 1:
        raise ValueError(f"template needs exactly one \\documentclass line: {class_lines=}")

    insert_at: int = class_lines[0] + 1
    out: str = "\n".join([*lines[:insert_at], *preamble, *lines[insert_at:]]) + "\n"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_requirements_skeleton(
    *, job: _job.Job, letter_language: _vocabulary.LetterLanguage, files: list[str]
) -> str:
    """Docu"""
    apply_url: str = str(job.external_apply_url or job.description_url or job.url)
    lines: list[str] = [
        f"# Application requirements: {job.title} at {job.company}",
        "",
        "- How to apply: unknown",
        f"- Apply URL: {apply_url}",
        "- Submission format: unknown",
        "- Size limit: unknown",
        f"- Language: {letter_language}",
        "- Deadline: unknown",
        "- Required documents: unknown",
        "- Still to add by the owner: none known",
        "",
        FILES_HEADING,
        "",
        *[f"- {file_name}" for file_name in files],
    ]
    out: str = "\n".join(lines) + "\n"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_listed_files(*, requirements: str) -> list[str]:
    """Docu"""
    if FILES_HEADING not in requirements:
        raise ValueError(f"{_paths.REQUIREMENTS_NAME} has no '{FILES_HEADING}' section")
    section: str = requirements.split(FILES_HEADING, 1)[1].split("\n#", 1)[0]
    out: list[str] = re.findall(r"^- (.+?)\s*$", section, re.MULTILINE)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def prepare_application(*, paths: _paths.Paths, settings: _config.Settings, rank: int) -> PreparedApplication:
    """Docu"""
    ranking: _ranking.Ranking = _ranking.Ranking.from_file(path=paths.ranking())
    ranked_job: _ranking.RankedJob = ranking.search_rank(rank=rank)
    jobs_by_id: dict[str, _job.Job] = _job.load_jobs_by_id(path=paths.raw_jobs())
    if ranked_job.job_id not in jobs_by_id:
        raise ValueError(f"ranked job is not in raw_jobs.json: {ranked_job.job_id=}")
    job: _job.Job = jobs_by_id[ranked_job.job_id]

    folder_name: str = _naming.build_folder_name(company=job.company, position=job.title)
    folder: pathlib.Path = paths.applications_dir() / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    _io.write_text_atomic(path=folder / _paths.JOB_POSTING_NAME, text=job.model_dump_json(indent=2))
    # ______________________________________________________________________________________________________

    template: str = (paths.latex_sample_dir() / TEMPLATE_NAME).read_text(encoding="utf-8")
    tex_path: pathlib.Path = folder / f"MotLet_{folder_name}.tex"
    tex_path.write_text(
        build_letter_tex(template=template, letter_language=ranked_job.letter_language), encoding="utf-8"
    )
    shutil.copy2(paths.latex_sample_dir() / CLASS_NAME, folder / CLASS_NAME)

    documents: list[str] = settings.application.default_documents
    missing: list[str] = [name for name in documents if not (paths.resources_dir() / name).exists()]
    if missing:
        raise ValueError(f"default documents are missing in {paths.resources_dir()}: {missing}")
    for name in documents:
        shutil.copy2(paths.resources_dir() / name, folder / name)
    # The Job CV starts from this copy, so a later Master CV update leaves this application alone.
    shutil.copy2(paths.master_cv_tex(), folder / _paths.MASTER_CV_COPY_NAME)
    # ______________________________________________________________________________________________________

    requirements: str = build_requirements_skeleton(
        job=job,
        letter_language=ranked_job.letter_language,
        files=[tex_path.with_suffix(".pdf").name, *documents],
    )
    (folder / _paths.REQUIREMENTS_NAME).write_text(requirements, encoding="utf-8")
    loguru.logger.info(f"prepared {folder}")

    out: PreparedApplication = PreparedApplication(folder=folder, tex=tex_path, ranked_job=ranked_job)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def check_pdfs_open(*, pdfs: list[pathlib.Path]) -> list[str]:
    """Docu"""
    out: list[str] = []
    for pdf in pdfs:
        try:
            page_count: int = len(pypdf.PdfReader(pdf).pages)
        except pypdf.errors.PdfReadError as exc:
            out.append(f"PDF does not open: {pdf.name}: {exc}")
            continue
        if page_count == 0:
            out.append(f"PDF has no pages: {pdf.name}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_never_attached(*, names: list[str], prefixes: list[str]) -> list[str]:
    """Docu"""
    out: list[str] = []
    for name in names:
        for prefix in prefixes:
            if name.startswith(prefix):
                out.append(name)
                break
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_merged_path(*, folder: pathlib.Path) -> pathlib.Path:
    """Docu"""
    out: pathlib.Path = folder / f"{MERGED_PREFIX}{folder.name}_merged.pdf"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def write_checked_merged_pdf(
    *, folder: pathlib.Path, inputs: list[pathlib.Path], application: _config.ApplicationSettings
) -> _report.CheckReport:
    """Docu"""
    merged: pathlib.Path = build_merged_path(folder=folder)
    compressed: pathlib.Path = _pdf_merge.build_compressed_path(output=merged)
    compressed.unlink(missing_ok=True)
    expected_pages: int = sum(len(pypdf.PdfReader(pdf).pages) for pdf in inputs)
    _pdf_merge.merge_pdfs(inputs=inputs, output=merged)
    pages: int = len(pypdf.PdfReader(merged).pages)
    loguru.logger.info(f"merged {[pdf.name for pdf in inputs]} into {merged.name} ({pages} pages)")
    smallest: pathlib.Path = merged
    if _pdf_merge.compute_size_mb(path=merged) > application.max_merged_mb:
        _pdf_merge.compress_pdf(source=merged, output=compressed)
        smallest = compressed
    # ______________________________________________________________________________________________________

    errors: list[str] = []
    warnings: list[str] = []
    if pages != expected_pages:
        errors.append(f"merged PDF has {pages} pages, the inputs have {expected_pages}")
    smallest_mb: float = _pdf_merge.compute_size_mb(path=smallest)
    if smallest_mb > application.max_merged_mb:
        warnings.append(f"{smallest.name} has {smallest_mb:.1f} MB, more than {application.max_merged_mb} MB")
    requirements: str = (folder / _paths.REQUIREMENTS_NAME).read_text(encoding="utf-8")
    size_limit_mb: float | None = _excel.Requirements.from_markdown(text=requirements).size_limit_mb
    if size_limit_mb is not None and smallest_mb > size_limit_mb:
        errors.append(f"{smallest.name} has {smallest_mb:.1f} MB, the posting allows {size_limit_mb} MB")
    out: _report.CheckReport = _report.CheckReport(errors=errors, warnings=warnings)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def rebuild_merged_pdf_with_job_cv(*, folder: pathlib.Path, application: _config.ApplicationSettings) -> None:
    """Docu"""
    merged: pathlib.Path = build_merged_path(folder=folder)
    # finish-application names each bookmark after its input file; that keeps the writer's order.
    titles: list[str] = [
        item.title for item in pypdf.PdfReader(merged).outline if isinstance(item, pypdf.generic.Destination)
    ]
    cv_name: str = application.default_documents[0]
    inputs: list[pathlib.Path] = [
        folder / (_paths.JOB_CV_NAME if f"{title}.pdf" == cv_name else f"{title}.pdf") for title in titles
    ]
    if folder / _paths.JOB_CV_NAME not in inputs:
        raise ValueError(f"merged PDF has no {cv_name} to replace with the Job CV: {merged} {titles=}")
    report: _report.CheckReport = write_checked_merged_pdf(
        folder=folder, inputs=inputs, application=application
    )
    if report.errors:
        raise RuntimeError(f"merged PDF with the Job CV fails its checks: {merged} {report.errors}")
    if report.warnings:
        loguru.logger.warning(f"merged PDF with the Job CV: {report.warnings}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def finish_application(
    *, folder: pathlib.Path, settings: _config.Settings, writer_result: _writer.WriterResult
) -> _report.CheckReport:
    """Docu"""
    job: _job.Job = _job.Job.model_validate_json((folder / _paths.JOB_POSTING_NAME).read_bytes())
    letter_pdf: pathlib.Path = search_letter_tex(folder=folder).with_suffix(".pdf")
    requirements: str = (folder / _paths.REQUIREMENTS_NAME).read_text(encoding="utf-8")

    errors: list[str] = []
    expected_name: str = _naming.build_folder_name(company=job.company, position=job.title)
    if folder.name != expected_name:
        errors.append(f"folder name is {folder.name!r}, expected {expected_name!r}")
    if not letter_pdf.exists():
        errors.append(f"letter PDF is missing: {letter_pdf.name}")
    if not (folder / _paths.RECRUITER_MESSAGE_NAME).is_file():
        errors.append(f"{_paths.RECRUITER_MESSAGE_NAME} is missing")
    missing: list[str] = [
        name for name in search_listed_files(requirements=requirements) if not (folder / name).exists()
    ]
    if missing:
        errors.append(f"files listed in {_paths.REQUIREMENTS_NAME} are missing: {missing}")
    if errors:
        return _report.CheckReport(errors=errors, warnings=[])
    # ______________________________________________________________________________________________________

    documents: list[pathlib.Path] = [folder / name for name in writer_result.documents]
    absent: list[str] = [document.name for document in documents if not document.is_file()]
    if absent:
        errors.append(f"documents of the writer result are not in the folder: {absent}")
    if letter_pdf in documents:
        errors.append(f"documents of the writer result contain the letter: {letter_pdf.name}")
    never_attached: list[str] = search_never_attached(
        names=writer_result.documents, prefixes=settings.application.never_attach
    )
    if never_attached:
        errors.append(f"documents of the writer result match [application] never_attach: {never_attached}")
    inputs: list[pathlib.Path] = [letter_pdf, *documents]
    if errors:
        return _report.CheckReport(errors=errors, warnings=[])
    errors.extend(check_pdfs_open(pdfs=inputs))
    if errors:
        return _report.CheckReport(errors=errors, warnings=[])

    merged_report: _report.CheckReport = write_checked_merged_pdf(
        folder=folder, inputs=inputs, application=settings.application
    )
    # ______________________________________________________________________________________________________

    warnings: list[str] = []
    left_out: list[str] = [
        pdf.name
        for pdf in sorted(folder.glob("*.pdf"))
        if pdf not in inputs and not pdf.name.startswith(MERGED_PREFIX) and pdf.name != _paths.CV_DIFF_NAME
    ]
    if left_out:
        warnings.append(f"PDFs in the folder that are not in the merged PDF: {left_out}")
    if writer_result.missing_documents:
        warnings.append(f"documents the owner must still provide: {writer_result.missing_documents}")

    out: _report.CheckReport = _report.CheckReport(
        errors=merged_report.errors, warnings=[*warnings, *merged_report.warnings]
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def prepare_main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="Prepare one application folder.")
    parser.add_argument("--rank", type=int, required=True)
    args: argparse.Namespace = parser.parse_args()

    paths: _paths.Paths = _paths.Paths(root=args.root.resolve(), date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    prepared: PreparedApplication = prepare_application(paths=paths, settings=settings, rank=args.rank)
    _io.emit(model=prepared)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def check_main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="Check a compiled motivation letter.")
    parser.add_argument("--folder", type=pathlib.Path, required=True)
    args: argparse.Namespace = parser.parse_args()

    paths: _paths.Paths = _paths.Paths(root=args.root.resolve(), date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    folder: pathlib.Path = args.folder.resolve()
    applied: list[_applied.AppliedEntry] = _applied.load_applied(path=paths.applied())
    checker: LetterChecker = LetterChecker(
        job=_job.Job.model_validate_json((folder / _paths.JOB_POSTING_NAME).read_bytes()),
        application=settings.application,
        applied_companies=[entry.company for entry in applied],
    )
    letter_report: LetterReport = checker.check(facts=LetterFacts.from_folder(folder=folder))
    cv_errors: list[str] = _cv.check_cv_changes(
        paths=paths,
        section_title=settings.application.cv_skills_section,
        path=folder / _paths.CV_CHANGES_NAME,
    )
    report: LetterReport = letter_report.model_copy(update={"errors": [*letter_report.errors, *cv_errors]})
    _io.emit(model=report)
    sys.exit(report.compute_exit_code())


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def finish_main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="Merge and check one application folder.")
    parser.add_argument("--folder", type=pathlib.Path, required=True)
    parser.add_argument(
        "--writer-json", type=pathlib.Path, required=True, help="the writer agent's JSON result"
    )
    args: argparse.Namespace = parser.parse_args()

    paths: _paths.Paths = _paths.Paths(root=args.root.resolve(), date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    writer_result: _writer.WriterResult = _writer.WriterResult.model_validate_json(
        args.writer_json.read_bytes()
    )
    report: _report.CheckReport = finish_application(
        folder=args.folder.resolve(), settings=settings, writer_result=writer_result
    )
    _io.emit(model=report)
    sys.exit(report.compute_exit_code())
