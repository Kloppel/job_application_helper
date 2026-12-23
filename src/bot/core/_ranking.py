"""Docu"""

from __future__ import annotations

import argparse
import datetime
import difflib
import pathlib
import re
import shutil
import sys
import typing

import loguru

from bot.common import _config, _io, _naming, _paths, _vocabulary
from bot.model import _applied, _job, _ranking, _report

SIMILAR_ROLE_RATIO: float = 0.8


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SelectOutput(_vocabulary.BaseModel):
    """Docu"""

    ranking: _ranking.Ranking
    verify: _report.CheckReport


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_words(*, text: str) -> frozenset[str]:
    """Docu"""
    normalized: str = re.sub(r"[^a-z0-9]+", " ", _naming.compute_ascii(text=text).casefold())
    # Single characters are gender tags like "(m/w/d)" and carry no role.
    out: frozenset[str] = frozenset(word for word in normalized.split() if len(word) > 1)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_same_company(*, company_a: str, company_b: str) -> bool:
    """Docu"""
    words_a: frozenset[str] = frozenset(_naming.compute_company_words(company=company_a))
    words_b: frozenset[str] = frozenset(_naming.compute_company_words(company=company_b))
    if not words_a or not words_b:
        return False

    # "Acme" and "Acme GmbH" are the same company.
    out: bool = words_a <= words_b or words_b <= words_a
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_similar_role(*, title_a: str, title_b: str) -> bool:
    """Docu"""
    joined_a: str = " ".join(sorted(compute_words(text=title_a)))
    joined_b: str = " ".join(sorted(compute_words(text=title_b)))
    # ponytail: character ratio on sorted words; an embedding or the agent's judgement if it misfires.
    ratio: float = difflib.SequenceMatcher(None, joined_a, joined_b).ratio()
    out: bool = ratio >= SIMILAR_ROLE_RATIO
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_language_violation(
    *, requirements: list[_ranking.LanguageRequirement], languages: _config.LanguagesConfig
) -> _ranking.LanguageRequirement | None:
    """Docu"""
    for requirement in requirements:
        if not requirement.is_required:
            continue

        needed: _vocabulary.CefrLevel = requirement.level or languages.unlevelled_required
        owner_level: _vocabulary.CefrLevel | None = languages.owner.get(requirement.language)
        allowed: _vocabulary.CefrLevel = max(
            owner_level or languages.learnable_level, languages.learnable_level
        )
        if needed > allowed:
            return requirement
    return None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RankingRules(_vocabulary.BaseModel):
    """Docu"""

    search: _config.SearchConfig
    date: datetime.date
    jobs: dict[str, _job.Job]
    applied: list[_applied.AppliedEntry]
    earlier_suggestions: dict[str, datetime.date]
    earlier_jobs: list[_job.Job]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def configure_from_paths(*, paths: _paths.Paths) -> RankingRules:
        """Docu"""
        search: _config.SearchConfig = _config.SearchConfig.configure_from_toml(path=paths.search_toml())
        jobs: dict[str, _job.Job] = _job.load_jobs_by_id(path=paths.raw_jobs())

        applied: list[_applied.AppliedEntry] = []
        if paths.applied().exists():
            applied = _applied.load_applied(path=paths.applied())
        else:
            loguru.logger.warning(f"no application history: {paths.applied()}")

        earlier_suggestions: dict[str, datetime.date] = {}
        earlier_jobs: list[_job.Job] = []
        for ranking_path in paths.earlier_rankings():
            earlier: _ranking.Ranking = _ranking.Ranking.from_file(path=ranking_path)
            selected_ids: set[str] = {ranked_job.job_id for ranked_job in earlier.selected}
            for job_id in selected_ids:
                earlier_suggestions.setdefault(job_id, earlier.date)
            earlier_date: datetime.date = datetime.date.fromisoformat(ranking_path.parent.name)
            earlier_paths: _paths.Paths = paths.model_copy(update={"date": earlier_date})
            earlier_raw: pathlib.Path = earlier_paths.raw_jobs()
            if not earlier_raw.exists():
                continue
            for job in _job.load_jobs(path=earlier_raw):
                if job.job_id in selected_ids:
                    earlier_jobs.append(job)

        out: RankingRules = RankingRules(
            search=search,
            date=paths.date,
            jobs=jobs,
            applied=applied,
            earlier_suggestions=earlier_suggestions,
            earlier_jobs=earlier_jobs,
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def is_stale(self, *, job: _job.Job) -> bool:
        """Docu"""
        if job.listed_at is None:
            return False

        age_days: int = (self.date - job.listed_at).days
        out: bool = age_days > self.search.ranking.max_posting_age_days
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_applied(self, *, job: _job.Job) -> _applied.AppliedEntry | None:
        """Docu"""
        for entry in self.applied:
            if not entry.status.is_application():
                continue
            if entry.job_id == job.job_id:
                return entry
            if not is_same_company(company_a=entry.company, company_b=job.company):
                continue
            # An unknown position blocks every job at that company (AGENTS.md section 8).
            if entry.position.casefold().startswith("unknown"):
                return entry
            if is_similar_role(title_a=entry.position, title_b=job.title):
                return entry
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_earlier_suggestion(self, *, job: _job.Job) -> datetime.date | None:
        """Docu"""
        if job.job_id in self.earlier_suggestions:
            return self.earlier_suggestions[job.job_id]
        for earlier in self.earlier_jobs:
            if is_same_company(company_a=earlier.company, company_b=job.company) and is_similar_role(
                title_a=earlier.title, title_b=job.title
            ):
                return self.earlier_suggestions[earlier.job_id]
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def compute_region_group(self, *, job: _job.Job) -> str | None:
        """Docu"""
        # A job without a country fills no region slot; default_country would be a guess.
        if job.country is None:
            return None
        out: str = self.search.region.search_group(country=job.country)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_location_violation(self, *, scored_job: _ranking.ScoredJob) -> _ranking.Exclusion | None:
        """Docu"""
        job: _job.Job = self.jobs[scored_job.job_id]
        problem: str | None = self._search_location_problem(scored_job=scored_job, job=job)
        if problem is None:
            return None

        out: _ranking.Exclusion = _ranking.Exclusion(
            job_id=job.job_id, reason=_vocabulary.ExclusionReason.location, evidence=problem
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _search_location_problem(self, *, scored_job: _ranking.ScoredJob, job: _job.Job) -> str | None:
        """Docu"""
        if job.country not in self.search.region.countries:
            return f"country {job.country} is not in [region] countries"
        if scored_job.location_fit is None:
            return "no location_fit"
        if not job.has_quote(evidence=scored_job.location_fit.evidence):
            return (
                "location_fit quote is not in the job's location or description:"
                f" {scored_job.location_fit.evidence!r}"
            )
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_exclusion(
        self, *, scored_job: _ranking.ScoredJob, with_availability: bool
    ) -> _ranking.Exclusion | None:
        """Docu"""
        job: _job.Job = self.jobs[scored_job.job_id]
        violation: _ranking.LanguageRequirement | None = search_language_violation(
            requirements=scored_job.language_requirements, languages=self.search.languages
        )
        if violation is not None:
            return _ranking.Exclusion(
                job_id=job.job_id,
                reason=_vocabulary.ExclusionReason.language,
                evidence=f"{violation.language} {violation.level}: {violation.evidence}",
            )
        location_violation: _ranking.Exclusion | None = self.search_location_violation(scored_job=scored_job)
        if location_violation is not None:
            return location_violation

        applied_entry: _applied.AppliedEntry | None = self.search_applied(job=job)
        if applied_entry is not None:
            return _ranking.Exclusion(
                job_id=job.job_id,
                reason=_vocabulary.ExclusionReason.already_applied,
                evidence=f"{applied_entry.company}: {applied_entry.position}",
            )

        if not with_availability:
            return None
        if job.is_closed:
            return _ranking.Exclusion(
                job_id=job.job_id, reason=_vocabulary.ExclusionReason.closed, evidence="posting is closed"
            )
        if self.is_stale(job=job):
            return _ranking.Exclusion(
                job_id=job.job_id,
                reason=_vocabulary.ExclusionReason.stale,
                evidence=f"listed_at {job.listed_at}",
            )
        suggested_on: datetime.date | None = self.search_earlier_suggestion(job=job)
        if suggested_on is not None:
            return _ranking.Exclusion(
                job_id=job.job_id,
                reason=_vocabulary.ExclusionReason.already_suggested,
                evidence=f"in the selection of {suggested_on}",
            )
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def apply_selection_rule(self, *, candidates: list[_ranking.ScoredJob]) -> list[_ranking.RankedJob]:
        """Docu"""
        eligible: list[_ranking.ScoredJob] = [
            x for x in candidates if x.score >= self.search.ranking.min_score
        ]
        by_score: list[_ranking.ScoredJob] = sorted(eligible, key=lambda x: x.score, reverse=True)
        picks: list[_ranking.RankedJob] = []

        for scored_job in by_score[: self.search.ranking.top_n]:
            picks.append(_build_ranked(scored_job=scored_job, rank=len(picks) + 1, slot=_vocabulary.Slot.top))

        rnd_count: int = sum(1 for pick in picks if pick.is_rnd)
        need: int = max(self.search.ranking.min_rnd - rnd_count, 0)
        remaining_rnd: list[_ranking.ScoredJob] = [
            x for x in by_score[self.search.ranking.top_n :] if x.is_rnd
        ]
        for scored_job in remaining_rnd[:need]:
            picks.append(_build_ranked(scored_job=scored_job, rank=len(picks) + 1, slot=_vocabulary.Slot.rnd))

        for group_name in self.search.region.groups:
            picked_ids: set[str] = {pick.job_id for pick in picks}
            if any(pick.region_group == group_name for pick in picks):
                continue
            candidates: list[_ranking.ScoredJob] = [
                x for x in by_score if x.region_group == group_name and x.job_id not in picked_ids
            ]
            if candidates:
                picks.append(
                    _build_ranked(scored_job=candidates[0], rank=len(picks) + 1, slot=_vocabulary.Slot.region)
                )
        return picks

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_reserve(
        self, *, candidates: list[_ranking.ScoredJob], selected: list[_ranking.RankedJob]
    ) -> list[_ranking.ScoredJob]:
        """Docu"""
        rules: _config.RankingConfig = self.search.ranking
        selected_ids: set[str] = {ranked_job.job_id for ranked_job in selected}
        rest: list[_ranking.ScoredJob] = sorted(
            [x for x in candidates if x.job_id not in selected_ids and x.score >= rules.min_score],
            key=lambda x: x.score,
            reverse=True,
        )
        picks: list[_ranking.ScoredJob] = rest[: rules.reserve_n]
        rnd_jobs: list[_ranking.ScoredJob] = [x for x in rest if x.is_rnd]
        picks.extend(rnd_jobs[: rules.min_rnd])
        for group_name in self.search.region.groups:
            group_jobs: list[_ranking.ScoredJob] = [x for x in rest if x.region_group == group_name]
            picks.extend(group_jobs[:1])

        unique: dict[str, _ranking.ScoredJob] = {x.job_id: x for x in picks}
        out: list[_ranking.ScoredJob] = sorted(unique.values(), key=lambda x: x.score, reverse=True)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_shortfall_warnings(self, *, selected: list[_ranking.RankedJob]) -> list[str]:
        """Docu"""
        rules: _config.RankingConfig = self.search.ranking
        out: list[str] = []
        top_count: int = sum(1 for x in selected if x.slot == _vocabulary.Slot.top)
        if top_count < rules.top_n:
            out.append(
                f"only {top_count} valid postings with score >= {rules.min_score} (top_n {rules.top_n})"
            )
        rnd_count: int = sum(1 for x in selected if x.is_rnd)
        if rnd_count < rules.min_rnd:
            out.append(
                f"only {rnd_count} R&D roles with score >= {rules.min_score} (min_rnd {rules.min_rnd})"
            )
        for group_name in self.search.region.groups:
            if not any(x.region_group == group_name for x in selected):
                out.append(f"region group {group_name} has no valid posting with score >= {rules.min_score}")
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_ranking(
        self, *, agent_ranking: _ranking.AgentRanking, kept: list[_ranking.Exclusion], with_availability: bool
    ) -> _ranking.Ranking:
        """Docu"""
        excluded: list[_ranking.Exclusion] = [*agent_ranking.excluded, *kept]
        excluded_ids: set[str] = {exclusion.job_id for exclusion in excluded}
        warnings: list[str] = []
        candidates: list[_ranking.ScoredJob] = []
        seen_ids: set[str] = set()

        for scored_job in [*agent_ranking.top, *agent_ranking.reserve]:
            if scored_job.job_id in excluded_ids or scored_job.job_id in seen_ids:
                continue
            seen_ids.add(scored_job.job_id)
            if scored_job.job_id not in self.jobs:
                warnings.append(f"agent ranked a job_id that is not in raw_jobs.json: {scored_job.job_id}")
                continue
            exclusion: _ranking.Exclusion | None = self.search_exclusion(
                scored_job=scored_job, with_availability=with_availability
            )
            if exclusion is not None:
                loguru.logger.info(f"excluded {exclusion.job_id}: {exclusion.reason} ({exclusion.evidence})")
                excluded.append(exclusion)
                continue
            region_group: str | None = self.compute_region_group(job=self.jobs[scored_job.job_id])
            candidates.append(scored_job.model_copy(update={"region_group": region_group}))

        selected: list[_ranking.RankedJob] = self.apply_selection_rule(candidates=candidates)
        reserve: list[_ranking.ScoredJob] = self.build_reserve(candidates=candidates, selected=selected)
        warnings.extend(self.build_shortfall_warnings(selected=selected))

        out: _ranking.Ranking = _ranking.Ranking(
            date=self.date, selected=selected, reserve=reserve, excluded=excluded, warnings=warnings
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def apply_drop(
        self, *, ranking: _ranking.Ranking, job_id: str, reason: _vocabulary.ExclusionReason
    ) -> _ranking.Ranking:
        """Docu"""
        dropped: _ranking.RankedJob | None = next((x for x in ranking.selected if x.job_id == job_id), None)
        if dropped is None:
            raise ValueError(f"job is not selected: {job_id=} {ranking.date=}")

        kept: list[_ranking.RankedJob] = [x for x in ranking.selected if x.job_id != job_id]
        exclusion: _ranking.Exclusion = _ranking.Exclusion(
            job_id=job_id,
            reason=reason,
            evidence=f"dropped from rank {dropped.rank} by select-ranking --drop",
        )
        warnings: list[str] = list(ranking.warnings)
        reserve: list[_ranking.ScoredJob] = list(ranking.reserve)
        promoted: _ranking.ScoredJob | None = _search_promotion(dropped=dropped, reserve=ranking.reserve)
        if promoted is None:
            # Ranks stay 1..N; the ranks after the dropped one are not written yet (writes go in rank order).
            warnings.append(f"no reserve job replaces {job_id} ({dropped.slot}); later ranks moved up by one")
            kept = [x if x.rank < dropped.rank else x.model_copy(update={"rank": x.rank - 1}) for x in kept]
        else:
            # The promoted job takes the freed rank; the other ranks (and their written letters) stay.
            kept.append(_build_ranked(scored_job=promoted, rank=dropped.rank, slot=dropped.slot))
            reserve = [x for x in ranking.reserve if x.job_id != promoted.job_id]
            loguru.logger.info(
                f"dropped {job_id} ({reason}), promoted {promoted.job_id} to rank {dropped.rank}"
            )

        out: _ranking.Ranking = _ranking.Ranking(
            date=ranking.date,
            selected=sorted(kept, key=lambda x: x.rank),
            reserve=reserve,
            excluded=[*ranking.excluded, exclusion],
            warnings=warnings,
        )
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def verify(self, *, ranking: _ranking.Ranking) -> _report.CheckReport:
        """Docu"""
        errors: list[str] = self._check_selection_rule(ranking=ranking)
        for ranked_job in ranking.selected:
            errors.extend(self._check_selected_job(ranked_job=ranked_job))
        for scored_job in ranking.reserve:
            errors.extend(self._check_reserve_job(scored_job=scored_job))

        out: _report.CheckReport = _report.CheckReport(errors=errors, warnings=list(ranking.warnings))
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_selection_rule(self, *, ranking: _ranking.Ranking) -> list[str]:
        """Docu"""
        rules: _config.RankingConfig = self.search.ranking
        errors: list[str] = []
        selected_ids: list[str] = [x.job_id for x in ranking.selected]
        if len(selected_ids) != len(set(selected_ids)):
            errors.append(f"duplicate job_ids in the selection: {selected_ids}")
        ranks: list[int] = sorted(x.rank for x in ranking.selected)
        if ranks != list(range(1, len(ranks) + 1)):
            errors.append(f"ranks are not 1..N: {ranks}")

        max_entries: int = rules.top_n + rules.min_rnd + len(self.search.region.groups)
        if len(ranking.selected) > max_entries:
            errors.append(f"{len(ranking.selected)} entries, at most {max_entries} allowed")

        top_scores: list[int] = [x.score for x in ranking.selected if x.slot == _vocabulary.Slot.top]
        best_reserve: int = max((x.score for x in ranking.reserve), default=-1)
        if len(top_scores) > rules.top_n:
            errors.append(f"{len(top_scores)} top slots, at most {rules.top_n}")
        if len(top_scores) < rules.top_n and ranking.reserve:
            errors.append(f"only {len(top_scores)} top slots, but the reserve is not empty")
        if top_scores and best_reserve > min(top_scores):
            errors.append(
                f"a reserve job scores {best_reserve}, above the weakest top job ({min(top_scores)})"
            )

        rnd_count: int = sum(1 for x in ranking.selected if x.is_rnd)
        if rnd_count < rules.min_rnd and any(x.is_rnd for x in ranking.reserve):
            errors.append(f"only {rnd_count} R&D roles, but the reserve has R&D roles")

        for group_name in self.search.region.groups:
            is_missing: bool = not any(x.region_group == group_name for x in ranking.selected)
            if is_missing and any(x.region_group == group_name for x in ranking.reserve):
                errors.append(f"region group {group_name} has no entry, but the reserve has one")
        return errors

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_selected_job(self, *, ranked_job: _ranking.RankedJob) -> list[str]:
        """Docu"""
        label: str = f"rank {ranked_job.rank} ({ranked_job.job_id})"
        job: _job.Job | None = self.jobs.get(ranked_job.job_id)
        if job is None:
            return [f"{label}: job_id is not in raw_jobs.json"]

        errors: list[str] = []
        if not ranked_job.reasoning.strip():
            errors.append(f"{label}: reasoning is empty")
        min_score: int = self.search.ranking.min_score
        if ranked_job.score < min_score:
            errors.append(f"{label}: score {ranked_job.score} below min_score {min_score}")
        exclusion: _ranking.Exclusion | None = self.search_exclusion(
            scored_job=ranked_job, with_availability=True
        )
        if exclusion is not None:
            # An excluded job goes anyway; a country outside [region] has no group to compare.
            errors.append(f"{label}: {exclusion.reason} ({exclusion.evidence})")
            return errors
        region_group: str | None = self.compute_region_group(job=job)
        if ranked_job.region_group != region_group:
            errors.append(
                f"{label}: region group {ranked_job.region_group}, but the job's country is in {region_group}"
            )
        return errors

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_reserve_job(self, *, scored_job: _ranking.ScoredJob) -> list[str]:
        """Docu"""
        label: str = f"reserve {scored_job.job_id}"
        if scored_job.job_id not in self.jobs:
            return [f"{label}: job_id is not in raw_jobs.json"]

        exclusion: _ranking.Exclusion | None = self.search_location_violation(scored_job=scored_job)
        if exclusion is None:
            return []
        return [f"{label}: {exclusion.reason} ({exclusion.evidence})"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_ranked(*, scored_job: _ranking.ScoredJob, rank: int, slot: _vocabulary.Slot) -> _ranking.RankedJob:
    """Docu"""
    out: _ranking.RankedJob = _ranking.RankedJob.model_validate(
        {**scored_job.model_dump(), "rank": rank, "slot": slot}
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _search_promotion(
    *, dropped: _ranking.RankedJob, reserve: list[_ranking.ScoredJob]
) -> _ranking.ScoredJob | None:
    """Docu"""
    by_score: list[_ranking.ScoredJob] = sorted(reserve, key=lambda x: x.score, reverse=True)
    match dropped.slot:
        case _vocabulary.Slot.top:
            fitting: list[_ranking.ScoredJob] = by_score
        case _vocabulary.Slot.rnd:
            fitting = [x for x in by_score if x.is_rnd]
        case _vocabulary.Slot.region:
            fitting = [x for x in by_score if x.region_group == dropped.region_group]
        case _ as unreachable:  # pragma: no cover
            typing.assert_never(unreachable)
    out: _ranking.ScoredJob | None = fitting[0] if fitting else None
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def move_application_folder(*, paths: _paths.Paths, job: _job.Job) -> None:
    """Docu"""
    folder_name: str = _naming.build_folder_name(company=job.company, position=job.title)
    folder: pathlib.Path = paths.applications_dir() / folder_name
    if not folder.exists():
        return

    target: pathlib.Path = paths.withdrawn_dir() / folder_name
    if target.exists():
        raise RuntimeError(f"withdrawn folder exists already: {target}")
    paths.withdrawn_dir().mkdir(parents=True, exist_ok=True)
    shutil.move(folder, target)
    loguru.logger.info(f"moved {folder} to {target}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def write_ranking(*, paths: _paths.Paths, ranking: _ranking.Ranking) -> None:
    """Docu"""
    if paths.ranking().exists():
        shutil.copyfile(paths.ranking(), paths.ranking().with_name("ranking.prev.json"))
    _io.write_text_atomic(path=paths.ranking(), text=ranking.model_dump_json(indent=2))


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def select_main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Apply the selection rule to the ranking."
    )
    parser.add_argument("--drop-unavailable", action="store_true")
    parser.add_argument("--drop")
    parser.add_argument(
        "--reason", type=_vocabulary.ExclusionReason, default=_vocabulary.ExclusionReason.closed
    )
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    rules: RankingRules = RankingRules.configure_from_paths(paths=paths)
    if args.drop:
        current: _ranking.Ranking = _ranking.Ranking.from_file(path=paths.ranking())
        ranking: _ranking.Ranking = rules.apply_drop(ranking=current, job_id=args.drop, reason=args.reason)
        move_application_folder(paths=paths, job=rules.jobs[args.drop])
    else:
        agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking.model_validate_json(
            paths.ranking_agent().read_bytes()
        )
        # Exclusions of an earlier select (e.g. --drop letter_failed) stay valid for the day.
        kept: list[_ranking.Exclusion] = []
        if paths.ranking().exists():
            kept = _ranking.Ranking.from_file(path=paths.ranking()).excluded
        ranking = rules.build_ranking(
            agent_ranking=agent_ranking, kept=kept, with_availability=args.drop_unavailable
        )

    write_ranking(paths=paths, ranking=ranking)
    report: _report.CheckReport = rules.verify(ranking=ranking)
    _io.emit(model=SelectOutput(ranking=ranking, verify=report))
    sys.exit(report.compute_exit_code())


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    parser: argparse.ArgumentParser = _io.create_parser(description="Verify ranking.json.")
    args: argparse.Namespace = parser.parse_args()
    _io.configure_logger()

    paths: _paths.Paths = _paths.Paths(root=args.root, date=args.date)
    rules: RankingRules = RankingRules.configure_from_paths(paths=paths)
    report: _report.CheckReport = rules.verify(ranking=_ranking.Ranking.from_file(path=paths.ranking()))
    _io.emit(model=report)
    sys.exit(report.compute_exit_code())
