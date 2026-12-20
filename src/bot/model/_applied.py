"""Docu"""

import datetime
import pathlib

import pydantic

from bot.common import _io, _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class AppliedEntry(_vocabulary.BaseModel):
    """Docu"""

    company: str
    position: str = pydantic.Field(description='"unknown (<source>)" blocks every job at the company')
    date: datetime.date | None = None
    source_file: str | None = None
    status: _vocabulary.AppliedStatus = _vocabulary.AppliedStatus.applied
    job_id: _vocabulary.JobID | None = None


AppliedList: pydantic.TypeAdapter[list[AppliedEntry]] = pydantic.TypeAdapter(list[AppliedEntry])


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def load_applied(*, path: pathlib.Path) -> list[AppliedEntry]:
    """Docu"""
    out: list[AppliedEntry] = AppliedList.validate_json(path.read_bytes())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def save_applied(*, path: pathlib.Path, entries: list[AppliedEntry]) -> None:
    """Docu"""
    _io.write_text_atomic(path=path, text=AppliedList.dump_json(entries, indent=2).decode())
