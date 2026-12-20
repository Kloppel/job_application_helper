"""Docu"""

import datetime
import pathlib

from bot.common import _vocabulary

JOB_POSTING_NAME: str = "job_posting.json"
REQUIREMENTS_NAME: str = "requirements.md"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Paths(_vocabulary.BaseModel):
    """Docu"""

    root: pathlib.Path
    date: datetime.date

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def settings_toml(self) -> pathlib.Path:
        """Docu"""
        return self.root / "config" / "settings.toml"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_toml(self) -> pathlib.Path:
        """Docu"""
        return self.root / "config" / "search.toml"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def applied(self) -> pathlib.Path:
        """Docu"""
        return self.root / "data" / "applied.json"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def resources_dir(self) -> pathlib.Path:
        """Docu"""
        return self.root / "resources"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def latex_sample_dir(self) -> pathlib.Path:
        """Docu"""
        return self.root / "LaTeX_sample"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def excel(self) -> pathlib.Path:
        """Docu"""
        return self.root / "job_suggestions.xlsx"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def xlsx_backups_dir(self) -> pathlib.Path:
        """Docu"""
        return self.root / "logs" / "xlsx_backups"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def jobs_root(self) -> pathlib.Path:
        """Docu"""
        return self.root / "data" / "jobs"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def jobs_dir(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_root() / self.date.isoformat()

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def ba_jobs(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "ba_jobs.json"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def alert_jobs(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "alert_jobs.json"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def raw_jobs(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "raw_jobs.json"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def links(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "links.jsonl"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def ranking_agent(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "ranking.agent.json"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def ranking(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "ranking.json"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def verification_log(self) -> pathlib.Path:
        """Docu"""
        return self.jobs_dir() / "verification.log"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def applications_dir(self) -> pathlib.Path:
        """Docu"""
        return self.root / "applications" / self.date.isoformat()

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def withdrawn_dir(self) -> pathlib.Path:
        """Docu"""
        return self.applications_dir() / "_withdrawn"

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def earlier_day_dirs(self) -> list[pathlib.Path]:
        """Docu"""
        day_dirs: list[pathlib.Path] = sorted(self.jobs_root().glob("????-??-??"))
        out: list[pathlib.Path] = [day_dir for day_dir in day_dirs if day_dir.name < self.date.isoformat()]
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def earlier_rankings(self) -> list[pathlib.Path]:
        """Docu"""
        ranking_paths: list[pathlib.Path] = [day_dir / "ranking.json" for day_dir in self.earlier_day_dirs()]
        out: list[pathlib.Path] = [ranking_path for ranking_path in ranking_paths if ranking_path.exists()]
        return out
