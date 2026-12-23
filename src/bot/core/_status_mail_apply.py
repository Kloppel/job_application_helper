"""Docu"""

from __future__ import annotations

import argparse
import pathlib

import loguru

from bot.common import _io, _paths, _vocabulary
from bot.core import _excel
from bot.model import _status_mail


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MailApplyResult(_vocabulary.BaseModel):
    """Docu"""

    statuses_set: int
    hints_added: int
    applied_added: int
    fallback_file: str | None
    warnings: list[str]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MailAgentEnvelope(_vocabulary.BaseModel, extra="allow"):
    """Docu"""

    is_error: bool
    subtype: str | None = None
    structured_output: _status_mail.AgentMailMatches | None = None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def apply_mail(
    *, row: _excel.SuggestionRow, match: _status_mail.MailMatch, mail: _status_mail.StatusMail
) -> _excel.SuggestionRow:
    """Docu"""
    status: _vocabulary.SuggestionStatus = match.kind.to_status()
    if row.status == status:
        return row
    # A status the owner set always wins; the mail then only becomes a hint.
    if match.is_certain and row.status == _vocabulary.SuggestionStatus.suggested:
        return row.model_copy(update={"status": status})

    hint: str = mail.build_hint(match.kind)
    old_hints: list[str] = row.mail_hint.splitlines() if row.mail_hint else []
    if hint in old_hints:
        return row
    out: _excel.SuggestionRow = row.model_copy(update={"mail_hint": "\n".join([*old_hints, hint])})
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class StatusMailApplier(_vocabulary.BaseModel):
    """Docu"""

    paths: _paths.Paths

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def apply(
        self, *, candidates: _status_mail.StatusMailCandidates, agent_matches: _status_mail.AgentMailMatches
    ) -> MailApplyResult:
        """Docu"""
        inputs: list[pathlib.Path] = _excel.search_input_workbooks(paths=self.paths)
        if not inputs:
            raise ValueError(f"no Suggestion List to apply status mails to: {self.paths.excel()}")
        workbooks: list[_excel.SuggestionSheets] = [_excel.read_workbook(path=path) for path in inputs]
        archive: dict[str, _excel.SuggestionRow] = _excel.merge_workbooks(workbooks=workbooks)
        headers: list[str] = _excel.merge_headers(header_lists=[sheets.headers for sheets in workbooks])
        mails: dict[str, _status_mail.StatusMail] = {mail.mail_id: mail for mail in candidates.mails}

        # ____________________________________________________________________________________________________
        statuses_set: int = 0
        hints_added: int = 0
        for match in agent_matches.matches:
            mail: _status_mail.StatusMail = self._assert_match(match=match, mails=mails, archive=archive)
            for key, row in list(archive.items()):
                if row.job_id != match.job_id:
                    continue
                updated: _excel.SuggestionRow = apply_mail(row=row, match=match, mail=mail)
                statuses_set += int(updated.status != row.status)
                hints_added += int(updated.mail_hint != row.mail_hint)
                archive[key] = updated
        loguru.logger.info(f"{len(agent_matches.matches)=} {statuses_set=} {hints_added=}")

        # ____________________________________________________________________________________________________
        current: list[_excel.SuggestionRow] = [archive[row.build_key()] for row in workbooks[-1].current]
        sheets: _excel.SuggestionSheets = _excel.SuggestionSheets(
            current=current, archive=list(archive.values()), headers=headers
        )
        updater: _excel.ExcelUpdater = _excel.ExcelUpdater(paths=self.paths)
        applied_added: int = updater.feed_back_applied(archive=sheets.archive)
        fallback_file: pathlib.Path | None = updater.persist(sheets=sheets, inputs=inputs)
        out: MailApplyResult = MailApplyResult(
            statuses_set=statuses_set,
            hints_added=hints_added,
            applied_added=applied_added,
            fallback_file=str(fallback_file) if fallback_file else None,
            warnings=updater.warn_fallback(fallback_file=fallback_file),
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _assert_match(
        *,
        match: _status_mail.MailMatch,
        mails: dict[str, _status_mail.StatusMail],
        archive: dict[str, _excel.SuggestionRow],
    ) -> _status_mail.StatusMail:
        """Docu"""
        if match.mail_id not in mails:
            raise ValueError(f"matched mail is not a candidate: {match.mail_id=}")
        if not any(row.job_id == match.job_id for row in archive.values()):
            raise ValueError(f"matched job is not in the Suggestion List: {match.job_id=} {match.mail_id=}")
        out: _status_mail.StatusMail = mails[match.mail_id]
        # The quote is not logged: mail text is personal data.
        if not out.has_quote(match.evidence):
            raise ValueError(
                f"evidence is not a verbatim quote of the mail: {match.mail_id=} {match.job_id=}"
            )
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def run_status_mails(*, paths: _paths.Paths) -> MailApplyResult:
    """Docu"""
    candidates: _status_mail.StatusMailCandidates = _status_mail.StatusMailCandidates.model_validate_json(
        paths.status_mails().read_bytes()
    )
    # Without mails the agent step is skipped, so there is no answer to read.
    agent_matches: _status_mail.AgentMailMatches = (
        _status_mail.AgentMailMatches.model_validate_json(paths.status_mails_agent().read_bytes())
        if candidates.mails
        else _status_mail.AgentMailMatches(matches=[])
    )
    out: MailApplyResult = StatusMailApplier(paths=paths).apply(
        candidates=candidates, agent_matches=agent_matches
    )
    # Only an applied window counts as read; a failed run reads the same mails again.
    state: _status_mail.StatusMailState = _status_mail.StatusMailState(checked_until=candidates.checked_until)
    _io.write_text_atomic(path=paths.status_mails_state(), text=state.model_dump_json(indent=2))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Apply the matched status mails to job_suggestions.xlsx"
    )
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()
    result: MailApplyResult = run_status_mails(paths=_paths.Paths(root=args.root, date=args.date))
    _io.emit(model=result)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def write_agent_matches(*, paths: _paths.Paths, envelope: pathlib.Path) -> _status_mail.AgentMailMatches:
    """Docu"""
    agent_envelope: MailAgentEnvelope = MailAgentEnvelope.model_validate_json(envelope.read_bytes())
    if agent_envelope.is_error or agent_envelope.structured_output is None:
        raise RuntimeError(f"mail agent failed: envelope.subtype={agent_envelope.subtype!r}")
    out: _status_mail.AgentMailMatches = agent_envelope.structured_output
    _io.write_text_atomic(path=paths.status_mails_agent(), text=out.model_dump_json(indent=2))
    loguru.logger.info(f"mail agent: {len(out.matches)} matches")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def agent_main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Check the mail agent's answer (claude -p JSON) and write status_mails.agent.json"
    )
    parser.add_argument("--envelope", type=pathlib.Path, required=True)
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()
    write_agent_matches(paths=_paths.Paths(root=args.root, date=args.date), envelope=args.envelope)
