"""Docu"""

import datetime
import pathlib
import typing

import pytest

from bot.browser import _chrome, _linkedin_enrich, _linkedin_session
from bot.common import _config
from bot.model import _job, _ranking

TODAY: datetime.date = datetime.date(2026, 12, 7)
BODY: str = (
    "We build forecasting models for energy grids with Python and PyTorch.\n"
    "You own models from the first notebook to production monitoring."
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ListedAtCase(typing.NamedTuple):
    """Docu"""

    text: str
    expected: datetime.date | None


listed_at_cases: list[ListedAtCase] = [
    ListedAtCase(text="Berlin · 2 days ago · 87 applicants", expected=datetime.date(2026, 12, 5)),
    ListedAtCase(text="Reposted 1 week ago · Over 100 applicants", expected=datetime.date(2026, 11, 30)),
    ListedAtCase(text="München · vor 3 Tagen erneut gepostet", expected=datetime.date(2026, 12, 4)),
    ListedAtCase(text="Hamburg · vor einer Woche", expected=datetime.date(2026, 11, 30)),
    ListedAtCase(text="Remote · an hour ago", expected=datetime.date(2026, 12, 7)),
    ListedAtCase(text="Posted just now", expected=datetime.date(2026, 12, 7)),
    ListedAtCase(text="Stockholm · 1 month ago", expected=datetime.date(2026, 11, 7)),
    ListedAtCase(text="Berlin, Germany · Hybrid", expected=None),
]


@pytest.mark.parametrize("case", listed_at_cases)
def test_listed_at_from_relative_posting_text(case: ListedAtCase) -> None:
    """Docu"""
    assert _linkedin_enrich.compute_listed_at(text=case.text, today=TODAY) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ClosedCase(typing.NamedTuple):
    """Docu"""

    text: str
    expected: bool


closed_cases: list[ClosedCase] = [
    ClosedCase(text="Data Scientist\nNo longer accepting applications\nAbout the job", expected=True),
    ClosedCase(text="Data Scientist\nBewerbungen werden nicht mehr angenommen", expected=True),
    ClosedCase(text="Data Scientist\nEasy Apply\nAbout the job", expected=False),
]


@pytest.mark.parametrize("case", closed_cases)
def test_closed_posting_is_detected_in_english_and_german(case: ClosedCase) -> None:
    """Docu"""
    assert _linkedin_enrich.is_closed_text(text=case.text) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class BlockedCase(typing.NamedTuple):
    """Docu"""

    url: str
    title: str
    status: int | None
    expected: bool


blocked_cases: list[BlockedCase] = [
    BlockedCase(
        url="https://www.linkedin.com/checkpoint/challenge/AgF", title="LinkedIn", status=200, expected=True
    ),
    BlockedCase(
        url="https://www.linkedin.com/jobs/view/1/", title="Security Verification", status=200, expected=True
    ),
    BlockedCase(url="https://www.linkedin.com/jobs/view/1/", title="LinkedIn", status=999, expected=True),
    BlockedCase(url="https://www.linkedin.com/authwall?trk=x", title="LinkedIn", status=200, expected=True),
    BlockedCase(
        url="https://www.linkedin.com/jobs/view/1/", title="Data Scientist | Acme", status=200, expected=False
    ),
]


@pytest.mark.parametrize("case", blocked_cases)
def test_checkpoint_captcha_and_rate_limit_count_as_blocked(case: BlockedCase) -> None:
    """Docu"""
    assert _linkedin_enrich.is_blocked(url=case.url, title=case.title, status=case.status) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RedirectCase(typing.NamedTuple):
    """Docu"""

    url: str
    expected: str


redirect_cases: list[RedirectCase] = [
    RedirectCase(
        url=(
            "https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fjobs.acme.com%2Fapply"
            "%3Fid%3D7%26utm_source%3Dlinkedin&urlhash=x"
        ),
        expected="https://jobs.acme.com/apply?id=7",
    ),
    RedirectCase(
        url="https://acme.wd3.myworkdayjobs.com/en-US/careers/job/Berlin/Data-Scientist_R123?source=LinkedIn",
        expected="https://acme.wd3.myworkdayjobs.com/en-US/careers/job/Berlin/Data-Scientist_R123?source=LinkedIn",
    ),
    RedirectCase(
        url=(
            "https://join.schott.com/job/Mainz-X/1436569833/?feedId=448933&utm_source=Veritone&etd=ABC%3d"
            "&piq_uuid=f7e4&clickuid=612&vendor=pandologic&lang=de"
        ),
        expected="https://join.schott.com/job/Mainz-X/1436569833/?lang=de",
    ),
    RedirectCase(
        url=(
            "https://www.linkedin.com/safety/go/?url=https%3A%2F%2Fjob%2Edeloitte%2Ecom%2Fjob-x_48456"
            "%3Futm_source%3Dlinkedin&urlhash=EMxy&isSdui=true"
        ),
        expected="https://job.deloitte.com/job-x_48456",
    ),
]


@pytest.mark.parametrize("case", redirect_cases)
def test_employer_link_is_unwrapped_and_loses_tracking(case: RedirectCase) -> None:
    """Docu"""
    assert _linkedin_enrich.unwrap_redirect(url=case.url) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class WindowCase(typing.NamedTuple):
    """Docu"""

    urls: list[str]
    expected: bool


window_cases: list[WindowCase] = [
    WindowCase(urls=["https://www.linkedin.com/feed/", "chrome://newtab/"], expected=True),
    WindowCase(urls=["https://www.linkedin.com/feed/", "https://mail.google.com/"], expected=False),
    WindowCase(urls=["chrome://new-tab-page/", "about:blank"], expected=False),
    WindowCase(urls=["https://www.linkedin.com.evil.example/"], expected=False),
]


@pytest.mark.parametrize("case", window_cases)
def test_window_is_reused_only_when_all_real_tabs_are_linkedin(case: WindowCase) -> None:
    """Docu"""
    assert _chrome.is_linkedin_window(urls=case.urls) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StartCommandCase(typing.NamedTuple):
    """Docu"""

    exe: str
    expected_launcher: list[str]


start_command_cases: list[StartCommandCase] = [
    StartCommandCase(
        exe="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        expected_launcher=["open", "-g", "-j", "-n", "-a", "/Applications/Google Chrome.app", "--args"],
    ),
    StartCommandCase(exe="/usr/bin/google-chrome", expected_launcher=["/usr/bin/google-chrome"]),
]


@pytest.mark.parametrize("case", start_command_cases)
def test_bot_chrome_starts_without_becoming_the_active_app(case: StartCommandCase) -> None:
    """Docu"""
    settings: _config.ChromeSettings = _config.ChromeSettings(
        exe=pathlib.Path(case.exe),
        profile_dir=pathlib.Path("/bot/profile"),
        port=9333,
        login_timeout_s=300,
        page_timeout_s=30,
    )

    command: list[str] = _chrome.build_start_command(
        settings=settings, start_url="https://www.linkedin.com/feed/"
    )
    assert command == [
        *case.expected_launcher,
        "--remote-debugging-port=9333",
        "--remote-debugging-address=127.0.0.1",
        "--user-data-dir=/bot/profile",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "https://www.linkedin.com/feed/",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_check_mode_takes_ranked_linkedin_jobs_not_opened_yet(
    job_factory: typing.Callable[..., _job.Job],
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:1", listed_at="2026-12-01"),
        job_factory(job_id="li:2"),
        job_factory(job_id="ba:3", source="arbeitsagentur"),
        job_factory(job_id="li:4"),
    ]
    ranking: _ranking.Ranking = _ranking.Ranking(
        date=TODAY,
        selected=[
            ranked_job_factory(job_id="li:1", rank=1),
            ranked_job_factory(job_id="li:2", rank=2),
            ranked_job_factory(job_id="ba:3", rank=3),
        ],
        reserve=[],
        excluded=[],
        warnings=[],
    )

    assert _linkedin_enrich.search_unchecked_ids(ranking=ranking, jobs=jobs) == ["li:2"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class TopCardCase(typing.NamedTuple):
    """Docu"""

    main_text: str
    expected_listed_at: datetime.date | None
    expected_is_closed: bool


top_card_cases: list[TopCardCase] = [
    TopCardCase(
        main_text=(
            "Data Scientist\nBerlin · Reposted 4 weeks ago\nNo longer accepting applications\nAbout the job\n"
            "…\nSimilar jobs\nML Engineer · 1 day ago"
        ),
        expected_listed_at=datetime.date(2026, 11, 9),
        expected_is_closed=True,
    ),
    TopCardCase(
        main_text="Data Scientist\nBerlin\nInfo zur Stelle\nNimmt keine Bewerbungen mehr an · vor 1 Tag",
        expected_listed_at=None,
        expected_is_closed=False,
    ),
]


@pytest.mark.parametrize("case", top_card_cases)
def test_status_and_listed_at_come_only_from_the_top_card(case: TopCardCase) -> None:
    """Docu"""
    top_card: str = _linkedin_enrich.extract_top_card(main_text=case.main_text)
    assert _linkedin_enrich.compute_listed_at(text=top_card, today=TODAY) == case.expected_listed_at
    assert _linkedin_enrich.is_closed_text(text=top_card) == case.expected_is_closed


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DescriptionCase(typing.NamedTuple):
    """Docu"""

    main_text: str
    expected: str | None


description_cases: list[DescriptionCase] = [
    DescriptionCase(
        main_text=(
            f"Data Scientist\nAcme · Berlin · 2 days ago\nAbout the job\n{BODY}\n… show less\n"
            "About the company\nAcme is an energy company."
        ),
        expected=f"{BODY}\n…",
    ),
    DescriptionCase(main_text=f"Data Scientist\nAcme · Berlin\nAbout the job\n{BODY}", expected=BODY),
    DescriptionCase(main_text=f"Data Scientist\nAcme · Berlin\nInfo zur Stelle\n{BODY}", expected=BODY),
    DescriptionCase(
        main_text=f"Data Scientist\nAcme · Berlin\nDetails zum Jobangebot\n{BODY}", expected=BODY
    ),
    # Pages of 2026-12-18: 15/15 descriptions ran into the LinkedIn page footer.
    DescriptionCase(
        main_text=f"Data Scientist\nAcme · Berlin\nAbout the job\n{BODY}\n\nLooking for talent?\nPost a job",
        expected=BODY,
    ),
    DescriptionCase(main_text="Data Scientist\nAcme · Berlin\nEasy Apply\nSave", expected=None),
    DescriptionCase(main_text="About the job\nApply now.\nShow less", expected=None),
]


@pytest.mark.parametrize("case", description_cases)
def test_description_is_the_text_after_the_about_heading(case: DescriptionCase) -> None:
    """Docu"""
    assert _linkedin_enrich.extract_description(main_text=case.main_text) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AboutCase(typing.NamedTuple):
    """Docu"""

    text: str
    expected: str


about_cases: list[AboutCase] = [
    AboutCase(text="Details zum Jobangebot\n\nWe build models.\n… mehr", expected="We build models."),
    AboutCase(text="About the job\nWe build models. … see more\n", expected="We build models."),
    AboutCase(text="We build more models.", expected="We build more models."),
]


@pytest.mark.parametrize("case", about_cases)
def test_about_text_loses_heading_and_expand_label(case: AboutCase) -> None:
    """Docu"""
    assert _linkedin_enrich.clean_about_text(text=case.text) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_rerun_skips_jobs_that_already_have_a_description(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(
            job_id="li:1", description="We build forecasting models.", description_source="linkedin_page"
        ),
        job_factory(job_id="li:2"),
    ]

    pending_ids: list[str] = _linkedin_enrich.search_pending_ids(job_ids=["li:1", "li:2", "li:9"], jobs=jobs)
    assert pending_ids == ["li:2", "li:9"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class HandoverCase(typing.NamedTuple):
    """Docu"""

    url: str
    expected: bool


handover_cases: list[HandoverCase] = [
    HandoverCase(url="https://www.linkedin.com/checkpoint/challenge/AgF?x=1", expected=True),
    HandoverCase(url="https://www.linkedin.com/login?session_redirect=x", expected=True),
    HandoverCase(url="https://www.linkedin.com/feed/", expected=False),
    HandoverCase(url="https://www.linkedin.com/jobs/view/1/", expected=False),
]


@pytest.mark.parametrize("case", handover_cases)
def test_login_keeps_an_open_login_or_checkpoint_page(case: HandoverCase) -> None:
    """Docu"""
    assert _linkedin_session.is_handover_page(url=case.url) == case.expected
