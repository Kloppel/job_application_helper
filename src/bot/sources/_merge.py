"""Docu"""

import argparse
import datetime
import pathlib
import re

import loguru

from bot.common import _config, _io, _naming, _paths, _vocabulary
from bot.model import _job


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MergeResult(_vocabulary.BaseModel):
    """Docu"""

    count: int
    excluded: int
    duplicates: int
    seen_before: int
    too_old: int
    outside_region: int


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MergeOutcome(_vocabulary.BaseModel):
    """Docu"""

    jobs: list[_job.Job]
    result: MergeResult


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_company_key(*, company: str) -> str:
    """Docu"""
    out: str = "".join(_naming.compute_company_words(company=company))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_duplicate_key(*, job: _job.Job) -> str:
    """Docu"""
    # "(m/w/d)" and "(all genders)" differ between the Arbeitsagentur and LinkedIn for the same posting.
    title_without_tags: str = re.sub(r"\([^)]*\)", " ", job.title)
    title_key: str = re.sub(r"[^a-z0-9]+", "", _naming.compute_ascii(text=title_without_tags).casefold())
    out: str = f"{compute_company_key(company=job.company)}|{title_key}"
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_excluded(*, job: _job.Job, exclude_companies: list[str]) -> bool:
    """Docu"""
    company_key: str = compute_company_key(company=job.company)
    for excluded_company in exclude_companies:
        excluded_key: str = compute_company_key(company=excluded_company)
        if excluded_key and excluded_key in company_key:
            return True
    return False


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_better_duplicate(*, candidate: _job.Job, holder: _job.Job) -> bool:
    """Docu"""
    # The entry with a description wins, then the one with a known country; on a tie the holder stays.
    if bool(candidate.description) != bool(holder.description):
        return bool(candidate.description)
    out: bool = candidate.country is not None and holder.country is None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class JobMerger(_vocabulary.BaseModel):
    """Docu"""

    date: datetime.date
    days: int
    exclude_companies: list[str]
    earlier_keys: set[str]
    countries: list[_vocabulary.CountryCode]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def merge(self, *, existing: list[_job.Job], collected: list[_job.Job]) -> MergeOutcome:
        """Docu"""
        # An existing raw_jobs.json may hold enrichment (description, listed_at, is_closed): it wins on a tie.
        jobs: list[_job.Job] = list(existing)
        positions: dict[str, int] = {}
        for position, job in enumerate(existing):
            positions[job.job_id] = position
            positions[compute_duplicate_key(job=job)] = position

        oldest: datetime.date = self.date - datetime.timedelta(days=self.days + 1)
        duplicates: int = 0
        too_old: int = 0
        excluded: int = 0
        outside_region: int = 0
        for job in collected:
            if job.posted_at < oldest:
                too_old += 1
                continue
            if is_excluded(job=job, exclude_companies=self.exclude_companies):
                excluded += 1
                continue
            if job.country is not None and job.country not in self.countries:
                outside_region += 1
                continue

            duplicate_key: str = compute_duplicate_key(job=job)
            is_seen: bool = job.job_id in self.earlier_keys or duplicate_key in self.earlier_keys
            holder_position: int | None = positions.get(job.job_id, positions.get(duplicate_key))
            position: int = len(jobs) if holder_position is None else holder_position
            positions[job.job_id] = position
            positions[duplicate_key] = position
            if holder_position is None:
                jobs.append(job.with_changes(changes={"seen_before": is_seen}))
                continue

            duplicates += 1
            holder: _job.Job = jobs[holder_position]
            if is_better_duplicate(candidate=job, holder=holder):
                is_holder_seen: bool = is_seen or holder.seen_before
                jobs[holder_position] = job.with_changes(changes={"seen_before": is_holder_seen})
        loguru.logger.info(f"{too_old=} {excluded=} {outside_region=} {duplicates=}")

        result: MergeResult = MergeResult(
            count=len(jobs),
            excluded=excluded,
            duplicates=duplicates,
            seen_before=sum(1 for job in jobs if job.seen_before),
            too_old=too_old,
            outside_region=outside_region,
        )
        out: MergeOutcome = MergeOutcome(jobs=jobs, result=result)
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def load_earlier_keys(*, paths: _paths.Paths) -> set[str]:
    """Docu"""
    out: set[str] = set()
    raw_paths: list[pathlib.Path] = [day_dir / "raw_jobs.json" for day_dir in paths.earlier_day_dirs()]
    for raw_path in raw_paths:
        if not raw_path.exists():
            continue
        for job in _job.load_jobs(path=raw_path):
            out.add(job.job_id)
            out.add(compute_duplicate_key(job=job))
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def load_source(*, path: pathlib.Path) -> list[_job.Job]:
    """Docu"""
    if not path.exists():
        loguru.logger.warning(f"source file missing, merged without it: {path}")
        return []
    out: list[_job.Job] = _job.load_jobs(path=path)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Merge and deduplicate the collected postings."
    )
    parser.add_argument("--days", type=int, default=1)
    args: argparse.Namespace = parser.parse_args()
    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    search_config: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())

    if not paths.ba_jobs().exists() and not paths.alert_jobs().exists():
        raise RuntimeError(f"neither ba_jobs.json nor alert_jobs.json exists in {paths.jobs_dir()}")
    collected: list[_job.Job] = load_source(path=paths.ba_jobs()) + load_source(path=paths.alert_jobs())
    existing: list[_job.Job] = load_source(path=paths.raw_jobs())
    merger: JobMerger = JobMerger(
        date=args.date,
        days=args.days,
        exclude_companies=search_config.filters.exclude_companies,
        earlier_keys=load_earlier_keys(paths=paths),
        countries=search_config.region.countries,
    )
    # ____________________________________________________________________________________________________

    outcome: MergeOutcome = merger.merge(existing=existing, collected=collected)
    _job.save_jobs(path=paths.raw_jobs(), jobs=outcome.jobs)
    _io.emit(model=outcome.result)
