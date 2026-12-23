"""Docu"""

from __future__ import annotations

import argparse
import base64
import datetime
import pathlib
import re
import typing

import google.auth.exceptions
import google.auth.transport
import google.auth.transport.requests
import google.oauth2.credentials
import google_auth_oauthlib.flow
import googleapiclient.discovery
import loguru
import pydantic

from bot.common import _config, _io, _paths, _vocabulary
from bot.model import _job
from bot.sources import _countries

SCOPES: list[str] = ["https://www.googleapis.com/auth/gmail.readonly"]
# An OAuth app in "Testing" revokes the refresh token 7 days after gmail-auth (docs/setup-gmail-api.md).
TOKEN_WARN_AGE: datetime.timedelta = datetime.timedelta(days=6)
JOB_URL: str = "https://www.linkedin.com/jobs/view/{linkedin_id}/"
JOB_LINK: re.Pattern[str] = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:comm/)?jobs/view/(\d+)")
SEPARATOR: re.Pattern[str] = re.compile(r"^[-_=]{5,}$")
WORKPLACE: re.Pattern[str] = re.compile(
    r"\s*\((remote|hybrid|on-site|vor ort|homeoffice)\)\s*$", re.IGNORECASE
)
# Lines of a LinkedIn alert block that are neither title, company nor location.
NOISE: re.Pattern[str] = re.compile(
    r"actively (hiring|recruiting)|easy apply|applicant|connection|\balum(ni)?\b|promoted|fast growing"
    r"|apply with|view job|see all jobs|stellt aktiv|einfach bewerben|bewerber|kontakte|beworben|job ansehen"
    r"|ehemalige kolleg|aktiv auf personalsuche|mit lebenslauf und profil bewerben"
    r"|alle jobs|gesponsert|\d+\s*(day|days|week|weeks|hour|hours|tag|tagen|woche|wochen|stunde|stunden)\b",
    re.IGNORECASE,
)
# A new alert's confirmation starts with "Alex: Ihre Jobbenachrichtigung für X wurde erstellt".
ALERT_NAME: re.Pattern[str] = re.compile(
    r"(?:Ihre Jobbenachrichtigung für|Your job alert for) (.+?)(?: wurde erstellt)?$"
)
# Since 2026-10 the jobs of the owner's other alerts follow, under HTML headings with the truncated name.
OTHER_ALERTS: str = "Neue Jobs aus Ihren anderen Benachrichtigungen"
OTHER_ALERT_HEADING: re.Pattern[str] = re.compile(r"^<strong[^>]*>(.+)</strong>$")
WORKPLACE_TYPES: dict[str, _vocabulary.WorkplaceType] = {
    "homeoffice": _vocabulary.WorkplaceType.remote,
    "hybrid": _vocabulary.WorkplaceType.hybrid,
    "on-site": _vocabulary.WorkplaceType.on_site,
    "remote": _vocabulary.WorkplaceType.remote,
    "vor ort": _vocabulary.WorkplaceType.on_site,
}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailBody(_vocabulary.WireModel):
    """Docu"""

    data: str | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailHeader(_vocabulary.WireModel):
    """Docu"""

    name: str
    value: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailPart(_vocabulary.WireModel):
    """Docu"""

    mime_type: str
    headers: list[GmailHeader] = []
    body: GmailBody = GmailBody()
    parts: list[GmailPart] = []

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_header(self, name: str) -> str | None:
        """Docu"""
        for header in self.headers:
            if header.name.casefold() == name.casefold():
                return header.value
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_text(self) -> str | None:
        """Docu"""
        if self.mime_type == "text/plain" and self.body.data:
            padded: str = self.body.data + "=" * (-len(self.body.data) % 4)
            out: str = base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")
            return out
        for part in self.parts:
            text: str | None = part.search_text()
            if text is not None:
                return text
        return None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailMessage(_vocabulary.WireModel):
    """Docu"""

    id: str
    internal_date: int
    snippet: str | None = None
    payload: GmailPart

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def compute_received_date(self) -> datetime.date:
        """Docu"""
        received: datetime.datetime = datetime.datetime.fromtimestamp(
            self.internal_date / 1000, tz=datetime.UTC
        )
        out: datetime.date = received.astimezone().date()
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailMessageRef(_vocabulary.WireModel):
    """Docu"""

    id: str


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailMessageList(_vocabulary.WireModel):
    """Docu"""

    messages: list[GmailMessageRef] = []
    next_page_token: str | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AlertEntry(_vocabulary.BaseModel):
    """Docu"""

    linkedin_id: str
    title: str
    company: str
    location: str
    workplace_type: _vocabulary.WorkplaceType | None
    alert_name: str | None
    country: _vocabulary.CountryCode | None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AlertsResult(_vocabulary.BaseModel):
    """Docu"""

    count: int
    emails: int
    path: pathlib.Path


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class TokenResult(_vocabulary.BaseModel):
    """Docu"""

    token: pathlib.Path


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailCheckResult(_vocabulary.BaseModel):
    """Docu"""

    status: _vocabulary.GmailTokenStatus
    detail: str

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def compute_exit_code(self) -> int:
        """Docu"""
        match self.status:
            case _vocabulary.GmailTokenStatus.ok | _vocabulary.GmailTokenStatus.expires_soon:
                return 0
            case _vocabulary.GmailTokenStatus.needs_owner:
                return 2
            case _ as unreachable:  # pragma: no cover
                typing.assert_never(unreachable)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailLoginError(RuntimeError):
    """Docu"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AlertParser(_vocabulary.BaseModel):
    """Docu"""

    text: str
    default_country: _vocabulary.CountryCode

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def parse(self) -> list[AlertEntry]:
        """Docu"""
        out: list[AlertEntry] = []
        block: list[str] = []
        alert_name: str | None = self._search_alert_name()
        # LinkedIn leaves the own country out of the location ("Berlin"); other alerts' country is unknown.
        fallback_country: _vocabulary.CountryCode | None = self.default_country
        for raw_line in self.text.splitlines():
            line: str = raw_line.strip()
            heading: re.Match[str] | None = OTHER_ALERT_HEADING.match(line)
            if line == OTHER_ALERTS or heading is not None:
                alert_name = heading.group(1) if heading is not None else None
                fallback_country = None
                block = []
                continue

            link: re.Match[str] | None = JOB_LINK.search(line)
            if link is None:
                if SEPARATOR.match(line):
                    block = []
                elif line and not NOISE.search(line):
                    block.append(line)
                continue

            entry: AlertEntry | None = self._build_entry(
                linkedin_id=link.group(1),
                block=block,
                alert_name=alert_name,
                fallback_country=fallback_country,
            )
            block = []
            if entry is not None:
                out.append(entry)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _search_alert_name(self) -> str | None:
        """Docu"""
        for raw_line in self.text.splitlines():
            alert_name: re.Match[str] | None = ALERT_NAME.search(raw_line.strip())
            if alert_name is not None:
                return alert_name.group(1)
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _build_entry(
        *,
        linkedin_id: str,
        block: list[str],
        alert_name: str | None,
        fallback_country: _vocabulary.CountryCode | None,
    ) -> AlertEntry | None:
        """Docu"""
        # The block ends with title, company, location; the lines before belong to the email header.
        title: str
        company: str
        location: str
        if len(block) >= 2 and " · " in block[-1]:
            company_location: list[str] = block[-1].split(" · ", 1)
            title = block[-2]
            company = company_location[0]
            location = company_location[1]
        elif len(block) >= 3:
            title = block[-3]
            company = block[-2]
            location = block[-1]
        else:
            loguru.logger.warning(f"alert block without title/company/location: {linkedin_id=} {block=}")
            return None

        workplace: re.Match[str] | None = WORKPLACE.search(location) or WORKPLACE.search(title)
        workplace_type: _vocabulary.WorkplaceType | None = None
        if workplace is not None:
            workplace_type = WORKPLACE_TYPES[workplace.group(1).casefold()]
        clean_location: str = WORKPLACE.sub("", location).strip()
        location_country: _vocabulary.CountryCode | None = _countries.search_country(text=clean_location)
        alert_country: _vocabulary.CountryCode | None = _countries.search_country(text=alert_name or "")
        country: _vocabulary.CountryCode | None = location_country or alert_country or fallback_country

        out: AlertEntry = AlertEntry(
            linkedin_id=linkedin_id,
            title=WORKPLACE.sub("", title),
            company=company.strip(),
            location=clean_location,
            workplace_type=workplace_type,
            alert_name=alert_name,
            country=country,
        )
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_job(*, entry: AlertEntry, received: datetime.date, scraped_at: datetime.datetime) -> _job.Job:
    """Docu"""
    out: _job.Job = _job.Job(
        job_id=f"li:{entry.linkedin_id}",
        source=_vocabulary.JobSource.linkedin,
        url=pydantic.HttpUrl(JOB_URL.format(linkedin_id=entry.linkedin_id)),
        title=entry.title,
        company=entry.company,
        location=entry.location,
        country=entry.country,
        workplace_type=entry.workplace_type,
        posted_at=received,
        scraped_at=scraped_at,
        alert_name=entry.alert_name,
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def configure_credentials(
    *, settings: _config.GmailSettings, request: google.auth.transport.Request
) -> google.oauth2.credentials.Credentials:
    """Docu"""
    if not settings.token.exists():
        raise GmailLoginError(f"Gmail token missing, run `uv run gmail-auth` first: {settings.token=}")

    out: google.oauth2.credentials.Credentials = (
        google.oauth2.credentials.Credentials.from_authorized_user_file(str(settings.token), SCOPES)
    )
    if out.expired and out.refresh_token:
        # The refreshed access token is not written back: the token file's mtime stays the time of the
        # last gmail-auth, which gmail-check reads (TOKEN_WARN_AGE).
        try:
            out.refresh(request)
        except google.auth.exceptions.RefreshError as exc:
            raise GmailLoginError(f"Gmail login expired or revoked, run `uv run gmail-auth`: {exc}") from exc
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def check_token(
    *, settings: _config.GmailSettings, request: google.auth.transport.Request, now: datetime.datetime
) -> GmailCheckResult:
    """Docu"""
    try:
        configure_credentials(settings=settings, request=request)
    except GmailLoginError as exc:
        return GmailCheckResult(status=_vocabulary.GmailTokenStatus.needs_owner, detail=str(exc))

    written: datetime.datetime = datetime.datetime.fromtimestamp(
        settings.token.stat().st_mtime, tz=datetime.UTC
    )
    token_age: datetime.timedelta = now - written
    loguru.logger.info(f"{written=} {token_age=}")
    if token_age >= TOKEN_WARN_AGE:
        out: GmailCheckResult = GmailCheckResult(
            status=_vocabulary.GmailTokenStatus.expires_soon,
            detail=(
                f"Gmail login expires within a day (gmail-auth {token_age.days} days ago),"
                " run `uv run gmail-auth`"
            ),
        )
    else:
        out = GmailCheckResult(
            status=_vocabulary.GmailTokenStatus.ok,
            detail=f"Gmail login ok (gmail-auth {token_age.days} days ago)",
        )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_messages(*, service: googleapiclient.discovery.Resource, query: str) -> list[GmailMessage]:
    """Docu"""
    message_ids: list[str] = []
    page_token: str | None = None
    while True:
        message_list: GmailMessageList = GmailMessageList.model_validate(
            service.users().messages().list(userId="me", q=query, pageToken=page_token).execute()
        )
        message_ids.extend(message_ref.id for message_ref in message_list.messages)
        page_token = message_list.next_page_token
        if page_token is None:
            break

    out: list[GmailMessage] = []
    for message_id in message_ids:
        raw_message: pydantic.JsonValue = (
            service.users().messages().get(userId="me", id=message_id, format="full").execute()
        )
        out.append(GmailMessage.model_validate(raw_message))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_jobs(
    *, messages: list[GmailMessage], default_country: _vocabulary.CountryCode, scraped_at: datetime.datetime
) -> list[_job.Job]:
    """Docu"""
    out: list[_job.Job] = []
    seen_ids: set[str] = set()
    for message in messages:
        text: str | None = message.payload.search_text()
        if text is None:
            loguru.logger.warning(f"alert email without text part: {message.id=}")
            continue
        entries: list[AlertEntry] = AlertParser(text=text, default_country=default_country).parse()
        loguru.logger.info(f"{message.id=} {len(entries)=}")
        for entry in entries:
            if entry.linkedin_id in seen_ids:
                continue
            seen_ids.add(entry.linkedin_id)
            job: _job.Job = build_job(
                entry=entry, received=message.compute_received_date(), scraped_at=scraped_at
            )
            out.append(job)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="Collect LinkedIn alert-email postings.")
    parser.add_argument("--days", type=int, default=1)
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    search_config: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())

    credentials: google.oauth2.credentials.Credentials = configure_credentials(
        settings=settings.gmail, request=google.auth.transport.requests.Request()
    )
    service: googleapiclient.discovery.Resource = googleapiclient.discovery.build(
        "gmail", "v1", credentials=credentials, cache_discovery=False
    )
    scraped_at: datetime.datetime = datetime.datetime.now().astimezone()
    window_end: datetime.datetime = datetime.datetime.combine(args.date, scraped_at.timetz())
    lookback_hours: int = search_config.linkedin_alerts.compute_lookback_hours(days=args.days)
    window_start: datetime.datetime = window_end - datetime.timedelta(hours=lookback_hours)
    query: str = f"from:{search_config.linkedin_alerts.sender} after:{int(window_start.timestamp())}"
    loguru.logger.info(f"{query=}")
    # ____________________________________________________________________________________________________

    messages: list[GmailMessage] = search_messages(service=service, query=query)
    jobs: list[_job.Job] = build_jobs(
        messages=messages, default_country=search_config.region.default_country, scraped_at=scraped_at
    )
    _job.save_jobs(path=paths.alert_jobs(), jobs=jobs)
    result: AlertsResult = AlertsResult(count=len(jobs), emails=len(messages), path=paths.alert_jobs())
    _io.emit(model=result)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def auth_main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(description="One-time Gmail OAuth login (read-only).")
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    if not settings.gmail.client_secret.exists():
        raise RuntimeError(
            f"OAuth client file missing, see docs/setup-gmail-api.md: {settings.gmail.client_secret=}"
        )

    flow: google_auth_oauthlib.flow.InstalledAppFlow = (
        google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
            str(settings.gmail.client_secret), SCOPES
        )
    )
    credentials: google.oauth2.credentials.Credentials = flow.run_local_server(port=0)
    _io.write_text_atomic(path=settings.gmail.token, text=credentials.to_json())
    _io.emit(model=TokenResult(token=settings.gmail.token))


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def check_main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Check the Gmail login: exit 2 if the owner must run gmail-auth."
    )
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())

    result: GmailCheckResult = check_token(
        settings=settings.gmail, request=google.auth.transport.requests.Request(), now=_io.compute_now()
    )
    _io.emit(model=result)
    raise SystemExit(result.compute_exit_code())
