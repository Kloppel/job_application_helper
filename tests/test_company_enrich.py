"""Docu"""

import datetime
import json
import pathlib
import typing

import pydantic
import pytest

from bot.browser import _company_enrich
from bot.common import _config
from bot.model import _enrich, _job, _link_log

LONG_TEXT: str = (
    "We build forecasting models for European power grids. You own models from the first notebook to "
    "production monitoring, work with Python, PyTorch and SQL, and explain results to grid operators. "
    "You hold a degree in physics, mathematics or a related field and have three years of experience "
    "with time series. We offer a hybrid role in Berlin, 30 days of holiday and a learning budget."
)
SCHOTT_TITLE: str = "SpezialistIn Chemische Analytik (m/w/d)*"
BODY: str = (
    "<p>Wir suchen Verstärkung für unser Team im Bereich chemische Analytik.</p>"
    "<ul><li>Analyse von Glas- und Keramikproben mit ICP-MS und Röntgenfluoreszenz</li>"
    "<li>Auswertung und Dokumentation der Ergebnisse</li></ul>"
    "<p>Ihr Profil: abgeschlossenes Studium der Chemie, Physik oder Materialwissenschaft, "
    "Erfahrung in der instrumentellen Analytik, sehr gute Deutsch- und Englischkenntnisse.</p>"
)
TASKS: str = "\n".join(
    [
        f"- Aufgabe {number}: Analytische Methoden der Röntgenfluoreszenz weiterentwickeln und bewerten"
        for number in range(8)
    ]
)
PROFILE: str = "\n".join(
    [
        f"- Anforderung {number}: Studium der Chemie oder Physik mit Erfahrung in der Spektroskopie"
        for number in range(6)
    ]
)
# Text of an ATS application form (umantis, KPMG 2026-11-03), shortened.
FORM: str = (
    "(Senior) Consultant - FS Consulting - Quantitative Risk & AI\nLogin\n"
    "Click on Login if you have already set up your profile.\nPersonal data\nTitle\nFirst name\nLast name\n"
    "Email address/login\nDate of birth\nCell phone\nDocuments\n"
    "Please upload your documents as PDFs (no zip-files please).\nResume\nMaximum 50 MB\nData release\n"
    "Please confirm\nI have read the privacy statement and understand that KPMG AG collects, retains and "
    "processes my data.\nContinue\nCancel"
)
CONFIG: _config.CompanyEnrichConfig = _config.CompanyEnrichConfig(
    min_description=200,
    title_match=0.5,
    delay_s=_config.DelayRange(min_s=3.0, max_s=8.0),
    linkedin_fallback=True,
    job_boards=[],
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_view(*, job_id: str, tool: str) -> _link_log.LinkVisit:
    """Docu"""
    out: _link_log.LinkVisit = _link_log.LinkVisit(
        ts=datetime.datetime(2026, 12, 7, 8, tzinfo=datetime.UTC),
        tool=tool,
        kind=_link_log.LinkKind.linkedin_view,
        job_id=job_id,
        url="https://www.linkedin.com/jobs/view/1/",
        final_url="https://www.linkedin.com/jobs/view/1/",
        result=_link_log.VisitResult.ok,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class HtmlTextCase(typing.NamedTuple):
    """Docu"""

    markup: str
    expected: str


html_text_cases: list[HtmlTextCase] = [
    HtmlTextCase(
        markup="<p>Hallo &amp; willkommen</p><ul><li>Python</li><li>SQL</li></ul>",
        expected="Hallo & willkommen\n\n- Python\n- SQL",
    ),
    HtmlTextCase(markup="&lt;p&gt;Hallo &amp;amp; Tschüss&lt;/p&gt;", expected="Hallo & Tschüss"),
]


@pytest.mark.parametrize("case", html_text_cases)
def test_html_to_text_keeps_paragraphs_and_bullets(case: HtmlTextCase) -> None:
    """Docu"""
    assert _company_enrich.html_to_text(markup=case.markup) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_json_ld_job_posting_is_found_inside_a_graph() -> None:
    """Docu"""
    markup: str = (
        "<html><head><script type='application/ld+json'>{not json}</script>"
        '<script type="application/ld+json">{"@context": "https://schema.org", "@graph": ['
        '{"@type": "Organization", "name": "Acme"},'
        '{"@type": "JobPosting", "title": "Data Scientist (m/w/d)",'
        ' "description": "&lt;p&gt;Forecasting &amp;amp; grids&lt;/p&gt;"}]}'
        "</script></head><body></body></html>"
    )

    expected: _company_enrich.JsonLdPosting = _company_enrich.JsonLdPosting(
        title="Data Scientist (m/w/d)", description="Forecasting & grids"
    )
    assert _company_enrich.extract_job_posting(markup=markup) == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class TitleCase(typing.NamedTuple):
    """Docu"""

    job_title: str
    found: str
    expected: float


title_cases: list[TitleCase] = [
    TitleCase(job_title="Data Scientist (m/w/d)", found="Data Scientist", expected=1.0),
    TitleCase(job_title=SCHOTT_TITLE, found="Spezialist*in Chemische Analytik (w/m/d)", expected=1.0),
    TitleCase(
        job_title="Senior Data Scientist – NLP", found="Data Scientist (NLP) (all genders)", expected=0.75
    ),
    TitleCase(job_title="Data Scientist (m/w/d)", found="Financial Controller", expected=0.0),
    TitleCase(job_title="Data Scientist", found="", expected=0.0),
]


@pytest.mark.parametrize("case", title_cases)
def test_title_score_ignores_gender_tags_and_star_forms(case: TitleCase) -> None:
    """Docu"""
    score: float = _company_enrich.compute_title_score(job_title=case.job_title, found=case.found)
    assert score == pytest.approx(case.expected)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_clean_description_cuts_tagline_buttons_and_faq_but_keeps_contact() -> None:
    """Docu"""
    text: str = (
        "Bei uns arbeiten 17.400 Expertinnen und Experten weltweit!\nMerken\nTeilen\n"
        f"{SCHOTT_TITLE}\nIhre Aufgaben\n{TASKS}\nIhr Profil\n{PROFILE}\n"
        "Jetzt bewerben\nIhr Kontakt\nErika Mustermann, Tel. +49 30 1234567\nIhre Aufgaben\n"
        "Bewerbungstipps\nAuf welchen Wegen kann ich mich bewerben?\nWie läuft der Bewerbungsprozess ab?\n"
        "Ähnliche Jobs\nLaborant (m/w/d)"
    )

    cleaned: str = _company_enrich.clean_description(text=text, job_title=SCHOTT_TITLE, min_chars=200)
    assert cleaned == f"{SCHOTT_TITLE}\nIhre Aufgaben\n{TASKS}\nIhr Profil\n{PROFILE}\n" + (
        "Ihr Kontakt\nErika Mustermann, Tel. +49 30 1234567"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_clean_description_ignores_a_trailer_word_early() -> None:
    """Docu"""
    text: str = f"FAQ\nData Scientist (m/w/d)\n{TASKS}\n{PROFILE}"

    cleaned: str = _company_enrich.clean_description(text=text, job_title="Data Scientist", min_chars=200)
    assert cleaned == f"Data Scientist (m/w/d)\n{TASKS}\n{PROFILE}"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_clean_description_refuses_to_cut_more_than_half() -> None:
    """Docu"""
    wishes: str = PROFILE.replace("Anforderung", "Wunsch")
    text: str = f"{TASKS}\nDatenschutz\n{PROFILE}\n{wishes}"
    assert len(TASKS) < len(text) / 2
    assert len(TASKS) > len(text) * 0.4

    cleaned: str = _company_enrich.clean_description(text=text, job_title="Data Scientist", min_chars=200)
    assert cleaned == text


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_page_with_matching_json_ld_gives_its_description(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    markup: str = (
        '<script type="application/ld+json">{"@type": "JobPosting", "title": "Data Scientist",'
        f' "description": "{LONG_TEXT}"}}</script><footer>Acme GmbH</footer>'
    )
    job: _job.Job = job_factory()

    verdict: _company_enrich.PageVerdict = _company_enrich.judge_page(
        page=_company_enrich.EmployerPage(markup=markup, page_title="Careers", heading=""),
        job=job,
        config=CONFIG,
    )
    expected: _company_enrich.PageVerdict = _company_enrich.PageVerdict(
        description=LONG_TEXT, chars_before=382, is_company_mentioned=True
    )
    assert verdict == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RejectCase(typing.NamedTuple):
    """Docu"""

    markup: str
    page_title: str
    heading: str
    expected: str


reject_cases: list[RejectCase] = [
    RejectCase(
        markup=(
            '<script type="application/ld+json">{"@type": "JobPosting", "title": "Sales Manager",'
            f' "description": "{LONG_TEXT}"}}</script>'
        ),
        page_title="Careers",
        heading="",
        expected="JSON-LD title does not match: 'Sales Manager'",
    ),
    RejectCase(
        markup=(
            '<script type="application/ld+json">{"@type": "JobPosting", "title": "Data Scientist",'
            f' "description": "<p>Diese Stelle ist leider nicht mehr verfügbar.</p>{LONG_TEXT}"}}</script>'
        ),
        page_title="Careers",
        heading="",
        expected="posting expired",
    ),
    RejectCase(
        markup=(
            '<script type="application/ld+json">{"@type": "JobPosting", "title": "Data Scientist",'
            f' "description": "<p>This job is no longer available.</p>{LONG_TEXT}"}}</script>'
        ),
        page_title="Careers",
        heading="",
        expected="posting expired",
    ),
    RejectCase(
        markup=(
            '<script type="application/ld+json">{"@type": "JobPosting", "title": "Data Scientist",'
            ' "description": "<p>Kurz.</p>"}</script>'
        ),
        page_title="Careers",
        heading="",
        expected="JSON-LD description is too short",
    ),
    RejectCase(
        markup="<html><body><main>" + FORM.replace("\n", "<br>") + "</main></body></html>",
        page_title="KPMG",
        heading="Data Scientist",
        expected="page is an application form",
    ),
]


@pytest.mark.parametrize("case", reject_cases)
def test_wrong_expired_short_and_form_pages_are_rejected(
    case: RejectCase, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    job: _job.Job = job_factory()

    verdict: _company_enrich.PageVerdict = _company_enrich.judge_page(
        page=_company_enrich.EmployerPage(
            markup=case.markup, page_title=case.page_title, heading=case.heading
        ),
        job=job,
        config=CONFIG,
    )
    assert verdict == _company_enrich.PageVerdict(reason=case.expected)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_page_without_json_ld_gives_its_main_text(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    markup: str = (
        "<html><head><title>Data Scientist | Acme Careers</title></head><body>"
        f"<nav>Home Jobs About</nav><article><h1>Data Scientist</h1><p>{LONG_TEXT}</p></article>"
        "<footer>Imprint Privacy</footer></body></html>"
    )
    job: _job.Job = job_factory()

    verdict: _company_enrich.PageVerdict = _company_enrich.judge_page(
        page=_company_enrich.EmployerPage(
            markup=markup, page_title="Data Scientist | Acme Careers", heading="Data Scientist"
        ),
        job=job,
        config=CONFIG,
    )
    expected: _company_enrich.PageVerdict = _company_enrich.PageVerdict(
        description=f"Data Scientist\n{LONG_TEXT}", chars_before=397, is_company_mentioned=True
    )
    assert verdict == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_text_inside_shadow_roots_is_found(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    # What Element.getHTML({shadowRoots}) returns for a web-component careers page.
    markup: str = (
        f"<html><head><title>SCHOTT | {SCHOTT_TITLE}</title></head><body>"
        '<schott-posting-container><template shadowrootmode="open"><section><h2>Ihre Aufgaben</h2>'
        f"{BODY}{BODY}</section></template></schott-posting-container></body></html>"
    )
    schott_job: _job.Job = job_factory(title=SCHOTT_TITLE, company="SCHOTT")

    verdict: _company_enrich.PageVerdict = _company_enrich.judge_page(
        page=_company_enrich.EmployerPage(markup=markup, page_title=f"SCHOTT | {SCHOTT_TITLE}", heading=""),
        job=schott_job,
        config=CONFIG,
    )
    expected: _company_enrich.PageVerdict = _company_enrich.PageVerdict(
        description=(
            "Ihre Aufgaben\n"
            "Wir suchen Verstärkung für unser Team im Bereich chemische Analytik.\n"
            "- Analyse von Glas- und Keramikproben mit ICP-MS und Röntgenfluoreszenz\n"
            "- Auswertung und Dokumentation der Ergebnisse\n"
            "Ihr Profil: abgeschlossenes Studium der Chemie, Physik oder Materialwissenschaft, "
            "Erfahrung in der instrumentellen Analytik, sehr gute Deutsch- und Englischkenntnisse."
        ),
        chars_before=723,
        is_company_mentioned=True,
    )
    assert verdict == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RefreshCase(typing.NamedTuple):
    """Docu"""

    markup: str
    expected: str | None


refresh_cases: list[RefreshCase] = [
    RefreshCase(
        markup='<head><meta http-equiv="refresh" content="0; URL=\'/job/42?utm_source=bb\'"></head>',
        expected="https://jobs.acme.com/job/42?utm_source=bb",
    ),
    RefreshCase(markup="<head><title>Data Scientist</title></head>", expected=None),
]


@pytest.mark.parametrize("case", refresh_cases)
def test_redirect_page_target_is_found(case: RefreshCase) -> None:
    """Docu"""
    target: str | None = _company_enrich.search_refresh_url(
        markup=case.markup, base_url="https://jobs.acme.com/redirect/7"
    )
    assert target == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_link_log_appends_one_json_line_per_visit(tmp_path: pathlib.Path) -> None:
    """Docu"""
    links_path: pathlib.Path = tmp_path / "links.jsonl"
    visit: _link_log.LinkVisit = _link_log.LinkVisit(
        ts=datetime.datetime(2026, 12, 7, 8, tzinfo=datetime.UTC),
        tool="company-enrich",
        kind=_link_log.LinkKind.linkedin_button,
        job_id="li:1",
        url="https://jobs.acme.com/1",
        final_url=None,
        result=_link_log.VisitResult.click,
    )

    _link_log.append_visit(path=links_path, visit=visit)
    _link_log.append_visit(path=links_path, visit=visit)
    line: dict[str, pydantic.JsonValue] = json.loads(links_path.read_text(encoding="utf-8").splitlines()[1])
    assert line == {
        "ts": "2026-12-07T08:00:00Z",
        "tool": "company-enrich",
        "kind": "linkedin_button",
        "job_id": "li:1",
        "url": "https://jobs.acme.com/1",
        "final_url": None,
        "result": "click",
        "reason": None,
    }
    assert _link_log.load_visits(path=links_path) == [visit, visit]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_fallback_takes_preselected_linkedin_jobs_still_without_description(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:1"),
        job_factory(job_id="li:2", description=LONG_TEXT, description_source="linkedin_page"),
        job_factory(job_id="li:3"),
        job_factory(job_id="li:4"),
        job_factory(job_id="li:5", external_apply_url="https://jobs.acme.com/5"),
    ]
    visits: list[_link_log.LinkVisit] = [
        _build_view(job_id="li:1", tool="linkedin-enrich"),
        _build_view(job_id="li:2", tool="linkedin-enrich"),
        _build_view(job_id="li:4", tool="linkedin-enrich"),
        _build_view(job_id="li:4", tool="company-enrich"),
        _build_view(job_id="li:5", tool="linkedin-enrich"),
        _build_view(job_id="li:5", tool="company-enrich"),
    ]
    assert _company_enrich.search_fallback_ids(jobs=jobs, visits=visits) == ["li:1", "li:5"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_result_lists_resolved_and_unresolved_jobs_and_the_fallback_count() -> None:
    """Docu"""
    verdicts: dict[str, _company_enrich.PageVerdict] = {
        "li:1": _company_enrich.PageVerdict(description="Data Scientist at Acme", chars_before=30),
        "li:2": _company_enrich.PageVerdict(reason="posting expired"),
    }
    missing: list[_enrich.Failure] = [_enrich.Failure(job_id="li:9", reason="not in raw_jobs.json")]

    result: _enrich.CompanyResult = _company_enrich.build_result(
        verdicts=verdicts,
        missing=missing,
        fallback_count=_company_enrich.FallbackCount(jobs=2, page_views=1),
    )
    assert result == _enrich.CompanyResult(
        resolved=[
            _enrich.ResolvedJob(job_id="li:1", chars_before=30, chars_after=22, is_company_mentioned=False)
        ],
        unresolved=[
            _enrich.Failure(job_id="li:9", reason="not in raw_jobs.json"),
            _enrich.Failure(job_id="li:2", reason="posting expired"),
        ],
        linkedin_fallback_jobs=2,
        linkedin_page_views=1,
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class FormCase(typing.NamedTuple):
    """Docu"""

    text: str
    expected: bool


form_cases: list[FormCase] = [
    FormCase(text=FORM, expected=True),
    FormCase(
        text=(
            "Your tasks\nBuild risk models.\nYour profile\nPhD in physics.\nWhat we offer\nFlexible hours.\n"
            "Upload your CV and continue on our portal.\nResume\nCover letter\nContinue\nCancel\nLogin\n"
            "First name"
        ),
        expected=False,
    ),
    FormCase(text="Data Scientist\nWe build forecasting models with Python.\nApply now", expected=False),
]


@pytest.mark.parametrize("case", form_cases)
def test_application_form_is_recognised_by_its_labels(case: FormCase) -> None:
    """Docu"""
    assert _enrich.is_application_form(text=case.text) == case.expected
