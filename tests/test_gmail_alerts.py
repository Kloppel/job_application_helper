"""Docu"""

import base64
import datetime
import json
import os
import pathlib
import typing

import google.auth.exceptions
import google.auth.transport
import google.oauth2.credentials
import pydantic
import pytest

from bot.common import _config, _vocabulary
from bot.model import _job
from bot.sources import _gmail_alerts

SCRAPED_AT: datetime.datetime = datetime.datetime(2026, 12, 7, 8, 0, tzinfo=datetime.UTC)
FIXTURES: pathlib.Path = pathlib.Path(__file__).parent / "fixtures"
ENTRY_LIST: pydantic.TypeAdapter[list[_gmail_alerts.AlertEntry]] = pydantic.TypeAdapter(
    list[_gmail_alerts.AlertEntry]
)
# Synthetic English variant, modelled on the German layout (no real English alert available yet).
SYNTHETIC_EN: str = """Your job alert for data scientist in Sweden
New jobs match your preferences.

Data Scientist (Hybrid)
Example AB
Stockholm, Stockholm County, Sweden (Hybrid)

3 connections
View job: https://www.linkedin.com/comm/jobs/view/1111111111/?trackingId=x&otpToken=secret

---------------------------------------------------------

ML Engineer
Other AB
Gothenburg, Sweden

Actively recruiting
View job: https://www.linkedin.com/comm/jobs/view/2222222222/?otpToken=secret

---------------------------------------------------------
See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search-results/
"""
# Synthetic German-UI alert for a country (no real one received yet).
SYNTHETIC_DE_COUNTRY: str = """Ihre Jobbenachrichtigung für ("data scientist" OR physicist) in Schweden
Neue Jobs entsprechen Ihren Einstellungen.

ML Engineer
Other AB
Göteborg

Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4444444444/?otpToken=secret

---------------------------------------------------------
"""
CONFIRMATION: str = """\
Alex: Ihre Jobbenachrichtigung für ("data Scientist" OR physicist) in Belgien wurde erstellt
Ihre Jobbenachrichtigung wurde erstellt: ("data Scientist" OR physicist) in Belgien.
Wir benachrichtigen Sie bei neuen Jobangeboten, die zu Ihren Suchkriterien passen.

Data Scientist - McKinsey Transformation
McKinsey & Company
Brüssel, Region Brüssel, Belgien

Dieses Unternehmen ist aktiv auf Personalsuche.
Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4468238899/?trackingId=x

---------------------------------------------------------

Data Scientist - GenAI
Artefact
Region Brüssel, Belgien
Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4371482652/?trackingId=y
"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class FileCase(typing.NamedTuple):
    """Docu"""

    input_file: str
    expected_file: str


file_cases: list[FileCase] = [
    FileCase(input_file="linkedin_alert_de.txt", expected_file="linkedin_alert_de_entries.json"),
    # Real alert email of 2026-10-14: jobs of other alerts (Ireland, Netherlands) below HTML headings,
    # each gets its heading as alert name and no fallback country.
    FileCase(
        input_file="linkedin_alert_other_alerts_de.txt",
        expected_file="linkedin_alert_other_alerts_de_entries.json",
    ),
]


@pytest.mark.parametrize("case", file_cases)
def test_real_alert_emails_keep_noise_lines_out_of_the_fields(case: FileCase) -> None:
    """Docu"""
    text: str = (FIXTURES / case.input_file).read_text(encoding="utf-8")
    expected: list[_gmail_alerts.AlertEntry] = ENTRY_LIST.validate_json(
        (FIXTURES / case.expected_file).read_bytes()
    )

    entries: list[_gmail_alerts.AlertEntry] = _gmail_alerts.AlertParser(
        text=text, default_country="DE"
    ).parse()
    assert entries == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ParseCase(typing.NamedTuple):
    """Docu"""

    text: str
    default_country: str
    expected: list[_gmail_alerts.AlertEntry]


parse_cases: list[ParseCase] = [
    # The header of an alert confirmation email is not a job.
    ParseCase(
        text=CONFIRMATION,
        default_country="DE",
        expected=[
            _gmail_alerts.AlertEntry(
                linkedin_id="4468238899",
                title="Data Scientist - McKinsey Transformation",
                company="McKinsey & Company",
                location="Brüssel, Region Brüssel, Belgien",
                workplace_type=None,
                alert_name='("data Scientist" OR physicist) in Belgien',
                country="BE",
            ),
            _gmail_alerts.AlertEntry(
                linkedin_id="4371482652",
                title="Data Scientist - GenAI",
                company="Artefact",
                location="Region Brüssel, Belgien",
                workplace_type=None,
                alert_name='("data Scientist" OR physicist) in Belgien',
                country="BE",
            ),
        ],
    ),
    # The English variant drops the workplace tag from title and location.
    ParseCase(
        text=SYNTHETIC_EN,
        default_country="DE",
        expected=[
            _gmail_alerts.AlertEntry(
                linkedin_id="1111111111",
                title="Data Scientist",
                company="Example AB",
                location="Stockholm, Stockholm County, Sweden",
                workplace_type=_vocabulary.WorkplaceType.hybrid,
                alert_name="data scientist in Sweden",
                country="SE",
            ),
            _gmail_alerts.AlertEntry(
                linkedin_id="2222222222",
                title="ML Engineer",
                company="Other AB",
                location="Gothenburg, Sweden",
                workplace_type=None,
                alert_name="data scientist in Sweden",
                country="SE",
            ),
        ],
    ),
    # The alert country beats the default country.
    ParseCase(
        text=SYNTHETIC_DE_COUNTRY,
        default_country="DE",
        expected=[
            _gmail_alerts.AlertEntry(
                linkedin_id="4444444444",
                title="ML Engineer",
                company="Other AB",
                location="Göteborg",
                workplace_type=None,
                alert_name='("data scientist" OR physicist) in Schweden',
                country="SE",
            )
        ],
    ),
    # Company and location on one line are split.
    ParseCase(
        text="AI Engineer\nBeta GmbH · München, Bayern, Deutschland\nhttps://de.linkedin.com/comm/jobs/view/111/?x=1",
        default_country="AT",
        expected=[
            _gmail_alerts.AlertEntry(
                linkedin_id="111",
                title="AI Engineer",
                company="Beta GmbH",
                location="München, Bayern, Deutschland",
                workplace_type=None,
                alert_name=None,
                country="DE",
            )
        ],
    ),
    # Real Hays alert of 2026-12-12: the salary is part of the title line; an unknown alert gets the
    # default country.
    ParseCase(
        text=(
            "Data Scientist - Statistics & AI - Hybrid - Frankfurt - €75,000-90,000\n"
            "Findr\nFrankfurt am Main\nView job: https://www.linkedin.com/comm/jobs/view/4500866853/?trackingId=x\n"
        ),
        default_country="DE",
        expected=[
            _gmail_alerts.AlertEntry(
                linkedin_id="4500866853",
                title="Data Scientist - Statistics & AI - Hybrid - Frankfurt - €75,000-90,000",
                company="Findr",
                location="Frankfurt am Main",
                workplace_type=None,
                alert_name=None,
                country="DE",
            )
        ],
    ),
    # Alerts of 2026-12-18: a "1 school alum" line shifted title, company and location in 5/47 entries.
    ParseCase(
        text=(
            "Revenue Analyst\ntristar Hotels\nBerlin\n1 school alum\n"
            "Jobangebot ansehen: https://www.linkedin.com/comm/jobs/view/4501692258/?trackingId=x\n"
        ),
        default_country="DE",
        expected=[
            _gmail_alerts.AlertEntry(
                linkedin_id="4501692258",
                title="Revenue Analyst",
                company="tristar Hotels",
                location="Berlin",
                workplace_type=None,
                alert_name=None,
                country="DE",
            )
        ],
    ),
]


@pytest.mark.parametrize("case", parse_cases)
def test_alert_text_is_parsed_into_entries(case: ParseCase) -> None:
    """Docu"""
    entries: list[_gmail_alerts.AlertEntry] = _gmail_alerts.AlertParser(
        text=case.text, default_country=case.default_country
    ).parse()
    assert entries == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_same_job_linked_twice_is_one_job() -> None:
    """Docu"""
    text: str = "Data Scientist\nAcme GmbH\nBerlin\nhttps://www.linkedin.com/comm/jobs/view/222/\n"
    encoded: str = base64.urlsafe_b64encode(text.encode()).decode()
    payload: dict[str, pydantic.JsonValue] = {"mimeType": "text/plain", "body": {"data": encoded}}
    messages: list[_gmail_alerts.GmailMessage] = [
        _gmail_alerts.GmailMessage.model_validate(
            {"id": "m1", "internalDate": "1796630400000", "payload": payload}
        ),
        _gmail_alerts.GmailMessage.model_validate(
            {"id": "m2", "internalDate": "1796630400000", "payload": payload}
        ),
    ]
    jobs: list[_job.Job] = _gmail_alerts.build_jobs(
        messages=messages, default_country="DE", scraped_at=SCRAPED_AT
    )
    assert [job.job_id for job in jobs] == ["li:222"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_has_clean_url_and_the_alert_fields() -> None:
    """Docu"""
    entry: _gmail_alerts.AlertEntry = _gmail_alerts.AlertEntry(
        linkedin_id="4012345678",
        title="Data Scientist",
        company="Acme Analytics GmbH",
        location="Berlin, Berlin",
        workplace_type=_vocabulary.WorkplaceType.hybrid,
        alert_name="Data Scientist in Germany",
        country="DE",
    )
    job: _job.Job = _gmail_alerts.build_job(
        entry=entry, received=datetime.date(2026, 12, 7), scraped_at=SCRAPED_AT
    )

    expected: _job.Job = _job.Job(
        job_id="li:4012345678",
        source=_vocabulary.JobSource.linkedin,
        url=pydantic.HttpUrl("https://www.linkedin.com/jobs/view/4012345678/"),
        title="Data Scientist",
        company="Acme Analytics GmbH",
        location="Berlin, Berlin",
        country="DE",
        workplace_type=_vocabulary.WorkplaceType.hybrid,
        posted_at=datetime.date(2026, 12, 7),
        scraped_at=SCRAPED_AT,
        alert_name="Data Scientist in Germany",
    )
    assert job == expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_text_part_is_found_in_a_multipart_message() -> None:
    """Docu"""
    encoded: str = base64.urlsafe_b64encode(b"Hallo Welt").decode().rstrip("=")
    message: _gmail_alerts.GmailMessage = _gmail_alerts.GmailMessage.model_validate(
        {
            "id": "m1",
            "internalDate": "1796630400000",
            "payload": {
                "mimeType": "multipart/alternative",
                "parts": [
                    {"mimeType": "text/html", "body": {"data": "PGI-PC9iPg"}},
                    {"mimeType": "text/plain", "body": {"data": encoded}},
                ],
            },
        }
    )
    assert message.payload.search_text() == "Hallo Welt"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LookbackCase(typing.NamedTuple):
    """Docu"""

    lookback_hours: int
    days: int
    expected: int


lookback_cases: list[LookbackCase] = [
    LookbackCase(lookback_hours=26, days=1, expected=26),
    LookbackCase(lookback_hours=26, days=7, expected=24 * 6 + 26),
]


@pytest.mark.parametrize("case", lookback_cases)
def test_lookback_is_n_days_plus_the_overlap(case: LookbackCase) -> None:
    """Docu"""
    config: _config.LinkedinAlertsConfig = _config.LinkedinAlertsConfig(
        sender="jobalerts-noreply@linkedin.com", lookback_hours=case.lookback_hours
    )
    assert config.compute_lookback_hours(days=case.days) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RevokedTokenRequest(google.auth.transport.Request):
    """Docu"""

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def __call__(
        self, *, url: str, method: str, body: bytes, headers: dict[str, str]
    ) -> google.auth.transport.Response:
        """Docu"""
        raise google.auth.exceptions.RefreshError(
            "invalid_grant: Token has been expired or revoked.", {"error": "invalid_grant"}
        )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class UnsentRequest(google.auth.transport.Request):
    """Docu"""

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def __call__(
        self, *, url: str, method: str, body: bytes, headers: dict[str, str]
    ) -> google.auth.transport.Response:
        """Docu"""
        # A token that has not expired needs no refresh, so no request may go out.
        raise AssertionError(f"unexpected token refresh: {method} {url}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_token(*, tmp_path: pathlib.Path, expiry: datetime.datetime) -> _config.GmailSettings:
    """Docu"""
    token: pathlib.Path = tmp_path / "gmail_token.json"
    token_json: dict[str, pydantic.JsonValue] = {
        "token": "access",
        "refresh_token": "refresh",
        "client_id": "client",
        "client_secret": "secret",
        "token_uri": "https://oauth2.googleapis.com/token",
        "scopes": _gmail_alerts.SCOPES,
        "expiry": expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    token.write_text(json.dumps(token_json), encoding="utf-8")
    out: _config.GmailSettings = _config.GmailSettings(client_secret=tmp_path / "client.json", token=token)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_revoked_token_raises_with_the_gmail_auth_fix(tmp_path: pathlib.Path) -> None:
    """Docu"""
    an_hour_ago: datetime.datetime = datetime.datetime.now(tz=datetime.UTC) - datetime.timedelta(hours=1)
    settings: _config.GmailSettings = _write_token(tmp_path=tmp_path, expiry=an_hour_ago)

    with pytest.raises(_gmail_alerts.GmailLoginError) as exc_info:
        _gmail_alerts.configure_credentials(settings=settings, request=RevokedTokenRequest())
    assert "Gmail login expired or revoked, run `uv run gmail-auth`" in str(exc_info.value)
    assert "invalid_grant" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_gmail_check_needs_the_owner_when_the_token_is_revoked(tmp_path: pathlib.Path) -> None:
    """Docu"""
    now: datetime.datetime = datetime.datetime.now(tz=datetime.UTC)
    settings: _config.GmailSettings = _write_token(
        tmp_path=tmp_path, expiry=now - datetime.timedelta(hours=1)
    )

    result: _gmail_alerts.GmailCheckResult = _gmail_alerts.check_token(
        settings=settings, request=RevokedTokenRequest(), now=now
    )
    assert result.status == _vocabulary.GmailTokenStatus.needs_owner
    assert "run `uv run gmail-auth`" in result.detail
    assert result.compute_exit_code() == 2


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class TokenAgeCase(typing.NamedTuple):
    """Docu"""

    token_age: datetime.timedelta
    expected: _vocabulary.GmailTokenStatus


token_age_cases: list[TokenAgeCase] = [
    TokenAgeCase(token_age=datetime.timedelta(days=5, hours=23), expected=_vocabulary.GmailTokenStatus.ok),
    TokenAgeCase(token_age=datetime.timedelta(days=6), expected=_vocabulary.GmailTokenStatus.expires_soon),
]


@pytest.mark.parametrize("case", token_age_cases)
def test_gmail_check_warns_from_day_6_after_gmail_auth(tmp_path: pathlib.Path, case: TokenAgeCase) -> None:
    """Docu"""
    now: datetime.datetime = datetime.datetime.now(tz=datetime.UTC)
    settings: _config.GmailSettings = _write_token(
        tmp_path=tmp_path, expiry=now + datetime.timedelta(hours=1)
    )
    written: float = (now - case.token_age).timestamp()
    os.utime(settings.token, (written, written))
    credentials: google.oauth2.credentials.Credentials = (
        google.oauth2.credentials.Credentials.from_authorized_user_file(str(settings.token))
    )
    assert not credentials.expired

    result: _gmail_alerts.GmailCheckResult = _gmail_alerts.check_token(
        settings=settings, request=UnsentRequest(), now=now
    )
    assert result.status == case.expected
    assert result.compute_exit_code() == 0
