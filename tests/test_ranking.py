import json
from datetime import date, datetime, timezone

import pytest

import bot.config
import bot.applications as applications_mod
import bot.ranking as ranking_mod
from bot.models import Job, save_jobs
from bot.ranking import LanguageRequirement, applied_match, language_violation

OWNER = {"German": "C2", "English": "C2", "Swedish": "A2"}
NOW = datetime(2026, 10, 12, 11, 0, tzinfo=timezone.utc)


def req(language, level, required=True):
    return LanguageRequirement(language=language, level=level, required=required, evidence="…")


@pytest.mark.parametrize("requirement, excluded", [
    (req("Dutch", "C1"), True),                 # fluent Dutch required
    (req("Dutch", "unspecified"), True),        # must-have without level counts as C1
    (req("Swedish", "B1"), False),              # learnable up to B1
    (req("Swedish", "B2"), True),
    (req("Danish", "A2"), False),               # basic knowledge of a new language is fine
    (req("French", "C1", required=False), False),  # nice to have never excludes
    (req("German", "native"), False),
    (req("Deutsch", "C2"), False),              # German name of an owner language
    (req("english", "C1"), False),
])
def test_language_rule(requirement, excluded):
    assert (language_violation(requirement, OWNER, "B1") is not None) == excluded


APPLIED = [
    {"company": "Acme Consulting", "position": "Consultant (Frankfurt)", "status": "applied"},
    {"company": "Accenture", "position": "unknown (Workday confirmation)", "status": "applied"},
    {"company": "Bayer AG", "position": "Talent network registration", "status": "talent_network"},
]


def test_applied_match():
    assert applied_match("Acme Consulting GmbH", "Consultant (m/w/d) Frankfurt", APPLIED)
    assert applied_match("Accenture GmbH", "Data Scientist", APPLIED)  # unknown role at same company
    assert not applied_match("Acme-Tech GmbH", "Senior Software Architect Kubernetes", APPLIED)
    assert not applied_match("Bayer AG", "Data Scientist", APPLIED)  # talent network is not an application
    assert not applied_match("Other GmbH", "Consultant", APPLIED)


def entry(rank, job_id, **kw):
    base = {"rank": rank, "job_id": job_id, "score": 90 - rank, "company": "Acme GmbH", "title": f"Job {job_id}",
            "letter_language": "en", "language_requirements": [], "reasoning": "Fits.",
            "matching_points": ["PyTorch"], "gaps": []}
    return {**base, **kw}


