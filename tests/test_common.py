"""Docu"""

import typing

import pydantic
import pytest

from bot.common import _config, _naming
from bot.model import _job


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Case(typing.NamedTuple):
    """Docu"""

    company: str
    position: str
    expected: str


cases: list[Case] = [
    Case(
        company="Acme Tech", position="Consultant Data Science", expected="Acme-Tech_Consultant_Data_Science"
    ),
    Case(company="Müller & Söhne GmbH", position="Straßenplaner", expected="Mueller-Soehne_Strassenplaner"),
    Case(company="Zeiss", position="Data Scientist (m/w/d)", expected="Zeiss_Data_Scientist"),
    Case(company="Société Générale SA", position="Quant", expected="Societe-Generale_Quant"),
    Case(
        company="Acme-Tech GmbH & Co. KG",
        position="Consultant Data Science (w/m/div)",
        expected="Acme-Tech_Consultant_Data_Science",
    ),
    Case(company="AB InBev", position="Analyst m/f/d", expected="AB-InBev_Analyst"),
    Case(company="Novo Nordisk A/S", position="Chemist", expected="Novo-Nordisk_Chemist"),
    Case(company="Example B.V.", position="Chemist", expected="Example_Chemist"),
    Case(company="Bayer AG", position="Scientist (all genders)", expected="Bayer_Scientist"),
    Case(company="Roche", position="Scientist (Biology)", expected="Roche_Scientist_Biology"),
]


@pytest.mark.parametrize("case", cases)
def test_folder_name_is_ascii_with_transliterated_umlauts(case: Case) -> None:
    """Docu"""
    assert _naming.build_folder_name(company=case.company, position=case.position) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_folder_name_is_cut_at_80_characters() -> None:
    """Docu"""
    position: str = "Senior " * 20
    assert len(position) > 80

    folder_name: str = _naming.build_folder_name(company="Acme", position=position)
    assert folder_name == "Acme_Senior_Senior_Senior_Senior_Senior_Senior_Senior_Senior_Senior_Senior_Senio"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_folder_name_raises_without_ascii_characters() -> None:
    """Docu"""
    with pytest.raises(ValueError) as exc_info:
        _naming.build_folder_name(company="株式会社", position="Engineer")
    assert "must keep ASCII characters" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_region_groups_must_split_the_countries_exactly() -> None:
    """Docu"""
    region: dict[str, pydantic.JsonValue] = {
        "countries": ["DE", "NL"],
        "default_country": "DE",
        "groups": {"DACH": ["DE"]},
    }

    with pytest.raises(pydantic.ValidationError) as exc_info:
        _config.RegionConfig.model_validate(region)
    assert "must split [region] countries exactly" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_unknown_config_key_stops_the_start() -> None:
    """Docu"""
    ranking: dict[str, pydantic.JsonValue] = {"top_n": 10, "top_m": 3}

    with pytest.raises(pydantic.ValidationError) as exc_info:
        _config.RankingConfig.model_validate(ranking)
    assert "top_m" in str(exc_info.value)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LanguageCase(typing.NamedTuple):
    """Docu"""

    text: str | None
    expected: str | None


language_cases: list[LanguageCase] = [
    LanguageCase(
        text="Wir suchen eine Person mit Erfahrung in der Datenanalyse und für die Entwicklung von Modellen",
        expected="de",
    ),
    LanguageCase(
        text="You will work with our team on the development of models and you are able to", expected="en"
    ),
    LanguageCase(text="Data Scientist", expected=None),
    LanguageCase(text=None, expected=None),
]


@pytest.mark.parametrize("case", language_cases)
def test_detect_language_counts_stopwords(case: LanguageCase) -> None:
    """Docu"""
    assert _job.detect_language(text=case.text) == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class JobLanguageCase(typing.NamedTuple):
    """Docu"""

    job_id: str
    source: str
    description: str | None
    description_source: str | None
    expected: str | None


job_language_cases: list[JobLanguageCase] = [
    JobLanguageCase(
        job_id="ba:1", source="arbeitsagentur", description=None, description_source=None, expected="de"
    ),
    JobLanguageCase(
        job_id="ba:2",
        source="arbeitsagentur",
        description="You will work with our team on the development of models",
        description_source="company_site",
        expected="de",
    ),
    JobLanguageCase(
        job_id="li:1",
        source="linkedin",
        description="You will work with our team on the development of models",
        description_source="linkedin_page",
        expected="en",
    ),
    JobLanguageCase(
        job_id="li:2", source="linkedin", description=None, description_source=None, expected=None
    ),
]


@pytest.mark.parametrize("case", job_language_cases)
def test_job_language_follows_source_and_description(
    case: JobLanguageCase, job_factory: typing.Callable[..., _job.Job]
) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        job_id=case.job_id,
        source=case.source,
        description=case.description,
        description_source=case.description_source,
    )
    assert job.language == case.expected


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_keeps_a_stored_language(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        description="You will work with our team on the development of models",
        description_source="linkedin_page",
        language="sv",
    )
    assert job.language == "sv"


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_job_language_follows_a_new_description(job_factory: typing.Callable[..., _job.Job]) -> None:
    """Docu"""
    job: _job.Job = job_factory(
        description="You will work with our team on the development of models",
        description_source="linkedin_page",
    )

    described: _job.Job = job.with_changes(
        changes={
            "description": "Wir suchen eine Person mit Erfahrung in der Datenanalyse",
            "description_source": "linkedin_page",
        }
    )
    assert described.language == "de"
