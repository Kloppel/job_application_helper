"""Docu"""

from __future__ import annotations

import pathlib
import tomllib

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ChromeSettings(_vocabulary.BaseModel):
    """Docu"""

    exe: _vocabulary.UserPath
    profile_dir: _vocabulary.UserPath
    port: int
    login_timeout_s: int
    page_timeout_s: int


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkedinSettings(_vocabulary.BaseModel):
    """Docu"""

    pause_scale_s: float
    pause_alpha: float
    pause_beta: float


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class GmailSettings(_vocabulary.BaseModel):
    """Docu"""

    client_secret: _vocabulary.UserPath
    token: _vocabulary.UserPath


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ApplicationSettings(_vocabulary.BaseModel):
    """Docu"""

    default_documents: list[str]
    never_attach: list[str]
    template_leftovers: list[str]
    max_merged_mb: float
    min_words: int
    max_pages: int
    cv_skills_section: str
    tex_bin: pathlib.Path


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Settings(_vocabulary.BaseModel):
    """Docu"""

    chrome: ChromeSettings
    linkedin: LinkedinSettings
    gmail: GmailSettings
    application: ApplicationSettings

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def configure_from_toml(*, path: pathlib.Path) -> Settings:
        """Docu"""
        out: Settings = Settings.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RegionConfig(_vocabulary.BaseModel):
    """Docu"""

    countries: list[_vocabulary.CountryCode]
    default_country: _vocabulary.CountryCode
    groups: dict[str, list[_vocabulary.CountryCode]]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_groups_cover_countries(self) -> RegionConfig:
        """Docu"""
        grouped: list[str] = []
        for group_countries in self.groups.values():
            grouped.extend(group_countries)
        if sorted(grouped) != sorted(self.countries):
            raise ValueError(
                f"[region.groups] must split [region] countries exactly: {grouped=} {self.countries=}"
            )
        if self.default_country not in self.countries:
            raise ValueError(f"default_country is not in countries: {self.default_country=}")
        return self

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_group(self, *, country: _vocabulary.CountryCode) -> str:
        """Docu"""
        for group_name, group_countries in self.groups.items():
            if country in group_countries:
                return group_name
        raise ValueError(f"country is in no region group: {country=}")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LocationConfig(_vocabulary.BaseModel):
    """Docu"""

    place: str
    radius_km: int = pydantic.Field(ge=0)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class ArbeitsagenturConfig(_vocabulary.BaseModel):
    """Docu"""

    queries: list[str]
    page_size: int
    max_pages: int
    max_details_per_run: int
    request_delay_s: float


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkedinAlertsConfig(_vocabulary.BaseModel):
    """Docu"""

    sender: str
    lookback_hours: int

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def compute_lookback_hours(self, *, days: int) -> int:
        """Docu"""
        out: int = 24 * (days - 1) + self.lookback_hours
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class EnrichConfig(_vocabulary.BaseModel):
    """Docu"""

    max_jobs: int
    max_jobs_multi_day: int


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class DelayRange(_vocabulary.BaseModel):
    """Docu"""

    min_s: float
    max_s: float

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @pydantic.model_validator(mode="after")
    def _assert_min_not_above_max(self) -> DelayRange:
        """Docu"""
        if self.min_s > self.max_s:
            raise ValueError(f"delay min_s is above max_s: {self.min_s=} {self.max_s=}")
        return self


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CompanyEnrichConfig(_vocabulary.BaseModel):
    """Docu"""

    min_description: int
    title_match: float
    delay_s: DelayRange
    linkedin_fallback: bool
    job_boards: list[str]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LanguagesConfig(_vocabulary.BaseModel):
    """Docu"""

    owner: dict[_vocabulary.LanguageCode, _vocabulary.CefrLevel]
    learnable_level: _vocabulary.CefrLevel
    unlevelled_required: _vocabulary.CefrLevel


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class RankingConfig(_vocabulary.BaseModel):
    """Docu"""

    top_n: int
    min_score: _vocabulary.Score
    min_rnd: int
    reserve_n: int
    max_posting_age_days: int
    max_replacements: int


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class FiltersConfig(_vocabulary.BaseModel):
    """Docu"""

    exclude_companies: list[str]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SearchConfig(_vocabulary.BaseModel):
    """Docu"""

    region: RegionConfig
    location: LocationConfig
    arbeitsagentur: ArbeitsagenturConfig
    linkedin_alerts: LinkedinAlertsConfig
    enrich: EnrichConfig
    company_enrich: CompanyEnrichConfig
    languages: LanguagesConfig
    ranking: RankingConfig
    filters: FiltersConfig

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def configure_from_toml(*, path: pathlib.Path) -> SearchConfig:
        """Docu"""
        out: SearchConfig = SearchConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
        return out