@pytest.fixture
def day(tmp_path, monkeypatch):
    monkeypatch.setattr(bot.config, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(ranking_mod, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(ranking_mod, "APPLIED_FILE", tmp_path / "applied.json")
    (tmp_path / "applied.json").write_text(json.dumps(APPLIED))
    folder = tmp_path / "2026-10-12"
    save_jobs(folder / "raw_jobs.json", [
        Job(job_id=f"li:{i}", source="linkedin_alert", url="https://x", title=f"Job li:{i}", company="Acme GmbH",
            description="text", language="en", scraped_at=NOW) for i in (1, 2)])
    return folder


def write(folder, top, excluded=()):
    (folder / "ranking.json").write_text(json.dumps(
        {"date": "2026-10-12", "top": top, "excluded": list(excluded), "notes": ""}))


def test_verify_ok(day):
    write(day, [entry(1, "li:1"), entry(2, "li:2")])
    result = ranking_mod.verify("2026-10-12")
    assert result["ok"], result


def test_verify_errors(day):
    write(day, [entry(1, "li:1", language_requirements=[req("Dutch", "C1").model_dump()]),
                entry(3, "li:99")])
    errors = " ".join(ranking_mod.verify("2026-10-12")["errors"])
    assert "language rule" in errors
    assert "not in raw_jobs.json" in errors
    assert "ranks are not 1..N" in errors


def test_verify_rejects_other_letter_language(day):
    write(day, [entry(1, "li:1", letter_language="nl")])
    result = ranking_mod.verify("2026-10-12")
    assert not result["ok"] and "schema" in result["errors"][0]


# --- selection rule, reserve, replacements --------------------------------------------

COUNTRIES = {1: "Germany", 2: "Germany", 3: "Netherlands", 4: "Sweden", 5: "Germany", 6: "Ireland", 7: "Germany"}


@pytest.fixture
def pool_day(tmp_path, monkeypatch):
    """7 jobs; top_n 2, min_rnd 1, groups DACH/Benelux/Nordics/UK_IE."""
    monkeypatch.setattr(bot.config, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(ranking_mod, "JOBS_DIR", tmp_path)
    monkeypatch.setattr(ranking_mod, "APPLIED_FILE", tmp_path / "applied.json")
    monkeypatch.setattr(ranking_mod, "load_search", lambda: {
        "ranking": {"top_n": 2, "min_rnd": 1, "max_posting_age_days": 14},
        "region": {"groups": {"DACH": ["Germany"], "Benelux": ["Netherlands"], "Nordics": ["Sweden"],
                              "UK_IE": ["Ireland"]}}})
    monkeypatch.setattr(applications_mod, "APPLICATIONS_DIR", tmp_path / "applications")
    (tmp_path / "applied.json").write_text("[]")
    folder = tmp_path / "2026-10-12"
    save_jobs(folder / "raw_jobs.json", [
        Job(job_id=f"li:{i}", source="linkedin_alert", url="https://x", title=f"Job li:{i}", company="Acme GmbH",
            country=c, description="text", language="en", scraped_at=NOW) for i, c in COUNTRIES.items()])
    return folder


def pool_entry(rank, i, score, is_rnd=False, slot="top"):
    return entry(rank, f"li:{i}", score=score, is_rnd=is_rnd, region_group="other", slot=slot)


def write_pool(folder, top, reserve):
    (folder / "ranking.json").write_text(json.dumps(
        {"date": "2026-10-12", "top": top, "reserve": reserve, "excluded": [], "notes": ""}))


def test_select_adds_rnd_and_region_slots(pool_day):
    # scores: 1 (DE) 90, 2 (DE) 85, 5 (DE, R&D) 80, 3 (NL) 70, 4 (SE) 60, 7 (DE, R&D) 50, 6 (IE) 40
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 85)],
               [pool_entry(3, 5, 80, is_rnd=True), pool_entry(4, 3, 70), pool_entry(5, 4, 60),
                pool_entry(6, 7, 50, is_rnd=True), pool_entry(7, 6, 40)])
    result = ranking_mod.select_ranking("2026-10-12", [], drop_unavailable=False, keep_ranks=False)
    assert result["ok"], result
    top = [(e["job_id"], e["slot"]) for e in result["top"]]
    assert top == [("li:1", "top"), ("li:2", "top"), ("li:5", "rnd"), ("li:3", "region"), ("li:4", "region"),
                   ("li:6", "region")]
    assert [e["rank"] for e in result["top"]] == [1, 2, 3, 4, 5, 6]
    ranking = ranking_mod.load_ranking(pool_day / "ranking.json")
    assert [e.job_id for e in ranking.reserve] == ["li:7"]
    assert ranking.top[3].region_group == "Benelux"  # from the job's country, not the agent's "other"


def test_verify_rejects_wrong_selection_and_stale_jobs(pool_day):
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 85)],
               [pool_entry(3, 3, 70, slot="reserve")])
    errors = " ".join(ranking_mod.verify("2026-10-12")["errors"])
    assert "selection rule" in errors  # li:3 (Benelux) belongs in the list
    jobs = ranking_mod.load_jobs(pool_day / "raw_jobs.json")
    jobs[0].listed_at = date(2026, 9, 1)
    jobs[1].closed = True
    save_jobs(pool_day / "raw_jobs.json", jobs)
    errors = " ".join(ranking_mod.verify("2026-10-12")["errors"])
    assert "li:1): stale" in errors and "li:2): closed" in errors


def test_drop_unavailable_promotes_reserve(pool_day):
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 85), pool_entry(3, 3, 70, slot="region")],
               [pool_entry(4, 5, 60), pool_entry(5, 7, 50, is_rnd=True)])
    jobs = ranking_mod.load_jobs(pool_day / "raw_jobs.json")
    jobs[1].closed = True  # li:2
    save_jobs(pool_day / "raw_jobs.json", jobs)
    result = ranking_mod.select_ranking("2026-10-12", [], drop_unavailable=True, keep_ranks=False)
    assert result["removed"] == ["li:2"]
    # top 2 by score: li:1, li:3 (NL); li:7 fills the R&D slot; li:5 stays in reserve
    assert [(e["job_id"], e["slot"]) for e in result["top"]] == [("li:1", "top"), ("li:3", "top"), ("li:7", "rnd")]
    ranking = ranking_mod.load_ranking(pool_day / "ranking.json")
    assert ranking.excluded[0].reason == "closed"
    assert (pool_day / "ranking.prev.json").exists()


