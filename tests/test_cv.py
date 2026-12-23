"""Docu"""

import datetime
import pathlib
import typing

import pydantic
import pytest

import bot.model._cv
from bot.common import _paths, _vocabulary
from bot.core import _cv

SKILLS_TITLE: str = "SKILLS"
MASTER_TEX: str = (
    "\\documentclass{article}\n"
    "\\begin{document}\n"
    "\\cvsection{SUMMARY}\n\\begin{cvblock}%\n\\cvlead{Data Scientist} with Python\n\\end{cvblock}\n"
    "\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
    "\\cvlead{ML \\& Data} PyTorch | Context \\& State\nManagement | SQL\n\n"
    "\\cvlead{Cloud} Docker | Kubernetes % review\n"
    "\\end{cvblock}\n"
    "\\cvsection{EXPERIENCE}\nBuilt Airflow pipelines.\n"
    "\\end{document}\n"
)
PROFILE: str = "# Profile\n\n- Built a streaming job with Apache Spark\n  on Databricks (2024).\n"
ADD_SPARK: bot.model._cv.CVChange = bot.model._cv.CVChange(
    action=_vocabulary.CVChangeAction.add,
    term="Spark & Streaming",
    group="ML & Data",
    evidence="Built a streaming job with Apache Spark on Databricks",
)
REMOVE_SQL: bot.model._cv.CVChange = bot.model._cv.CVChange(
    action=_vocabulary.CVChangeAction.remove, term="sql", group="ML & Data", evidence=None
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_checker() -> _cv.CVChangeChecker:
    """Docu"""
    out: _cv.CVChangeChecker = _cv.CVChangeChecker(
        skills_section=_cv.SkillsSection.from_tex(tex=MASTER_TEX, title=SKILLS_TITLE), profile=PROFILE
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_cv_removes_and_adds_terms_only_in_the_skills_section() -> None:
    """Docu"""
    job_cv: str = _cv.build_job_cv_tex(
        master_tex=MASTER_TEX, section_title=SKILLS_TITLE, changes=[ADD_SPARK, REMOVE_SQL]
    )
    assert job_cv == (
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\cvsection{SUMMARY}\n\\begin{cvblock}%\n\\cvlead{Data Scientist} with Python\n\\end{cvblock}\n"
        "\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
        "\\cvlead{ML \\& Data} PyTorch | Context \\& State\nManagement | Spark \\& Streaming\n\n"
        "\\cvlead{Cloud} Docker | Kubernetes\n"
        "\\end{cvblock}\n"
        "\\cvsection{EXPERIENCE}\nBuilt Airflow pipelines.\n"
        "\\end{document}\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_cv_without_changes_keeps_the_skills() -> None:
    """Docu"""
    job_cv: str = _cv.build_job_cv_tex(master_tex=MASTER_TEX, section_title=SKILLS_TITLE, changes=[])
    assert "\\cvlead{ML \\& Data} PyTorch | Context \\& State\nManagement | SQL\n" in job_cv


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_cv_keeps_the_line_layout_of_each_skills_group() -> None:
    """Docu"""
    master_tex: str = (
        "\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
        "\\cvlead{ML} PyTorch |\nSQL | dbt |\nSpark\n\n"
        "\\cvlead{Docs} OCR | LayoutLM |\n\n"
        "\\cvlead{Cloud} Docker |\nAKS\n"
        "\\end{cvblock}\n"
    )
    add_lilt: bot.model._cv.CVChange = ADD_SPARK.model_copy(update={"term": "LiLT", "group": "Docs"})
    remove_dbt: bot.model._cv.CVChange = REMOVE_SQL.model_copy(update={"term": "dbt", "group": "ML"})

    job_cv: str = _cv.build_job_cv_tex(
        master_tex=master_tex, section_title=SKILLS_TITLE, changes=[add_lilt, remove_dbt]
    )

    assert job_cv == (
        "\\cvsection{SKILLS}\n\\begin{cvblock}%\n"
        "\\cvlead{ML} PyTorch |\nSQL |\nSpark\n\n"
        "\\cvlead{Docs} OCR | LayoutLM | LiLT\n\n"
        "\\cvlead{Cloud} Docker |\nAKS\n"
        "\\end{cvblock}\n"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_diff_tex_strikes_removed_terms_red_and_shows_added_terms_green() -> None:
    """Docu"""
    diff_tex: str = _cv.build_diff_tex(
        master_tex=MASTER_TEX, section_title=SKILLS_TITLE, changes=[ADD_SPARK, REMOVE_SQL]
    )
    assert diff_tex.startswith("\\documentclass{article}\n\\usepackage[normalem]{ulem}\n\\begin{document}\n")
    assert (
        "\\cvlead{ML \\& Data} PyTorch | Context \\& State\nManagement | {\\color{red}\\sout{SQL}}"
        " | {\\color{green!50!black}Spark \\& Streaming}\n"
    ) in diff_tex


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_missing_skills_section_raises() -> None:
    """Docu"""
    with pytest.raises(ValueError) as exc_info:
        _cv.SkillsSection.from_tex(tex=MASTER_TEX, title="TECHNICAL SKILLS")
    assert "TECHNICAL SKILLS" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CheckCase(typing.NamedTuple):
    """Docu"""

    change: bot.model._cv.CVChange
    expected: list[str]


check_cases: list[CheckCase] = [
    CheckCase(change=ADD_SPARK, expected=[]),
    CheckCase(change=REMOVE_SQL, expected=[]),
    CheckCase(
        change=ADD_SPARK.model_copy(update={"group": "Experience"}),
        expected=[
            "CV change 'Spark & Streaming': group 'Experience' is not in the skills section of the Master CV"
        ],
    ),
    CheckCase(
        change=REMOVE_SQL.model_copy(update={"term": "Airflow"}),
        expected=["CV change 'Airflow': the term is not in group 'ML & Data' of the Master CV"],
    ),
    CheckCase(
        change=ADD_SPARK.model_copy(update={"term": "Kubernetes"}),
        expected=["CV change 'Kubernetes': the term is already in the skills section"],
    ),
    CheckCase(
        change=ADD_SPARK.model_copy(update={"evidence": "Ran Spark clusters for five years"}),
        expected=[
            "CV change 'Spark & Streaming': the evidence is not a quote from data/profile.md:"
            " 'Ran Spark clusters for five years'"
        ],
    ),
    CheckCase(
        change=ADD_SPARK.model_copy(update={"term": "\\textbf{Spark}"}),
        expected=[
            "CV change '\\\\textbf{Spark}':"
            " the term must be plain text without LaTeX, braces, '|', '~' or '^'"
        ],
    ),
    CheckCase(
        change=ADD_SPARK.model_copy(update={"term": "Spark~Streaming"}),
        expected=[
            "CV change 'Spark~Streaming': the term must be plain text without LaTeX, braces, '|', '~' or '^'"
        ],
    ),
    CheckCase(
        change=ADD_SPARK.model_copy(update={"term": "C^2"}),
        expected=["CV change 'C^2': the term must be plain text without LaTeX, braces, '|', '~' or '^'"],
    ),
]


@pytest.mark.parametrize("case", check_cases)
def test_check_cv_change(case: CheckCase) -> None:
    """Docu"""
    cv_changes: bot.model._cv.CVChanges = bot.model._cv.CVChanges(keywords=["Spark"], changes=[case.change])
    assert _build_checker().check(cv_changes=cv_changes) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_check_without_posting_keywords_is_an_error() -> None:
    """Docu"""
    cv_changes: bot.model._cv.CVChanges = bot.model._cv.CVChanges(keywords=[], changes=[])
    assert _build_checker().check(cv_changes=cv_changes) == [
        "cv_changes.json lists no keywords of the posting"
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_check_file_reports_a_missing_file(tmp_path: pathlib.Path) -> None:
    """Docu"""
    assert _build_checker().check_file(path=tmp_path / "cv_changes.json") == ["cv_changes.json is missing"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_check_file_reports_an_invalid_file(tmp_path: pathlib.Path) -> None:
    """Docu"""
    path: pathlib.Path = tmp_path / "cv_changes.json"
    path.write_text('{"keywords": ["Spark"]}', encoding="utf-8")

    errors: list[str] = _build_checker().check_file(path=path)
    assert len(errors) == 1
    assert errors[0].startswith("cv_changes.json is invalid: ")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_keyword_score_before_and_after_the_changes() -> None:
    """Docu"""
    keywords: list[str] = ["PyTorch", "Airflow", "Spark & Streaming", "Kafka"]
    score: bot.model._cv.KeywordScore = _cv.build_keyword_score(
        keywords=keywords, master_tex=MASTER_TEX, section_title=SKILLS_TITLE, changes=[ADD_SPARK, REMOVE_SQL]
    )
    assert score == bot.model._cv.KeywordScore(
        keywords=keywords,
        before=2 / 4,
        after=3 / 4,
        missing_before=["Spark & Streaming", "Kafka"],
        missing_after=["Kafka"],
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_cv_change_term_is_stripped() -> None:
    """Docu"""
    change: bot.model._cv.CVChange = bot.model._cv.CVChange.model_validate(
        {"action": "remove", "term": " SQL \n", "group": "ML & Data", "evidence": None}
    )
    assert change.term == "SQL"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class EvidenceCase(typing.NamedTuple):
    """Docu"""

    change: dict[str, pydantic.JsonValue]
    expected: str


evidence_cases: list[EvidenceCase] = [
    EvidenceCase(
        change={"action": "add", "term": "Spark", "group": "Tools", "evidence": None},
        expected="an added term needs evidence, a quote from data/profile.md",
    ),
    EvidenceCase(
        change={"action": "add", "term": "Spark", "group": "Tools", "evidence": "  "},
        expected="an added term needs evidence, a quote from data/profile.md",
    ),
    EvidenceCase(
        change={"action": "remove", "term": "SQL", "group": "Tools", "evidence": "SQL"},
        expected="a removed term has no evidence",
    ),
]


@pytest.mark.parametrize("case", evidence_cases)
def test_cv_change_evidence_must_match_the_action(case: EvidenceCase) -> None:
    """Docu"""
    with pytest.raises(pydantic.ValidationError) as exc_info:
        bot.model._cv.CVChange.model_validate(case.change)
    assert case.expected in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_cv_check_without_master_cv_and_profile_is_an_error(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 20))
    assert not paths.master_cv_tex().exists()
    assert not paths.profile().exists()

    errors: list[str] = _cv.check_cv_changes(
        paths=paths, section_title=SKILLS_TITLE, path=tmp_path / "cv_changes.json"
    )

    assert errors == [
        f"Master CV is missing: {tmp_path}/resources/cv/CV.tex",
        f"profile is missing: {tmp_path}/data/profile.md",
    ]
