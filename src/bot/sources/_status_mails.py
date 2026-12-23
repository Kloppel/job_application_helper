"""Docu"""

from __future__ import annotations

import argparse
import datetime
import pathlib
import re

import google.auth.transport.requests
import google.oauth2.credentials
import googleapiclient.discovery
import loguru

from bot.common import _config, _io, _paths, _vocabulary
from bot.core import _excel
from bot.model import _status_mail
from bot.sources import _gmail_alerts

# A skipped, rejected or offered suggestion gets no status from a mail any more.
OPEN_STATUSES: set[_vocabulary.SuggestionStatus] = {
    _vocabulary.SuggestionStatus.applied,
    _vocabulary.SuggestionStatus.interview,
    _vocabulary.SuggestionStatus.suggested,
}
# Mails name "Acme Tech", rarely "Acme Tech GmbH"; the legal form would make the phrase search miss them.
LEGAL_FORM: re.Pattern[str] = re.compile(
    r"\s+(gmbh|ag|se|kg|ltd\.?|limited|inc\.?|plc|b\.v\.|n\.v\.|a/s|as|ab|asa|oy|sa|s\.a\.|llc)$",
    re.IGNORECASE,
)
COMPANIES_PER_QUERY: int = 20
MAX_TEXT_CHARS: int = 4_000


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CollectResult(_vocabulary.BaseModel):
    """Docu"""

    suggestions: int
    mails: int
    path: pathlib.Path


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_suggestions(*, paths: _paths.Paths) -> list[_status_mail.MailSuggestion]:
    """Docu"""
    inputs: list[pathlib.Path] = _excel.search_input_workbooks(paths=paths)
    workbooks: list[_excel.SuggestionSheets] = [_excel.read_workbook(path=path) for path in inputs]
    archive: dict[str, _excel.SuggestionRow] = _excel.merge_workbooks(workbooks=workbooks)
    out: list[_status_mail.MailSuggestion] = [
        _status_mail.MailSuggestion(
            job_id=row.job_id, date=row.date, company=row.company, position=row.position, status=row.status
        )
        for row in archive.values()
        if row.status in OPEN_STATUSES
    ]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_window_start(
    *, state_path: pathlib.Path, window_end: datetime.datetime, days: int
) -> datetime.datetime:
    """Docu"""
    if state_path.exists():
        state: _status_mail.StatusMailState = _status_mail.StatusMailState.model_validate_json(
            state_path.read_bytes()
        )
        return state.checked_until
    out: datetime.datetime = window_end - datetime.timedelta(days=days)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_query(*, companies: list[str], after: datetime.datetime, alert_sender: str) -> str | None:
    """Docu"""
    names: list[str] = []
    for company in companies:
        name: str = LEGAL_FORM.sub("", company.replace('"', "")).strip()
        # An empty phrase "" would match every mail of the window.
        if not name:
            loguru.logger.warning(f"company without a searchable name, no mails searched for it: {company=}")
            continue
        names.append(name)
    if not names:
        return None
    phrases: str = " ".join(f'"{name}"' for name in names)
    out: str = f"after:{int(after.timestamp())} -from:{alert_sender} -in:sent {{{phrases}}}"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_status_mails(*, messages: list[_gmail_alerts.GmailMessage]) -> list[_status_mail.StatusMail]:
    """Docu"""
    out: list[_status_mail.StatusMail] = []
    for message in messages:
        # Many applicant-tracking mails are HTML only; the snippet then carries the evidence.
        text: str | None = message.payload.search_text() or message.snippet
        mail: _status_mail.StatusMail = _status_mail.StatusMail(
            mail_id=message.id,
            received=message.compute_received_date(),
            sender=message.payload.search_header("From"),
            subject=message.payload.search_header("Subject"),
            text=text[:MAX_TEXT_CHARS] if text else None,
        )
        out.append(mail)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_company_messages(
    *,
    service: googleapiclient.discovery.Resource,
    companies: list[str],
    after: datetime.datetime,
    alert_sender: str,
) -> list[_gmail_alerts.GmailMessage]:
    """Docu"""
    # ponytail: one query per 20 companies; a Gmail label filter would cut calls once the list is long.
    messages: dict[str, _gmail_alerts.GmailMessage] = {}
    for start in range(0, len(companies), COMPANIES_PER_QUERY):
        chunk: list[str] = companies[start : start + COMPANIES_PER_QUERY]
        query: str | None = build_query(companies=chunk, after=after, alert_sender=alert_sender)
        if query is None:
            continue
        for message in _gmail_alerts.search_messages(service=service, query=query):
            messages[message.id] = message
    out: list[_gmail_alerts.GmailMessage] = list(messages.values())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Collect mails since the last run for companies in the Suggestion List."
    )
    parser.add_argument("--days", type=int, default=1, help="lookback of the first run (no state file yet)")
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    search_config: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())
    suggestions: list[_status_mail.MailSuggestion] = search_suggestions(paths=paths)
    companies: list[str] = sorted({suggestion.company for suggestion in suggestions})
    window_end: datetime.datetime = datetime.datetime.now().astimezone()
    window_start: datetime.datetime = compute_window_start(
        state_path=paths.status_mails_state(), window_end=window_end, days=args.days
    )
    # ____________________________________________________________________________________________________

    messages: list[_gmail_alerts.GmailMessage] = []
    if companies:
        credentials: google.oauth2.credentials.Credentials = _gmail_alerts.configure_credentials(
            settings=settings.gmail, request=google.auth.transport.requests.Request()
        )
        service: googleapiclient.discovery.Resource = googleapiclient.discovery.build(
            "gmail", "v1", credentials=credentials, cache_discovery=False
        )
        messages = search_company_messages(
            service=service,
            companies=companies,
            after=window_start,
            alert_sender=search_config.linkedin_alerts.sender,
        )
    # Mail content is personal data: only counts go to the log.
    loguru.logger.info(f"{len(companies)=} {len(messages)=} {window_start=}")
    candidates: _status_mail.StatusMailCandidates = _status_mail.StatusMailCandidates(
        checked_until=window_end, suggestions=suggestions, mails=build_status_mails(messages=messages)
    )
    paths.jobs_dir().mkdir(parents=True, exist_ok=True)
    _io.write_text_atomic(path=paths.status_mails(), text=candidates.model_dump_json(indent=2))
    result: CollectResult = CollectResult(
        suggestions=len(suggestions), mails=len(candidates.mails), path=paths.status_mails()
    )
    _io.emit(model=result)