def test_drop_keeps_ranks_and_withdraws_folder(pool_day, tmp_path):
    from bot.applications import folder_name
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 85), pool_entry(3, 3, 70, slot="region")],
               [pool_entry(4, 5, 75)])
    app = tmp_path / "applications" / "2026-10-12" / folder_name("Acme GmbH", "Job li:1")
    app.mkdir(parents=True)
    result = ranking_mod.select_ranking("2026-10-12", [("li:1", "closed", "filled")], False, keep_ranks=True)
    # li:5 (reserve, 75) takes the freed rank 1; li:2 and li:3 keep their ranks (letters already written)
    assert [(e["rank"], e["job_id"], e["slot"]) for e in result["top"]] == [
        (1, "li:5", "top"), (2, "li:2", "top"), (3, "li:3", "region")]
    assert result["added"] == [{"rank": 1, "job_id": "li:5", "slot": "top"}]
    assert not app.exists() and (app.parent / "_withdrawn" / app.name).is_dir()


def test_drop_letter_failed_promotes_reserve(pool_day):
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 85)], [pool_entry(3, 3, 75)])
    result = ranking_mod.select_ranking("2026-10-12", [("li:2", "letter_failed", "wrong recipient")], False,
                                        keep_ranks=True)
    assert [(e["rank"], e["job_id"]) for e in result["top"]] == [(1, "li:1"), (2, "li:3")]
    excluded = ranking_mod.load_ranking(pool_day / "ranking.json").excluded
    assert [(x.job_id, x.reason) for x in excluded] == [("li:2", "letter_failed")]


def test_drop_unavailable_also_drops_already_applied(pool_day, tmp_path):
    (tmp_path / "applied.json").write_text(json.dumps(
        [{"company": "Acme", "position": "unknown (Workday confirmation)", "status": "applied"}]))
    write_pool(pool_day, [pool_entry(1, 1, 90)], [])
    result = ranking_mod.select_ranking("2026-10-12", [], drop_unavailable=True, keep_ranks=False)
    assert result["removed"] == ["li:1"] and result["top"] == []
    assert ranking_mod.load_ranking(pool_day / "ranking.json").excluded[0].reason == "already_applied"


def test_drop_unavailable_also_drops_earlier_suggestions(pool_day, tmp_path):
    # owner decision 2026-10-15: a job in an earlier day's ranking was applied to or isn't wanted
    earlier = tmp_path / "2026-10-11"
    earlier.mkdir()
    (earlier / "ranking.json").write_text(json.dumps(
        {"date": "2026-10-11", "top": [entry(1, "li:2", company="Other Corp", title="Something else")],
         "excluded": [], "notes": ""}))
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 85)], [pool_entry(3, 5, 80)])
    assert "already suggested" in " ".join(ranking_mod.verify("2026-10-12")["errors"])
    result = ranking_mod.select_ranking("2026-10-12", [], drop_unavailable=True, keep_ranks=False)
    assert result["ok"], result
    assert result["removed"] == ["li:2"]
    assert [e["job_id"] for e in result["top"]] == ["li:1", "li:5"]
    excluded = ranking_mod.load_ranking(pool_day / "ranking.json").excluded[0]
    assert excluded.reason == "already_suggested" and "2026-10-11" in excluded.detail


def test_minimum_fit_overrides_headcount_rnd_and_regions(pool_day, monkeypatch):
    search = ranking_mod.load_search()
    search["ranking"]["min_score"] = 60
    monkeypatch.setattr(ranking_mod, "load_search", lambda: search)
    write_pool(pool_day, [pool_entry(1, 1, 90), pool_entry(2, 2, 59)],
               [pool_entry(3, 5, 58, is_rnd=True), pool_entry(4, 3, 57), pool_entry(5, 4, 60)])
    errors = " ".join(ranking_mod.verify("2026-10-12")["errors"])
    assert "below minimum fit score 60" in errors
    result = ranking_mod.select_ranking("2026-10-12", [], False, keep_ranks=False)
    assert result["ok"], result
    ranking = ranking_mod.load_ranking(pool_day / "ranking.json")
    assert [e.job_id for e in ranking.top] == ["li:1", "li:4"]
    assert ranking.reserve == []  # poor fits cannot return as replacement candidates
    assert result["warnings"]  # coverage shortfalls are allowed and reported


def test_profile_mismatch_exclusion_is_supported():
    schema = json.loads((ranking_mod.ROOT / "orchestrator/ranking.schema.json").read_text())
    assert "profile_mismatch" in schema["properties"]["excluded"]["items"]["properties"]["reason"]["enum"]
    excluded = ranking_mod.Excluded(job_id="li:1", reason="profile_mismatch",
                                    detail="Postdoc requires experimental particle physics research")
    assert excluded.reason in ranking_mod.EXCLUSION_REASONS
