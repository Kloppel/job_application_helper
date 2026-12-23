"""Docu"""

import datetime
import pathlib
import typing

import pydantic
import pytest

from bot.common import _config, _paths, _vocabulary
from bot.core import _ranking as ranking_core
from bot.model import _applied, _job, _ranking, _report

RUN_DATE: datetime.date = datetime.date(2026, 12, 7)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_search() -> _config.SearchConfig:
    """Docu"""
    out: _config.SearchConfig = _config.SearchConfig.model_validate(
        {
            "region": {
                "countries": ["DE", "SE"],
                "default_country": "DE",
                "groups": {"DACH": ["DE"], "Nordics": ["SE"]},
            },
            "location": {"place": "Berlin", "radius_km": 50},
            "arbeitsagentur": {
                "queries": ["Data Scientist"],
                "page_size": 100,
                "max_pages": 5,
                "max_details_per_run": 300,
                "request_delay_s": 0.5,
            },
            "linkedin_alerts": {
                "sender": "jobalerts-noreply@linkedin.com",
                "lookback_hours": 26,
            },
            "enrich": {"max_jobs": 15, "max_jobs_multi_day": 30},
            "company_enrich": {
                "min_description": 200,
                "title_match": 0.5,
                "delay_s": {"min_s": 3.0, "max_s": 8.0},
                "linkedin_fallback": True,
                "job_boards": [],
            },
            "languages": {
                "owner": {"de": "C2", "en": "C2", "sv": "A2"},
                "learnable_level": "B1",
                "unlevelled_required": "C1",
            },
            "ranking": {
                "top_n": 2,
                "min_score": 60,
                "min_rnd": 1,
                "reserve_n": 1,
                "max_posting_age_days": 14,
                "max_replacements": 3,
            },
            "filters": {"exclude_companies": []},
        }
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
BERLIN_FIT: _ranking.LocationFit = _ranking.LocationFit(
    kind=_vocabulary.LocationFitKind.in_area, evidence="Berlin"
)


def _build_scored(
    *,
    job_id: str,
    score: int,
    is_rnd: bool = False,
    region_group: str = "DACH",
    location_fit: _ranking.LocationFit | None = BERLIN_FIT,
) -> _ranking.ScoredJob:
    """Docu"""
    scored_job: _ranking.ScoredJob = _ranking.ScoredJob(
        job_id=job_id,
        score=score,
        is_rnd=is_rnd,
        region_group=region_group,
        letter_language=_vocabulary.LetterLanguage.en,
        language_requirements=[],
        reasoning="Fits the profile.",
        matching_points=["Python"],
        gaps=[],
        location_fit=location_fit,
    )
    if location_fit is None:
        return scored_job

    out: _ranking.AgentScoredJob = _ranking.AgentScoredJob.model_validate(scored_job.model_dump())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_rules(
    *,
    jobs: list[_job.Job],
    applied: list[_applied.AppliedEntry] | None = None,
    earlier_suggestions: dict[str, datetime.date] | None = None,
) -> ranking_core.RankingRules:
    """Docu"""
    out: ranking_core.RankingRules = ranking_core.RankingRules(
        search=_build_search(),
        date=RUN_DATE,
        jobs={job.job_id: job for job in jobs},
        applied=applied or [],
        earlier_suggestions=earlier_suggestions or {},
        earlier_jobs=[],
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _describe(*, ranked_jobs: list[_ranking.RankedJob]) -> list[str]:
    """Docu"""
    out: list[str] = [f"{x.job_id} {x.rank} {x.slot}" for x in ranked_jobs]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SelectionCase(typing.NamedTuple):
    """Docu"""

    candidates: list[_ranking.ScoredJob]
    expected: list[str]


selection_cases: list[SelectionCase] = [
    SelectionCase(
        candidates=[
            _build_scored(job_id="li:a", score=90),
            _build_scored(job_id="li:b", score=80),
            _build_scored(job_id="li:c", score=70, is_rnd=True),
            _build_scored(job_id="li:d", score=60, region_group="Nordics"),
            _build_scored(job_id="li:e", score=50, is_rnd=True),
        ],
        expected=["li:a 1 top", "li:b 2 top", "li:c 3 rnd", "li:d 4 region"],
    ),
    SelectionCase(
        candidates=[
            _build_scored(job_id="li:a", score=90, is_rnd=True),
            _build_scored(job_id="li:b", score=80, region_group="Nordics"),
            _build_scored(job_id="li:c", score=70, is_rnd=True),
        ],
        expected=["li:a 1 top", "li:b 2 top"],
    ),
]


@pytest.mark.parametrize("case", selection_cases)
def test_selection_rule_adds_rnd_and_missing_region_only_when_top_lacks_them(case: SelectionCase) -> None:
    """Docu"""
    rules: ranking_core.RankingRules = _build_rules(jobs=[])

    selected: list[_ranking.RankedJob] = rules.apply_selection_rule(candidates=case.candidates)
    assert _describe(ranked_jobs=selected) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_drop_unavailable_excludes_closed_stale_and_suggested_and_promotes_reserve(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:closed", country="DE", is_closed=True),
        job_factory(job_id="li:stale", listed_at="2026-11-22", country="DE"),
        job_factory(job_id="li:fresh", listed_at="2026-11-23", country="DE"),
        job_factory(job_id="li:suggested", country="DE"),
        job_factory(job_id="li:reserve", country="DE"),
    ]
    assert (RUN_DATE - datetime.date(2026, 11, 22)).days == 15
    agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking(
        top=[
            _build_scored(job_id="li:closed", score=95),
            _build_scored(job_id="li:stale", score=90),
            _build_scored(job_id="li:fresh", score=85),
            _build_scored(job_id="li:suggested", score=80),
        ],
        reserve=[_build_scored(job_id="li:reserve", score=65)],
        excluded=[],
    )
    rules: ranking_core.RankingRules = _build_rules(
        jobs=jobs, earlier_suggestions={"li:suggested": datetime.date(2026, 12, 5)}
    )

    ranking: _ranking.Ranking = rules.build_ranking(
        agent_ranking=agent_ranking, kept=[], with_availability=True
    )
    assert _describe(ranked_jobs=ranking.selected) == ["li:fresh 1 top", "li:reserve 2 top"]
    assert [f"{x.job_id} {x.reason}: {x.evidence}" for x in ranking.excluded] == [
        "li:closed closed: posting is closed",
        "li:stale stale: listed_at 2026-11-22",
        "li:suggested already_suggested: in the selection of 2026-12-05",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_select_without_availability_keeps_closed_job(
    job_factory: typing.Callable[..., _job.Job], ranked_job_factory: typing.Callable[..., _ranking.RankedJob]
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [job_factory(job_id="li:closed", country="DE", is_closed=True)]
    agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking(
        top=[_build_scored(job_id="li:closed", score=95)], reserve=[], excluded=[]
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)

    ranking: _ranking.Ranking = rules.build_ranking(
        agent_ranking=agent_ranking, kept=[], with_availability=False
    )
    assert _describe(ranked_jobs=ranking.selected) == ["li:closed 1 top"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def _build_dropping_ranking(
    *, ranked_job_factory: typing.Callable[..., _ranking.RankedJob]
) -> _ranking.Ranking:
    """Docu"""
    out: _ranking.Ranking = _ranking.Ranking(
        date=RUN_DATE,
        selected=[
            ranked_job_factory(job_id="li:a", score=90, rank=1, slot="top"),
            ranked_job_factory(job_id="li:b", score=80, rank=2, slot="top"),
            ranked_job_factory(job_id="li:c", score=65, is_rnd=True, rank=3, slot="rnd"),
        ],
        reserve=[
            _ranking.ScoredJob.model_validate(_build_scored(job_id="li:e", score=70).model_dump()),
            _ranking.ScoredJob.model_validate(
                _build_scored(job_id="li:f", score=61, is_rnd=True).model_dump()
            ),
        ],
        excluded=[],
        warnings=[],
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_drop_rnd_job_promotes_best_rnd_reserve_into_the_freed_rank(
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
) -> None:
    """Docu"""
    rules: ranking_core.RankingRules = _build_rules(jobs=[])

    ranking: _ranking.Ranking = rules.apply_drop(
        ranking=_build_dropping_ranking(ranked_job_factory=ranked_job_factory),
        job_id="li:c",
        reason=_vocabulary.ExclusionReason.letter_failed,
    )
    assert _describe(ranked_jobs=ranking.selected) == ["li:a 1 top", "li:b 2 top", "li:f 3 rnd"]
    assert [x.job_id for x in ranking.reserve] == ["li:e"]
    assert [f"{x.job_id} {x.reason}" for x in ranking.excluded] == ["li:c letter_failed"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_drop_top_job_promotes_best_reserve_into_the_freed_rank(
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
) -> None:
    """Docu"""
    rules: ranking_core.RankingRules = _build_rules(jobs=[])

    ranking: _ranking.Ranking = rules.apply_drop(
        ranking=_build_dropping_ranking(ranked_job_factory=ranked_job_factory),
        job_id="li:a",
        reason=_vocabulary.ExclusionReason.closed,
    )
    assert _describe(ranked_jobs=ranking.selected) == ["li:e 1 top", "li:b 2 top", "li:c 3 rnd"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_drop_moves_application_folder_to_withdrawn(
    tmp_path: pathlib.Path, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=RUN_DATE)
    folder: pathlib.Path = tmp_path / "applications" / "2026-12-07" / "Acme_Data_Scientist"
    folder.mkdir(parents=True)
    (folder / "job_posting.json").write_text("{}")

    ranking_core.move_application_folder(paths=paths, job=job_factory(job_id="li:a", country="DE"))
    assert not folder.exists()
    assert (
        tmp_path / "applications" / "2026-12-07" / "_withdrawn" / "Acme_Data_Scientist" / "job_posting.json"
    ).exists()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LanguageCase(typing.NamedTuple):
    """Docu"""

    language: str
    level: _vocabulary.CefrLevel | None
    is_required: bool
    expected: bool


language_cases: list[LanguageCase] = [
    LanguageCase(language="sv", level=_vocabulary.CefrLevel.B1, is_required=True, expected=False),
    LanguageCase(language="sv", level=_vocabulary.CefrLevel.B2, is_required=True, expected=True),
    LanguageCase(language="sv", level=None, is_required=True, expected=True),
    LanguageCase(language="de", level=None, is_required=True, expected=False),
    LanguageCase(language="fr", level=_vocabulary.CefrLevel.B1, is_required=True, expected=False),
    LanguageCase(language="fr", level=_vocabulary.CefrLevel.C2, is_required=False, expected=False),
]


@pytest.mark.parametrize("case", language_cases)
def test_language_rule_allows_up_to_max_of_owner_level_and_b1(case: LanguageCase) -> None:
    """Docu"""
    requirement: _ranking.LanguageRequirement = _ranking.LanguageRequirement(
        language=case.language, level=case.level, is_required=case.is_required, evidence="quote"
    )

    violation: _ranking.LanguageRequirement | None = ranking_core.search_language_violation(
        requirements=[requirement], languages=_build_search().languages
    )
    assert (violation is not None) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AppliedCase(typing.NamedTuple):
    """Docu"""

    entry_company: str
    entry_position: str
    entry_status: _vocabulary.AppliedStatus
    job_company: str
    job_title: str
    expected: bool


applied_cases: list[AppliedCase] = [
    AppliedCase(
        entry_company="Acme GmbH",
        entry_position="Data Scientist (m/w/d)",
        entry_status=_vocabulary.AppliedStatus.applied,
        job_company="Acme",
        job_title="Data Scientist",
        expected=True,
    ),
    AppliedCase(
        entry_company="Acme",
        entry_position="unknown (Screenshots/acme.png)",
        entry_status=_vocabulary.AppliedStatus.applied,
        job_company="Acme GmbH",
        job_title="Chemist",
        expected=True,
    ),
    AppliedCase(
        entry_company="Acme",
        entry_position="Chemist",
        entry_status=_vocabulary.AppliedStatus.applied,
        job_company="Acme",
        job_title="Data Scientist",
        expected=False,
    ),
    AppliedCase(
        entry_company="Other AG",
        entry_position="Data Scientist",
        entry_status=_vocabulary.AppliedStatus.applied,
        job_company="Acme",
        job_title="Data Scientist",
        expected=False,
    ),
    AppliedCase(
        entry_company="Acme",
        entry_position="Data Scientist",
        entry_status=_vocabulary.AppliedStatus.unclear,
        job_company="Acme",
        job_title="Data Scientist",
        expected=True,
    ),
    AppliedCase(
        entry_company="Acme",
        entry_position="Talent network registration",
        entry_status=_vocabulary.AppliedStatus.talent_network,
        job_company="Acme",
        job_title="Data Scientist",
        expected=False,
    ),
    AppliedCase(
        entry_company="Acme",
        entry_position="unknown (Screenshots/acme.png)",
        entry_status=_vocabulary.AppliedStatus.talent_network,
        job_company="Acme",
        job_title="Data Scientist",
        expected=False,
    ),
]


@pytest.mark.parametrize("case", applied_cases)
def test_applied_matches_same_company_and_similar_role_of_an_application(
    case: AppliedCase, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    entry: _applied.AppliedEntry = _applied.AppliedEntry(
        company=case.entry_company, position=case.entry_position, status=case.entry_status
    )
    job: _job.Job = job_factory(job_id="li:a", company=case.job_company, title=case.job_title, country="DE")
    rules: ranking_core.RankingRules = _build_rules(jobs=[job], applied=[entry])

    assert (rules.search_applied(job=job) is not None) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_verify_flags_closed_job_and_missing_rnd(
    job_factory: typing.Callable[..., _job.Job], ranked_job_factory: typing.Callable[..., _ranking.RankedJob]
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:a", country="DE", is_closed=True),
        job_factory(job_id="li:b", country="DE"),
        job_factory(job_id="li:f", country="DE"),
    ]
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)
    ranking: _ranking.Ranking = _ranking.Ranking(
        date=RUN_DATE,
        selected=[
            ranked_job_factory(job_id="li:a", score=90, rank=1, slot="top"),
            ranked_job_factory(job_id="li:b", score=80, rank=2, slot="top"),
        ],
        reserve=[_build_scored(job_id="li:f", score=61, is_rnd=True)],
        excluded=[],
        warnings=[],
    )

    report: _report.CheckReport = rules.verify(ranking=ranking)
    assert report.errors == [
        "only 0 R&D roles, but the reserve has R&D roles",
        "rank 1 (li:a): closed (posting is closed)",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MinScoreCase(typing.NamedTuple):
    """Docu"""

    score: int
    expected: list[str]


min_score_cases: list[MinScoreCase] = [
    MinScoreCase(score=59, expected=["li:a 1 top"]),
    MinScoreCase(score=60, expected=["li:a 1 top", "li:b 2 top"]),
    MinScoreCase(score=61, expected=["li:a 1 top", "li:b 2 top"]),
]


@pytest.mark.parametrize("case", min_score_cases)
def test_selection_rule_takes_only_jobs_at_or_above_min_score(case: MinScoreCase) -> None:
    """Docu"""
    candidates: list[_ranking.ScoredJob] = [
        _build_scored(job_id="li:a", score=90, is_rnd=True),
        _build_scored(job_id="li:b", score=case.score, region_group="Nordics"),
    ]
    rules: ranking_core.RankingRules = _build_rules(jobs=[])
    assert rules.search.ranking.min_score == 60

    selected: list[_ranking.RankedJob] = rules.apply_selection_rule(candidates=candidates)
    assert _describe(ranked_jobs=selected) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_min_score_leaves_rnd_and_region_slots_empty_and_warns(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:a", country="DE"),
        job_factory(job_id="li:rnd", country="DE"),
        job_factory(job_id="li:se", country="SE"),
    ]
    agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking(
        top=[_build_scored(job_id="li:a", score=90), _build_scored(job_id="li:rnd", score=59, is_rnd=True)],
        reserve=[_build_scored(job_id="li:se", score=58, region_group="Nordics")],
        excluded=[],
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)

    ranking: _ranking.Ranking = rules.build_ranking(
        agent_ranking=agent_ranking, kept=[], with_availability=True
    )
    assert _describe(ranked_jobs=ranking.selected) == ["li:a 1 top"]
    assert ranking.reserve == []
    assert ranking.warnings == [
        "only 1 valid postings with score >= 60 (top_n 2)",
        "only 0 R&D roles with score >= 60 (min_rnd 1)",
        "region group Nordics has no valid posting with score >= 60",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_reserve_keeps_reserve_n_plus_next_rnd_and_next_job_per_region_group(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:a", country="DE"),
        job_factory(job_id="li:b", country="DE"),
        job_factory(job_id="li:rnd1", country="DE"),
        job_factory(job_id="li:se1", country="SE"),
        job_factory(job_id="li:c", country="DE"),
        job_factory(job_id="li:d", country="DE"),
        job_factory(job_id="li:rnd2", country="DE"),
        job_factory(job_id="li:se2", country="SE"),
        job_factory(job_id="li:weak", country="DE"),
    ]
    agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking(
        top=[_build_scored(job_id="li:a", score=90), _build_scored(job_id="li:b", score=80)],
        reserve=[
            _build_scored(job_id="li:c", score=75),
            _build_scored(job_id="li:d", score=72),
            _build_scored(job_id="li:rnd1", score=70, is_rnd=True),
            _build_scored(job_id="li:se1", score=68),
            _build_scored(job_id="li:rnd2", score=64, is_rnd=True),
            _build_scored(job_id="li:se2", score=62),
            _build_scored(job_id="li:weak", score=59, is_rnd=True),
        ],
        excluded=[],
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)
    assert rules.search.ranking.reserve_n == 1

    ranking: _ranking.Ranking = rules.build_ranking(
        agent_ranking=agent_ranking, kept=[], with_availability=True
    )
    assert _describe(ranked_jobs=ranking.selected) == [
        "li:a 1 top",
        "li:b 2 top",
        "li:rnd1 3 rnd",
        "li:se1 4 region",
    ]
    assert [x.job_id for x in ranking.reserve] == ["li:c", "li:rnd2", "li:se2"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_region_group_comes_from_the_job_country_not_from_the_agent(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:a", country="DE"),
        job_factory(job_id="li:b", country="DE"),
        job_factory(job_id="li:rnd", country="DE"),
        job_factory(job_id="li:se", country="SE"),
    ]
    agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking(
        top=[
            _build_scored(job_id="li:a", score=90, region_group="Nordics"),
            _build_scored(job_id="li:b", score=80),
        ],
        reserve=[
            _build_scored(job_id="li:rnd", score=70, is_rnd=True),
            _build_scored(job_id="li:se", score=65, region_group="DACH"),
        ],
        excluded=[],
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)

    ranking: _ranking.Ranking = rules.build_ranking(
        agent_ranking=agent_ranking, kept=[], with_availability=True
    )
    assert [f"{x.job_id} {x.slot} {x.region_group}" for x in ranking.selected] == [
        "li:a top DACH",
        "li:b top DACH",
        "li:rnd rnd DACH",
        "li:se region Nordics",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_drop_without_reserve_moves_later_ranks_up(
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
) -> None:
    """Docu"""
    ranking: _ranking.Ranking = _build_dropping_ranking(ranked_job_factory=ranked_job_factory).model_copy(
        update={"reserve": []}
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=[])

    dropped: _ranking.Ranking = rules.apply_drop(
        ranking=ranking, job_id="li:a", reason=_vocabulary.ExclusionReason.closed
    )
    assert _describe(ranked_jobs=dropped.selected) == ["li:b 1 top", "li:c 2 rnd"]
    assert dropped.warnings == ["no reserve job replaces li:a (top); later ranks moved up by one"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_verify_flags_rank_gap_low_score_wrong_region_and_earlier_suggestion(
    job_factory: typing.Callable[..., _job.Job], ranked_job_factory: typing.Callable[..., _ranking.RankedJob]
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:a", country="DE"),
        job_factory(job_id="li:b", country="SE"),
    ]
    rules: ranking_core.RankingRules = _build_rules(
        jobs=jobs, earlier_suggestions={"li:a": datetime.date(2026, 12, 5)}
    )
    ranking: _ranking.Ranking = _ranking.Ranking(
        date=RUN_DATE,
        selected=[
            ranked_job_factory(job_id="li:a", score=90, rank=1, slot="top"),
            ranked_job_factory(job_id="li:b", score=59, rank=3, slot="top"),
        ],
        reserve=[],
        excluded=[],
        warnings=[],
    )

    report: _report.CheckReport = rules.verify(ranking=ranking)
    assert report.errors == [
        "ranks are not 1..N: [1, 3]",
        "rank 1 (li:a): already_suggested (in the selection of 2026-12-05)",
        "rank 3 (li:b): score 59 below min_score 60",
        "rank 3 (li:b): region group DACH, but the job's country is in Nordics",
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_write_ranking_backs_up_the_previous_file(
    tmp_path: pathlib.Path, ranked_job_factory: typing.Callable[..., _ranking.RankedJob]
) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=RUN_DATE)
    paths.jobs_dir().mkdir(parents=True)
    paths.ranking().write_text("previous")

    ranking_core.write_ranking(
        paths=paths, ranking=_build_dropping_ranking(ranked_job_factory=ranked_job_factory)
    )
    assert (paths.jobs_dir() / "ranking.prev.json").read_text() == "previous"
    assert _ranking.Ranking.from_file(path=paths.ranking()) == _build_dropping_ranking(
        ranked_job_factory=ranked_job_factory
    )


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
SEARCH_TOML: str = """
[region]
countries = ["DE"]
default_country = "DE"

[region.groups]
DACH = ["DE"]

[location]
place = "Berlin"
radius_km = 50

[arbeitsagentur]
queries = ["Data Scientist"]
page_size = 100
max_pages = 5
max_details_per_run = 300
request_delay_s = 0.5

[linkedin_alerts]
sender = "jobalerts-noreply@linkedin.com"
lookback_hours = 26

[enrich]
max_jobs = 15
max_jobs_multi_day = 30

[company_enrich]
min_description = 200
title_match = 0.5
delay_s = { min_s = 3, max_s = 8 }
linkedin_fallback = true
job_boards = []

[languages]
owner = { de = "C2", en = "C2" }
learnable_level = "B1"
unlevelled_required = "C1"

[ranking]
top_n = 10
min_score = 60
min_rnd = 2
reserve_n = 6
max_posting_age_days = 14
max_replacements = 3

[filters]
exclude_companies = []
"""


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_configure_from_paths_reads_the_selection_of_an_earlier_day(
    tmp_path: pathlib.Path,
    job_factory: typing.Callable[..., _job.Job],
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=RUN_DATE)
    paths.search_toml().parent.mkdir(parents=True)
    paths.search_toml().write_text(SEARCH_TOML)
    _job.save_jobs(path=paths.raw_jobs(), jobs=[job_factory(job_id="li:new", country="DE")])
    earlier: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 6))
    _job.save_jobs(
        path=earlier.raw_jobs(),
        jobs=[job_factory(job_id="li:a", country="DE"), job_factory(job_id="li:e", country="DE")],
    )
    earlier_ranking: _ranking.Ranking = _build_dropping_ranking(
        ranked_job_factory=ranked_job_factory
    ).model_copy(update={"date": earlier.date})
    ranking_core.write_ranking(paths=earlier, ranking=earlier_ranking)

    rules: ranking_core.RankingRules = ranking_core.RankingRules.configure_from_paths(paths=paths)
    assert rules.earlier_suggestions == {
        "li:a": datetime.date(2026, 12, 6),
        "li:b": datetime.date(2026, 12, 6),
        "li:c": datetime.date(2026, 12, 6),
    }
    assert [x.job_id for x in rules.earlier_jobs] == ["li:a"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LocationCase(typing.NamedTuple):
    """Docu"""

    location: str
    country: str | None
    description: str | None
    location_fit: _ranking.LocationFit | None
    expected: list[str]


location_cases: list[LocationCase] = [
    LocationCase(
        location="Berlin",
        country="DE",
        description=None,
        location_fit=_ranking.LocationFit(kind=_vocabulary.LocationFitKind.in_area, evidence="Berlin"),
        expected=[],
    ),
    LocationCase(
        location="Ebersdorf bei Coburg",
        country="DE",
        description="Vollzeit vor Ort in unserem Werk.",
        location_fit=_ranking.LocationFit(kind=_vocabulary.LocationFitKind.in_area, evidence="Berlin"),
        expected=[
            "rank 1 (li:a): location"
            " (location_fit quote is not in the job's location or description: 'Berlin')"
        ],
    ),
    LocationCase(
        location="Ebersdorf bei Coburg",
        country="DE",
        description="Die Stelle ist zu 100 %\n remote aus ganz Deutschland möglich.",
        location_fit=_ranking.LocationFit(
            kind=_vocabulary.LocationFitKind.full_remote,
            evidence="Die Stelle ist zu 100 % remote aus ganz Deutschland möglich.",
        ),
        expected=[],
    ),
    LocationCase(
        location="Ebersdorf bei Coburg",
        country="DE",
        description=None,
        location_fit=None,
        expected=["rank 1 (li:a): location (no location_fit)"],
    ),
    LocationCase(
        location="Wien",
        country="AT",
        description=None,
        location_fit=_ranking.LocationFit(kind=_vocabulary.LocationFitKind.in_area, evidence="Wien"),
        expected=["rank 1 (li:a): location (country AT is not in [region] countries)"],
    ),
    LocationCase(
        location="Remote",
        country=None,
        description=None,
        location_fit=_ranking.LocationFit(kind=_vocabulary.LocationFitKind.full_remote, evidence="Remote"),
        expected=["rank 1 (li:a): location (country None is not in [region] countries)"],
    ),
]


@pytest.mark.parametrize("case", location_cases)
def test_verify_takes_only_jobs_in_the_area_or_quoted_full_remote_in_a_region_country(
    case: LocationCase,
    job_factory: typing.Callable[..., _job.Job],
    ranked_job_factory: typing.Callable[..., _ranking.RankedJob],
) -> None:
    """Docu"""
    description_source: str | None = "linkedin_page" if case.description else None
    job: _job.Job = job_factory(
        job_id="li:a",
        location=case.location,
        country=case.country,
        description=case.description,
        description_source=description_source,
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=[job])
    assert "AT" not in rules.search.region.countries
    region_group: str | None = "DACH" if case.country == "DE" else None
    ranked_job: _ranking.RankedJob = ranked_job_factory(
        job_id="li:a", region_group=region_group, location_fit=case.location_fit
    )
    ranking: _ranking.Ranking = _ranking.Ranking(
        date=RUN_DATE, selected=[ranked_job], reserve=[], excluded=[], warnings=[]
    )

    report: _report.CheckReport = rules.verify(ranking=ranking)
    assert report.errors == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_verify_flags_a_reserve_job_without_location_fit(
    job_factory: typing.Callable[..., _job.Job], ranked_job_factory: typing.Callable[..., _ranking.RankedJob]
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:a", country="DE"),
        job_factory(job_id="li:b", country="DE"),
        job_factory(job_id="li:r", country="DE"),
    ]
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)
    reserve_job: _ranking.ScoredJob = _build_scored(job_id="li:r", score=61, location_fit=None)
    ranking: _ranking.Ranking = _ranking.Ranking(
        date=RUN_DATE,
        selected=[
            ranked_job_factory(job_id="li:a", score=90, rank=1, slot="top"),
            ranked_job_factory(job_id="li:b", score=80, rank=2, slot="top"),
        ],
        reserve=[reserve_job],
        excluded=[],
        warnings=[],
    )

    report: _report.CheckReport = rules.verify(ranking=ranking)
    assert report.errors == ["reserve li:r: location (no location_fit)"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_select_excludes_a_job_outside_the_area_and_promotes_the_reserve(
    job_factory: typing.Callable[..., _job.Job],
) -> None:
    """Docu"""
    jobs: list[_job.Job] = [
        job_factory(job_id="li:far", location="Ebersdorf bei Coburg", country="DE"),
        job_factory(job_id="li:a", country="DE"),
        job_factory(job_id="li:r", country="DE"),
    ]
    agent_ranking: _ranking.AgentRanking = _ranking.AgentRanking(
        top=[_build_scored(job_id="li:far", score=95), _build_scored(job_id="li:a", score=90)],
        reserve=[_build_scored(job_id="li:r", score=70)],
        excluded=[],
    )
    rules: ranking_core.RankingRules = _build_rules(jobs=jobs)

    ranking: _ranking.Ranking = rules.build_ranking(
        agent_ranking=agent_ranking, kept=[], with_availability=False
    )
    assert _describe(ranked_jobs=ranking.selected) == ["li:a 1 top", "li:r 2 top"]
    assert [f"{x.job_id} {x.reason}: {x.evidence}" for x in ranking.excluded] == [
        "li:far location: location_fit quote is not in the job's location or description: 'Berlin'"
    ]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# A ranking.json written before the location rule: no location_fit in selected and reserve.
OLD_RANKING_JSON: str = """{
  "date": "2026-12-06",
  "selected": [{"job_id": "li:a", "score": 80, "is_rnd": false, "region_group": "DACH",
                "letter_language": "en", "language_requirements": [], "reasoning": "Fits.",
                "matching_points": [], "gaps": [], "rank": 1, "slot": "top"}],
  "reserve": [{"job_id": "li:e", "score": 70, "is_rnd": false, "region_group": "DACH",
               "letter_language": "en", "language_requirements": [], "reasoning": "Fits.",
               "matching_points": [], "gaps": []}],
  "excluded": [],
  "warnings": []
}"""


def test_configure_from_paths_reads_an_earlier_ranking_without_location_fit(
    tmp_path: pathlib.Path, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    paths: _paths.Paths = _paths.Paths(root=tmp_path, date=RUN_DATE)
    paths.search_toml().parent.mkdir(parents=True)
    paths.search_toml().write_text(SEARCH_TOML)
    _job.save_jobs(path=paths.raw_jobs(), jobs=[job_factory(job_id="li:new", country="DE")])
    earlier: _paths.Paths = _paths.Paths(root=tmp_path, date=datetime.date(2026, 12, 6))
    _job.save_jobs(path=earlier.raw_jobs(), jobs=[job_factory(job_id="li:a", country="DE")])
    earlier.ranking().write_text(OLD_RANKING_JSON)

    rules: ranking_core.RankingRules = ranking_core.RankingRules.configure_from_paths(paths=paths)
    assert rules.earlier_suggestions == {"li:a": datetime.date(2026, 12, 6)}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_agent_ranking_rejects_a_top_job_without_location_fit() -> None:
    """Docu"""
    scored_job: _ranking.ScoredJob = _build_scored(job_id="li:a", score=90, location_fit=None)
    assert scored_job.location_fit is None

    with pytest.raises(pydantic.ValidationError) as exc_info:
        _ranking.AgentRanking.model_validate(
            {"top": [scored_job.model_dump()], "reserve": [], "excluded": []}
        )
    assert "location_fit" in str(exc_info.value)
