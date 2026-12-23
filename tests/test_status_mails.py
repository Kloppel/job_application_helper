"""Docu"""

import base64
import datetime
import json
import pathlib
import typing

import loguru
import pydantic
import pytest

from bot.common import _paths
from bot.core import _excel, _status_mail_apply
from bot.model import _applied, _status_mail
from bot.sources import _gmail_alerts, _status_mails

MAIL: dict[str, pydantic.JsonValue] = {
    "mail_id": "m1",
    "received": "2026-12-08",
    "sender": "Acme Recruiting <jobs@acme.com>",
    "subject": "Your application: Data Scientist",
    "text": "Dear applicant,\nthank you for your application as Data Scientist.\nKind regards",
}
MATCH: dict[str, pydantic.JsonValue] = {
    "mail_id": "m1",
    "job_id": "li:1",
    "kind": "confirmation",
    "evidence": "thank you for your application as Data Scientist.",
    "is_certain": True,
}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _write_suggestion_list(*, root: pathlib.Path, status: str, notes: str | None) -> _paths.Paths:
    """Docu"""
    row: _excel.SuggestionRow = _excel.SuggestionRow(
        date=datetime.date(2026, 12, 7),
        rank=1,
        score=80,
        company="Acme",
        position="Data Scientist",
        reasoning="Fits.",
        status=status,
        notes=notes,
        job_id="li:1",
        slot="top",
    )
    sheets: _excel.SuggestionSheets = _excel.SuggestionSheets(current=[row], archive=[row])
    _excel.build_workbook(sheets=sheets).save(root / "job_suggestions.xlsx")
    out: _paths.Paths = _paths.Paths(root=root, date=datetime.date(2026, 12, 9))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _apply(
    *, paths: _paths.Paths, match: dict[str, pydantic.JsonValue], mail: dict[str, pydantic.JsonValue]
) -> _status_mail_apply.MailApplyResult:
    """Docu"""
    candidates: _status_mail.StatusMailCandidates = _status_mail.StatusMailCandidates.model_validate(
        {"checked_until": "2026-12-09T08:00:00+01:00", "suggestions": [], "mails": [mail]}
    )
    matches: _status_mail.AgentMailMatches = _status_mail.AgentMailMatches.model_validate(
        {"matches": [match]}
    )
    out: _status_mail_apply.MailApplyResult = _status_mail_apply.StatusMailApplier(paths=paths).apply(
        candidates=candidates, agent_matches=matches
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_certain_confirmation_sets_applied_and_feeds_applied_json(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes="my note")
    assert MATCH["evidence"] in MAIL["text"]

    result: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=MATCH, mail=MAIL)

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    expected_entry: _applied.AppliedEntry = _applied.AppliedEntry(
        company="Acme",
        position="Data Scientist",
        date=datetime.date(2026, 12, 7),
        source_file="job_suggestions.xlsx",
        status="applied",
        job_id="li:1",
    )
    assert result == _status_mail_apply.MailApplyResult(
        statuses_set=1, hints_added=0, applied_added=1, fallback_file=None, warnings=[]
    )
    assert sheets.current[0].status == "applied"
    assert sheets.archive[0].status == "applied"
    assert sheets.archive[0].notes == "my note"
    assert sheets.archive[0].mail_hint is None
    assert _applied.load_applied(path=tmp_path / "data" / "applied.json") == [expected_entry]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_status_set_by_the_owner_wins_and_the_mail_becomes_a_hint(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="skipped", notes=None)

    result: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=MATCH, mail=MAIL)

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert result.statuses_set == 0
    assert result.hints_added == 1
    assert sheets.archive[0].status == "skipped"
    assert sheets.archive[0].mail_hint == (
        "confirmation? 2026-12-08 Acme Recruiting <jobs@acme.com>: Your application: Data Scientist"
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_uncertain_mail_is_a_hint_once_and_leaves_status_and_notes(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes="my note")
    uncertain: dict[str, pydantic.JsonValue] = {**MATCH, "kind": "invitation", "is_certain": False}

    first: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=uncertain, mail=MAIL)
    second: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=uncertain, mail=MAIL)

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert first.statuses_set == 0
    assert first.hints_added == 1
    assert second.hints_added == 0
    assert sheets.current[0].status == "suggested"
    assert sheets.current[0].notes == "my note"
    assert sheets.current[0].mail_hint == (
        "invitation? 2026-12-08 Acme Recruiting <jobs@acme.com>: Your application: Data Scientist"
    )
    assert not (tmp_path / "data" / "applied.json").exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_evidence_quoted_across_a_line_break_is_verbatim(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes=None)
    wrapped: dict[str, pydantic.JsonValue] = {**MATCH, "evidence": "Dear applicant, thank you"}
    assert "Dear applicant,\nthank you" in MAIL["text"]

    result: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=wrapped, mail=MAIL)

    assert result.statuses_set == 1


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_evidence_that_is_not_in_the_mail_raises_and_changes_nothing(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes=None)
    invented: dict[str, pydantic.JsonValue] = {**MATCH, "evidence": "We are pleased to invite you."}
    assert "We are pleased to invite you." not in MAIL["text"]

    with pytest.raises(ValueError) as exc_info:
        _apply(paths=paths, match=invented, mail=MAIL)

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert "evidence is not a verbatim quote of the mail" in str(exc_info.value)
    assert sheets.archive[0].status == "suggested"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_match_to_a_job_outside_the_suggestion_list_raises(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes=None)
    other_job: dict[str, pydantic.JsonValue] = {**MATCH, "job_id": "li:2"}

    with pytest.raises(ValueError) as exc_info:
        _apply(paths=paths, match=other_job, mail=MAIL)

    assert "matched job is not in the Suggestion List" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_one_mail_matched_to_two_suggestions_is_invalid() -> None:
    """Docu"""
    second_match: dict[str, pydantic.JsonValue] = {**MATCH, "job_id": "li:2"}

    with pytest.raises(pydantic.ValidationError) as exc_info:
        _status_mail.AgentMailMatches.model_validate({"matches": [MATCH, second_match]})

    assert "a mail belongs to at most one suggestion" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_status_and_hint_of_a_locked_workbook_survive_the_fallback_merge(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes=None)
    (tmp_path / "~$job_suggestions.xlsx").write_text("lock")
    second_mail: dict[str, pydantic.JsonValue] = {**MAIL, "mail_id": "m2", "subject": "Re: Data Scientist"}
    uncertain: dict[str, pydantic.JsonValue] = {
        **MATCH,
        "mail_id": "m2",
        "kind": "invitation",
        "is_certain": False,
    }

    locked: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=MATCH, mail=MAIL)
    (tmp_path / "~$job_suggestions.xlsx").unlink()
    unlocked: _status_mail_apply.MailApplyResult = _apply(paths=paths, match=uncertain, mail=second_mail)

    sheets: _excel.SuggestionSheets = _excel.read_workbook(path=tmp_path / "job_suggestions.xlsx")
    assert len(locked.warnings) == 1
    assert unlocked.warnings == []
    assert sheets.archive[0].status == "applied"
    assert sheets.archive[0].mail_hint == (
        "invitation? 2026-12-08 Acme Recruiting <jobs@acme.com>: Re: Data Scientist"
    )
    assert list(tmp_path.glob("job_suggestions_*.xlsx")) == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_query_searches_the_companies_without_legal_form_and_skips_alerts_and_sent_mail() -> None:
    """Docu"""
    query: str = _status_mails.build_query(
        companies=["Acme Tech GmbH", "Foo AG", 'Bar "Labs" B.V.'],
        after=datetime.datetime(2026, 12, 8, 8, 0, tzinfo=datetime.UTC),
        alert_sender="jobalerts-noreply@linkedin.com",
    )

    assert query == (
        'after:1796716800 -from:jobalerts-noreply@linkedin.com -in:sent {"Acme Tech" "Foo" "Bar Labs"}'
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_mail_takes_sender_subject_and_text_part_or_else_the_snippet() -> None:
    """Docu"""
    encoded: str = base64.urlsafe_b64encode(b"Thank you for applying.").decode().rstrip("=")
    with_text: _gmail_alerts.GmailMessage = _gmail_alerts.GmailMessage.model_validate(
        {
            "id": "m1",
            "internalDate": "1796716800000",
            "snippet": "Thank you",
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "From", "value": "jobs@acme.com"},
                    {"name": "Subject", "value": "Your application"},
                ],
                "body": {"data": encoded},
            },
        }
    )
    html_only: _gmail_alerts.GmailMessage = _gmail_alerts.GmailMessage.model_validate(
        {
            "id": "m2",
            "internalDate": "1796716800000",
            "snippet": "We regret to inform you",
            "payload": {"mimeType": "text/html", "headers": [], "body": {"data": "PGI-PC9iPg"}},
        }
    )

    mails: list[_status_mail.StatusMail] = _status_mails.build_status_mails(messages=[with_text, html_only])

    assert mails == [
        _status_mail.StatusMail(
            mail_id="m1",
            received=datetime.date(2026, 12, 8),
            sender="jobs@acme.com",
            subject="Your application",
            text="Thank you for applying.",
        ),
        _status_mail.StatusMail(
            mail_id="m2",
            received=datetime.date(2026, 12, 8),
            sender=None,
            subject=None,
            text="We regret to inform you",
        ),
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_first_run_looks_back_n_days(tmp_path: pathlib.Path) -> None:
    """Docu"""
    start: datetime.datetime = _status_mails.compute_window_start(
        state_path=tmp_path / "status_mails_state.json",
        window_end=datetime.datetime(2026, 12, 9, 8, 0, tzinfo=datetime.UTC),
        days=2,
    )

    assert start == datetime.datetime(2026, 12, 7, 8, 0, tzinfo=datetime.UTC)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_later_run_starts_where_the_last_applied_run_ended(tmp_path: pathlib.Path) -> None:
    """Docu"""
    state_path: pathlib.Path = tmp_path / "status_mails_state.json"
    state_path.write_text('{"checked_until": "2026-12-08T20:00:00+00:00"}')

    start: datetime.datetime = _status_mails.compute_window_start(
        state_path=state_path, window_end=datetime.datetime(2026, 12, 9, 8, 0, tzinfo=datetime.UTC), days=2
    )

    assert start == datetime.datetime(2026, 12, 8, 20, 0, tzinfo=datetime.UTC)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_open_suggestion_is_a_mail_target(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="applied", notes=None)

    suggestions: list[_status_mail.MailSuggestion] = _status_mails.search_suggestions(paths=paths)

    assert suggestions == [
        _status_mail.MailSuggestion(
            job_id="li:1",
            date=datetime.date(2026, 12, 7),
            company="Acme",
            position="Data Scientist",
            status="applied",
        )
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_skipped_suggestion_gets_no_mail(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="skipped", notes=None)

    assert _status_mails.search_suggestions(paths=paths) == []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_run_without_mails_needs_no_agent_answer_and_moves_the_state_on(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes=None)
    paths.jobs_dir().mkdir(parents=True)
    paths.status_mails().write_text(
        '{"checked_until": "2026-12-09T08:00:00+01:00", "suggestions": [], "mails": []}'
    )
    assert not paths.status_mails_agent().exists()

    result: _status_mail_apply.MailApplyResult = _status_mail_apply.run_status_mails(paths=paths)

    state: _status_mail.StatusMailState = _status_mail.StatusMailState.model_validate_json(
        paths.status_mails_state().read_bytes()
    )
    assert result.statuses_set == 0
    assert state.checked_until == datetime.datetime.fromisoformat("2026-12-09T08:00:00+01:00")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_apply_keeps_the_state_so_the_mails_are_read_again(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _write_suggestion_list(root=tmp_path, status="suggested", notes=None)
    paths.jobs_dir().mkdir(parents=True)
    candidates: _status_mail.StatusMailCandidates = _status_mail.StatusMailCandidates.model_validate(
        {"checked_until": "2026-12-09T08:00:00+01:00", "suggestions": [], "mails": [MAIL]}
    )
    paths.status_mails().write_text(candidates.model_dump_json())
    paths.status_mails_agent().write_text(
        _status_mail.AgentMailMatches.model_validate(
            {"matches": [{**MATCH, "evidence": "We are pleased to invite you."}]}
        ).model_dump_json()
    )

    with pytest.raises(ValueError) as exc_info:
        _status_mail_apply.run_status_mails(paths=paths)

    assert "evidence is not a verbatim quote" in str(exc_info.value)
    assert not paths.status_mails_state().exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_mail_without_text_part_and_snippet_has_no_text() -> None:
    """Docu"""
    bare: _gmail_alerts.GmailMessage = _gmail_alerts.GmailMessage.model_validate(
        {
            "id": "m3",
            "internalDate": "1796716800000",
            "payload": {"mimeType": "text/html", "headers": [{"name": "Subject", "value": "Absage"}]},
        }
    )

    mails: list[_status_mail.StatusMail] = _status_mails.build_status_mails(messages=[bare])

    assert mails == [
        _status_mail.StatusMail(
            mail_id="m3", received=datetime.date(2026, 12, 8), sender=None, subject="Absage", text=None
        )
    ]
    assert mails[0].has_quote("Absage")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class HintCase(typing.NamedTuple):
    """Docu"""

    sender: str | None
    subject: str | None
    expected: str


hint_cases: list[HintCase] = [
    HintCase(
        sender="jobs@acme.com",
        subject="Re: Data Scientist",
        expected="invitation? 2026-12-08 jobs@acme.com: Re: Data Scientist",
    ),
    HintCase(
        sender=None, subject="Re: Data Scientist", expected="invitation? 2026-12-08: Re: Data Scientist"
    ),
    HintCase(sender="jobs@acme.com", subject=None, expected="invitation? 2026-12-08 jobs@acme.com"),
    HintCase(sender=None, subject=None, expected="invitation? 2026-12-08"),
]


@pytest.mark.parametrize("case", hint_cases)
def test_hint_leaves_out_a_missing_sender_or_subject(case: HintCase) -> None:
    """Docu"""
    mail: _status_mail.StatusMail = _status_mail.StatusMail(
        mail_id="m1", received=datetime.date(2026, 12, 8), sender=case.sender, subject=case.subject, text="Hi"
    )

    assert mail.build_hint(_status_mail.MailKind.invitation) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_query_skips_a_company_without_name_after_the_legal_form_and_logs_it() -> None:
    """Docu"""
    warnings: list[str] = []
    sink_id: int = loguru.logger.add(warnings.append, level="WARNING", format="{message}")

    query: str | None = _status_mails.build_query(
        companies=["Acme Tech GmbH", '""'],
        after=datetime.datetime(2026, 12, 8, 8, 0, tzinfo=datetime.UTC),
        alert_sender="jobalerts-noreply@linkedin.com",
    )

    loguru.logger.remove(sink_id)
    assert query == 'after:1796716800 -from:jobalerts-noreply@linkedin.com -in:sent {"Acme Tech"}'
    assert warnings == ["company without a searchable name, no mails searched for it: company='\"\"'\n"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_query_of_only_nameless_companies_is_none() -> None:
    """Docu"""
    query: str | None = _status_mails.build_query(
        companies=['""'],
        after=datetime.datetime(2026, 12, 8, 8, 0, tzinfo=datetime.UTC),
        alert_sender="jobalerts-noreply@linkedin.com",
    )

    assert query is None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_agent_answer_is_validated_and_written(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 9))
    envelope: pathlib.Path = tmp_path / "envelope.json"
    envelope.write_text(
        json.dumps({"is_error": False, "session_id": "s1", "structured_output": {"matches": [MATCH]}})
    )

    _status_mail_apply.write_agent_matches(paths=paths, envelope=envelope)

    written: _status_mail.AgentMailMatches = _status_mail.AgentMailMatches.model_validate_json(
        paths.status_mails_agent().read_bytes()
    )
    assert written == _status_mail.AgentMailMatches.model_validate({"matches": [MATCH]})


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_failed_agent_answer_raises_and_writes_nothing(tmp_path: pathlib.Path) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 9))
    envelope: pathlib.Path = tmp_path / "envelope.json"
    envelope.write_text(json.dumps({"is_error": True, "subtype": "error_max_turns"}))

    with pytest.raises(RuntimeError) as exc_info:
        _status_mail_apply.write_agent_matches(paths=paths, envelope=envelope)

    assert "mail agent failed: envelope.subtype='error_max_turns'" in str(exc_info.value)
    assert not paths.status_mails_agent().exists()
