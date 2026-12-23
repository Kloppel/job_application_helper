"""Docu"""

from __future__ import annotations

import datetime
import re

import pydantic

from bot.common import _paths, _vocabulary
from bot.model import _cv

JOB_ID_PATTERN: re.Pattern[str] = re.compile(r"^<!-- job_id: (\S+) -->$")
ACTION_LABELS: str = "|".join(re.escape(action.value) for action in _vocabulary.ReviewAction)
TICK_PATTERN: re.Pattern[str] = re.compile(rf"^\s*[-*] \[[xX]\] ({ACTION_LABELS})\s*$")
REJECTED_CV_CHANGE_PATTERN: re.Pattern[str] = re.compile(r"^\s*[-*] \[ \] CV (add|remove): (.+?)\s*$")
# Seen on a screen at work: no company name, nothing that says "application".
FAILURE_NOTIFICATION: str = "Review: Fehler, siehe Log"
INTRO: str = (
    "Untick a CV Change you do not want. Tick a box and save."
    " ready to apply: builds the Job CV and the merged PDF, then opens the folder and the application page."
    " write recruiter: copies the Recruiter Message and opens a LinkedIn search for the company's recruiters."
    " Each box acts once; a box that failed acts again after you untick it, save, tick it and save."
    " The status lives only in job_suggestions.xlsx."
    " A rerun of the pipeline rewrites this file and keeps only the boxes; other edits are lost."
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ReviewTick(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    review_action: _vocabulary.ReviewAction

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_key(self) -> str:
        """Docu"""
        out: str = f"{self.job_id} {self.review_action.value}"
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CVChangeTick(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID | None = pydantic.Field(description="None: a CV Change of the Master CV review")
    action: _vocabulary.CVChangeAction
    term: str

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def from_change(*, job_id: str | None, change: _cv.CVChange) -> CVChangeTick:
        """Docu"""
        out: CVChangeTick = CVChangeTick(job_id=job_id, action=change.action, term=change.term)
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class JobMatch(_vocabulary.BaseModel):
    """Docu"""

    job_id: _vocabulary.JobID
    groups: list[str]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ReviewEntry(_vocabulary.BaseModel):
    """Docu"""

    rank: int
    company: str
    position: str
    score: _vocabulary.Score
    job_id: _vocabulary.JobID
    folder_name: str | None
    cv_changes: list[_cv.CVChange]
    keyword_score: _cv.KeywordScore | None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_section(self, *, ticks: frozenset[ReviewTick], rejected: frozenset[CVChangeTick]) -> str:
        """Docu"""
        heading: str = f"## {self.rank}. {self.company}: {self.position} (score {self.score})"
        if self.folder_name is None:
            return f"{heading}\n\n<!-- job_id: {self.job_id} -->\nNo application folder.\n"

        # The Keyword Score is computed once, for all proposed CV Changes; an untick does not change it.
        diff_link: str = (
            ""
            if self.keyword_score is None
            else f"[CV diff]({self.folder_name}/{_paths.CV_DIFF_NAME}), Keyword Score"
            f" {self.keyword_score.before:.0%} before, {self.keyword_score.after:.0%} after"
            " all proposed CV Changes\n"
        )
        links: str = f"[Folder]({self.folder_name}/)\n{diff_link}"
        boxes: list[str] = []
        for change in self.cv_changes:
            cv_change_tick: CVChangeTick = CVChangeTick.from_change(job_id=self.job_id, change=change)
            cv_mark: str = " " if cv_change_tick in rejected else "x"
            boxes.append(f"- [{cv_mark}] CV {change.action.value}: {change.term}\n")
        for review_action in _vocabulary.ReviewAction:
            tick: ReviewTick = ReviewTick(job_id=self.job_id, review_action=review_action)
            mark: str = "x" if tick in ticks else " "
            boxes.append(f"- [{mark}] {review_action.value}\n")
        out: str = f"{heading}\n\n<!-- job_id: {self.job_id} -->\n{links}\n{''.join(boxes)}"
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_review_text(
    *,
    date: datetime.date,
    entries: list[ReviewEntry],
    ticks: frozenset[ReviewTick],
    rejected: frozenset[CVChangeTick],
) -> str:
    """Docu"""
    sections: list[str] = [entry.build_section(ticks=ticks, rejected=rejected) for entry in entries]
    out: str = "\n".join([f"# Review {date.isoformat()}\n\n{INTRO}\n", *sections])
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_job_matches(*, text: str, pattern: re.Pattern[str]) -> list[JobMatch]:
    """Docu"""
    out: list[JobMatch] = []
    job_id: str | None = None
    for line in text.splitlines():
        job_id_match: re.Match[str] | None = JOB_ID_PATTERN.match(line)
        if job_id_match is not None:
            job_id = job_id_match.group(1)
        line_match: re.Match[str] | None = pattern.match(line)
        if line_match is not None and job_id is not None:
            out.append(JobMatch(job_id=job_id, groups=list(line_match.groups())))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_ticks(*, text: str) -> frozenset[ReviewTick]:
    """Docu"""
    ticks: set[ReviewTick] = set()
    for job_match in search_job_matches(text=text, pattern=TICK_PATTERN):
        review_action: _vocabulary.ReviewAction = _vocabulary.ReviewAction(job_match.groups[0])
        ticks.add(ReviewTick(job_id=job_match.job_id, review_action=review_action))
    out: frozenset[ReviewTick] = frozenset(ticks)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_rejected_cv_changes(*, text: str) -> frozenset[CVChangeTick]:
    """Docu"""
    rejected: set[CVChangeTick] = set()
    for job_match in search_job_matches(text=text, pattern=REJECTED_CV_CHANGE_PATTERN):
        action: _vocabulary.CVChangeAction = _vocabulary.CVChangeAction(job_match.groups[0])
        rejected.add(CVChangeTick(job_id=job_match.job_id, action=action, term=job_match.groups[1]))
    out: frozenset[CVChangeTick] = frozenset(rejected)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_rejected_master_cv_changes(*, text: str) -> frozenset[CVChangeTick]:
    """Docu"""
    rejected: set[CVChangeTick] = set()
    for line in text.splitlines():
        line_match: re.Match[str] | None = REJECTED_CV_CHANGE_PATTERN.match(line)
        if line_match is not None:
            action: _vocabulary.CVChangeAction = _vocabulary.CVChangeAction(line_match.group(1))
            rejected.add(CVChangeTick(job_id=None, action=action, term=line_match.group(2)))
    out: frozenset[CVChangeTick] = frozenset(rejected)
    return out
