"""Docu"""

from __future__ import annotations

import argparse
import datetime
import pathlib
import subprocess
import typing
import urllib.parse

import loguru
import pydantic

import bot.model._cv
from bot.common import _config, _io, _paths, _vocabulary
from bot.core import _applications, _cv, _daily_run, _excel, _master_cv, _review
from bot.model import _job

REVIEW_DAYS: int = 7
PEOPLE_SEARCH_URL: str = "https://www.linkedin.com/search/results/people/"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_recruiter_search_url(*, company: str) -> str:
    """Docu"""
    keywords: str = f'{company} (recruiter OR "talent acquisition")'
    out: str = f"{PEOPLE_SEARCH_URL}?keywords={urllib.parse.quote(keywords)}"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_job(*, folder: pathlib.Path) -> _job.Job:
    """Docu"""
    out: _job.Job = _job.Job.model_validate_json((folder / _paths.JOB_POSTING_NAME).read_bytes())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class TickRecord(_vocabulary.BaseModel):
    """Docu"""

    done: frozenset[_review.ReviewTick]
    failed: frozenset[_review.ReviewTick]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def from_file(*, path: pathlib.Path) -> TickRecord:
        """Docu"""
        if not path.exists():
            return TickRecord(done=frozenset(), failed=frozenset())
        out: TickRecord = TickRecord.model_validate_json(path.read_bytes())
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def write(self, *, path: pathlib.Path) -> None:
        """Docu"""
        _io.write_text_atomic(path=path, text=self.model_dump_json(indent=2) + "\n")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ReviewWatcher(_vocabulary.BaseModel):
    """Docu"""

    root: pathlib.Path
    today: datetime.date
    application: _config.ApplicationSettings
    opener: list[str] = pydantic.Field(default=["open"], description="opens a path or URL (seam for tests)")
    clipboard: list[str] = pydantic.Field(default=["pbcopy"], description="reads the clipboard text on stdin")
    latexmk: list[str] = pydantic.Field(
        default=_cv.LATEXMK, description="compiles the Job CV (seam for tests)"
    )

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def run(self) -> None:
        """Docu"""
        first_day: datetime.date = self.today - datetime.timedelta(days=REVIEW_DAYS - 1)
        for day_dir in sorted((self.root / "applications").glob("????-??-??")):
            date: datetime.date = datetime.date.fromisoformat(day_dir.name)
            paths: _paths.Paths = _paths.Paths(root=self.root, date=date)
            if date >= first_day and paths.review_file().exists():
                self._apply_review_file(paths=paths)
        master_cv_review: _master_cv.MasterCVReview = _master_cv.MasterCVReview(
            paths=_paths.Paths(root=self.root, date=self.today),
            application=self.application,
            latexmk=self.latexmk,
        )
        master_cv_review.run()

    def _apply_review_file(self, *, paths: _paths.Paths) -> None:
        """Docu"""
        review_text: str = paths.review_file().read_text(encoding="utf-8")
        ticks: frozenset[_review.ReviewTick] = _review.search_ticks(text=review_text)
        old_record: TickRecord = TickRecord.from_file(path=paths.review_done())
        # A failed tick the owner unticked is forgotten, so ticking it again acts again.
        record: TickRecord = TickRecord(done=old_record.done, failed=old_record.failed & ticks)
        if record != old_record:
            record.write(path=paths.review_done())
        new_ticks: list[_review.ReviewTick] = sorted(
            ticks - record.done - record.failed, key=_review.ReviewTick.build_key
        )
        if not new_ticks:
            return

        rejected: frozenset[_review.CVChangeTick] = _review.search_rejected_cv_changes(text=review_text)
        folders: dict[str, pathlib.Path] = _excel.search_application_folders(paths=paths)
        for tick in new_ticks:
            loguru.logger.info(f"review tick: {tick.job_id=} {tick.review_action=}")
            try:
                self._apply_tick(tick=tick, folder=folders.get(tick.job_id), rejected=rejected)
            except Exception:  # task boundary of the launchd watcher: one failed tick stops no other tick
                loguru.logger.exception(f"review tick failed: {tick=} {paths.review_file()}")
                record = TickRecord(done=record.done, failed=record.failed | {tick})
                _daily_run.send_notification(text=_review.FAILURE_NOTIFICATION, open_target=None)
            else:
                record = TickRecord(done=record.done | {tick}, failed=record.failed)
            record.write(path=paths.review_done())

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _apply_tick(
        self,
        *,
        tick: _review.ReviewTick,
        folder: pathlib.Path | None,
        rejected: frozenset[_review.CVChangeTick],
    ) -> None:
        """Docu"""
        if folder is None:
            raise ValueError(f"ticked job has no application folder: {tick=}")
        match tick.review_action:
            case _vocabulary.ReviewAction.ready_to_apply:
                self._apply_ready_to_apply(folder=folder, job_id=tick.job_id, rejected=rejected)
            case _vocabulary.ReviewAction.write_recruiter:
                self._apply_write_recruiter(folder=folder)
            case _ as unreachable:  # pragma: no cover
                typing.assert_never(unreachable)

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _apply_ready_to_apply(
        self, *, folder: pathlib.Path, job_id: str, rejected: frozenset[_review.CVChangeTick]
    ) -> None:
        """Docu"""
        self._build_job_cv(folder=folder, job_id=job_id, rejected=rejected)
        requirements: _excel.Requirements = _excel.read_requirements(folder=folder)
        apply_url: str = _excel.build_apply_url(requirements=requirements, job=read_job(folder=folder))
        self._open(target=str(folder))
        self._open(target=apply_url)

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _build_job_cv(
        self, *, folder: pathlib.Path, job_id: str, rejected: frozenset[_review.CVChangeTick]
    ) -> None:
        """Docu"""
        accepted: list[bot.model._cv.CVChange] = []
        for change in _cv.read_cv_changes(folder=folder):
            if _review.CVChangeTick.from_change(job_id=job_id, change=change) not in rejected:
                accepted.append(change)
        master_cv: pathlib.Path = _paths.Paths(root=self.root, date=self.today).master_cv_tex()
        # The folder's copy is the Master CV its CV Changes were proposed against. Folders from before
        # prepare-application wrote the copy (12 from 2026-12-18) start from the current Master CV.
        master_copy: pathlib.Path = folder / _paths.MASTER_CV_COPY_NAME
        if not master_copy.exists():
            loguru.logger.warning(
                f"no {_paths.MASTER_CV_COPY_NAME} in {folder}: the Job CV starts from the current Master CV"
            )
            master_copy = master_cv
        master_tex: str = master_copy.read_text(encoding="utf-8")
        job_cv_tex: str = (
            _cv.build_job_cv_tex(
                master_tex=master_tex, section_title=self.application.cv_skills_section, changes=accepted
            )
            if accepted
            else master_tex
        )
        _cv.compile_cv(
            master_cv=master_cv,
            tex=job_cv_tex,
            output=folder / _paths.JOB_CV_NAME,
            latexmk=self.latexmk,
            tex_bin=self.application.tex_bin,
        )
        # Written only after the build: a failed build leaves no Job_CV.tex without its Job_CV.pdf.
        (folder / _paths.JOB_CV_TEX_NAME).write_text(job_cv_tex, encoding="utf-8")
        _applications.rebuild_merged_pdf_with_job_cv(folder=folder, application=self.application)
        loguru.logger.info(f"Job CV with {len(accepted)} CV Changes: {folder / _paths.JOB_CV_NAME}")

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _apply_write_recruiter(self, *, folder: pathlib.Path) -> None:
        """Docu"""
        # Hard rule 1: only the clipboard and a search page; nothing is pasted or sent in LinkedIn.
        job: _job.Job = read_job(folder=folder)
        message: str = (folder / _paths.RECRUITER_MESSAGE_NAME).read_text(encoding="utf-8")
        subprocess.run(self.clipboard, input=message, text=True, check=True)
        self._open(target=build_recruiter_search_url(company=job.company))

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _open(self, *, target: str) -> None:
        """Docu"""
        subprocess.run([*self.opener, target], check=True)
        loguru.logger.info(f"opened {target}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Act on the ticks of the Review Files of the last 7 days (started by launchd)"
    )
    args: argparse.Namespace = parser.parse_args()

    paths: _paths.Paths = _paths.Paths(root=args.root.resolve(), date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    watcher: ReviewWatcher = ReviewWatcher(
        root=paths.root, today=paths.date, application=settings.application
    )
    watcher.run()
