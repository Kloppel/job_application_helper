"""Docu"""

import enum
import pathlib

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkKind(_vocabulary.StrEnum):
    """Docu"""

    employer_page = enum.auto()
    linkedin_button = enum.auto()
    linkedin_view = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class VisitResult(_vocabulary.StrEnum):
    """Docu"""

    blocked = enum.auto()
    click = enum.auto()
    error = enum.auto()
    link = enum.auto()
    ok = enum.auto()
    rejected = enum.auto()


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class LinkVisit(_vocabulary.BaseModel):
    """Docu"""

    ts: pydantic.AwareDatetime
    tool: str
    kind: LinkKind
    job_id: _vocabulary.JobID | None
    url: str
    final_url: str | None
    result: VisitResult
    reason: str | None = pydantic.Field(default=None, description="why an employer page was rejected")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def append_visit(*, path: pathlib.Path, visit: LinkVisit) -> None:
    """Docu"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{visit.model_dump_json()}\n")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def load_visits(*, path: pathlib.Path) -> list[LinkVisit]:
    """Docu"""
    if not path.exists():
        return []

    out: list[LinkVisit] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(LinkVisit.model_validate_json(line))
    return out
