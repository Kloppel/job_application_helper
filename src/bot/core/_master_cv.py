"""Docu"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import sys

import loguru

import bot.model._cv
from bot.common import _config, _io, _paths, _vocabulary
from bot.core import _cv, _daily_run, _review
from bot.model import _report

APPLY_LABEL: str = "apply to Master CV"
APPLY_PATTERN: re.Pattern[str] = re.compile(rf"^\s*[-*] \[[xX]\] {re.escape(APPLY_LABEL)}\s*$", re.MULTILINE)
OUTCOME_NAME: str = "outcome.txt"
INTRO: str = (
    "Untick a CV Change you do not want, then tick the last box and save."
    " The watcher backs up resources/cv/CV.tex and resources/CV.pdf to logs/cv_backups/,"
    " replaces both with the Master CV plus the ticked CV Changes and compiles it."
    " Application folders that exist already keep their Master CV."
    " A failed apply acts again after you untick the box, save, tick it and save."
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_review_text(*, changes: list[bot.model._cv.CVChange], score: bot.model._cv.KeywordScore) -> str:
    """Docu"""
    boxes: list[str] = []
    for change in changes:
        boxes.append(f"- [x] CV {change.action.value}: {change.term}\n")
        if change.evidence is not None:
            boxes.append(f'  Evidence: "{change.evidence}"\n')
        if change.reason is not None:
            boxes.append(f'  Reason: "{change.reason}"\n')
    out: str = (
        f"# Master CV review\n\n{INTRO}\n\n"
        f"[CV diff]({_paths.CV_DIFF_NAME}), Keyword Score {score.before:.0%} before,"
        f" {score.after:.0%} after all proposed CV Changes\n\n"
        f"{''.join(boxes)}\n- [ ] {APPLY_LABEL}\n"
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def propose_master_cv_review(
    *,
    paths: _paths.Paths,
    application: _config.ApplicationSettings,
    proposal: pathlib.Path,
    latexmk: list[str],
) -> _report.CheckReport:
    """Docu"""
    section_title: str = application.cv_skills_section
    errors: list[str] = _cv.check_cv_changes(paths=paths, section_title=section_title, path=proposal)
    if errors:
        return _report.CheckReport(errors=errors, warnings=[])
    cv_changes: bot.model._cv.CVChanges = bot.model._cv.CVChanges.model_validate_json(proposal.read_bytes())
    # The Master CV review broadens the CV: a removal must say why the term is wrong or outdated.
    unexplained: list[str] = [
        f"CV change {change.term!r}: a removal in the Master CV needs a reason"
        for change in cv_changes.changes
        if change.action == _vocabulary.CVChangeAction.remove and not change.reason
    ]
    if unexplained:
        return _report.CheckReport(errors=unexplained, warnings=[])

    review_dir: pathlib.Path = paths.master_cv_review_dir()
    review_dir.mkdir(parents=True, exist_ok=True)
    (review_dir / OUTCOME_NAME).unlink(missing_ok=True)
    shutil.copy2(proposal, review_dir / _paths.CV_CHANGES_NAME)
    master_tex: str = paths.master_cv_tex().read_text(encoding="utf-8")
    diff_tex: str = _cv.build_diff_tex(
        master_tex=master_tex, section_title=section_title, changes=cv_changes.changes
    )
    _cv.compile_cv(
        master_cv=paths.master_cv_tex(),
        tex=diff_tex,
        output=review_dir / _paths.CV_DIFF_NAME,
        latexmk=latexmk,
        tex_bin=application.tex_bin,
    )
    score: bot.model._cv.KeywordScore = _cv.build_keyword_score(
        keywords=cv_changes.keywords,
        master_tex=master_tex,
        section_title=section_title,
        changes=cv_changes.changes,
    )
    _io.write_text_atomic(path=review_dir / _paths.KEYWORD_SCORE_NAME, text=score.model_dump_json(indent=2))
    review_text: str = build_review_text(changes=cv_changes.changes, score=score)
    _io.write_text_atomic(path=paths.master_cv_review_file(), text=review_text)
    loguru.logger.info(f"Master CV review: {paths.master_cv_review_file()}")
    return _report.CheckReport(errors=[], warnings=[])


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MasterCVReview(_vocabulary.BaseModel):
    """Docu"""

    paths: _paths.Paths
    application: _config.ApplicationSettings
    latexmk: list[str]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def run(self) -> None:
        """Docu"""
        review_file: pathlib.Path = self.paths.master_cv_review_file()
        if not review_file.exists():
            return
        review_text: str = review_file.read_text(encoding="utf-8")
        is_ticked: bool = APPLY_PATTERN.search(review_text) is not None
        outcome_path: pathlib.Path = self.paths.master_cv_review_dir() / OUTCOME_NAME
        outcome: str | None = outcome_path.read_text(encoding="utf-8") if outcome_path.exists() else None
        # A failed apply the owner unticked is forgotten, so ticking it again acts again.
        if outcome == _vocabulary.ReviewOutcome.failed and not is_ticked:
            outcome_path.unlink()
            return
        if not is_ticked or outcome is not None:
            return

        try:
            self._apply(review_text=review_text)
        except Exception:  # task boundary of the launchd watcher: a failed apply stops no Review File tick
            loguru.logger.exception(f"Master CV apply failed: {review_file}")
            outcome_path.write_text(_vocabulary.ReviewOutcome.failed, encoding="utf-8")
            _daily_run.send_notification(text=_review.FAILURE_NOTIFICATION, open_target=None)
        else:
            outcome_path.write_text(_vocabulary.ReviewOutcome.done, encoding="utf-8")

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _apply(self, *, review_text: str) -> None:
        """Docu"""
        self._assert_changes_fit()
        accepted: list[bot.model._cv.CVChange] = self._search_accepted_changes(review_text=review_text)
        master_tex: str = self.paths.master_cv_tex().read_text(encoding="utf-8")
        new_tex: str = _cv.build_job_cv_tex(
            master_tex=master_tex,
            section_title=self.application.cv_skills_section,
            changes=accepted,
        )
        backup_dir: pathlib.Path = self._back_up()
        self._replace_master_cv(new_tex=new_tex)
        loguru.logger.info(f"Master CV with {len(accepted)} CV Changes, backup in {backup_dir}")

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _assert_changes_fit(self) -> None:
        """Docu"""
        # The Master CV may have changed since the proposal; a stale proposal must not apply.
        errors: list[str] = _cv.check_cv_changes(
            paths=self.paths,
            section_title=self.application.cv_skills_section,
            path=self.paths.master_cv_review_dir() / _paths.CV_CHANGES_NAME,
        )
        if errors:
            raise ValueError(f"the proposed CV Changes no longer fit the Master CV: {errors}")

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _search_accepted_changes(self, *, review_text: str) -> list[bot.model._cv.CVChange]:
        """Docu"""
        rejected: frozenset[_review.CVChangeTick] = _review.search_rejected_master_cv_changes(
            text=review_text
        )
        out: list[bot.model._cv.CVChange] = []
        for change in _cv.read_cv_changes(folder=self.paths.master_cv_review_dir()):
            if _review.CVChangeTick.from_change(job_id=None, change=change) not in rejected:
                out.append(change)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _back_up(self) -> pathlib.Path:
        """Docu"""
        master_pdf: pathlib.Path = self._master_pdf()
        out: pathlib.Path = self.paths.cv_backups_dir() / _io.compute_now().strftime("%Y-%m-%dT%H-%M-%S")
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.paths.master_cv_tex(), out / self.paths.master_cv_tex().name)
        if master_pdf.exists():
            shutil.copy2(master_pdf, out / master_pdf.name)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _replace_master_cv(self, *, new_tex: str) -> None:
        """Docu"""
        master_pdf: pathlib.Path = self._master_pdf()
        new_pdf: pathlib.Path = master_pdf.with_name(f".{master_pdf.name}.new")
        # Compile first, then CV.tex, then CV.pdf, each replaced in one rename: a failed compile or a failed
        # CV.tex write leaves both files as they were. Only a failed rename of CV.pdf after the new CV.tex
        # leaves the old CV.pdf; logs/cv_backups/ holds the old pair.
        try:
            _cv.compile_cv(
                master_cv=self.paths.master_cv_tex(),
                tex=new_tex,
                output=new_pdf,
                latexmk=self.latexmk,
                tex_bin=self.application.tex_bin,
            )
            _io.write_text_atomic(path=self.paths.master_cv_tex(), text=new_tex)
            new_pdf.replace(master_pdf)
        finally:
            new_pdf.unlink(missing_ok=True)

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _master_pdf(self) -> pathlib.Path:
        """Docu"""
        out: pathlib.Path = self.paths.resources_dir() / self.application.default_documents[0]
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Check proposed Master CV Changes, write their Review File, diff PDF and Keyword Score"
    )
    parser.add_argument("--proposal", type=pathlib.Path, required=True)
    args: argparse.Namespace = parser.parse_args()

    paths: _paths.Paths = _paths.Paths(root=args.root.resolve(), date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    report: _report.CheckReport = propose_master_cv_review(
        paths=paths, application=settings.application, proposal=args.proposal.resolve(), latexmk=_cv.LATEXMK
    )
    _io.emit(model=report)
    sys.exit(report.compute_exit_code())
