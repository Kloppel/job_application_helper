"""Docu"""

import argparse
import datetime
import os
import pathlib
import sys
import tempfile

import loguru
import pydantic


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def write_text_atomic(*, path: pathlib.Path, text: str) -> None:
    """Docu"""
    path.parent.mkdir(parents=True, exist_ok=True)
    file_descriptor, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(tmp_name, path)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def emit(*, model: pydantic.BaseModel) -> None:
    """Docu"""
    sys.stdout.write(f"{model.model_dump_json(indent=2)}\n")


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def configure_logger(*, level: str = "INFO") -> None:
    """Docu"""
    # stdout carries the one JSON result of a tool, so the log goes to stderr.
    loguru.logger.remove()
    loguru.logger.add(sys.stderr, level=level)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_now() -> datetime.datetime:
    """Docu"""
    out: datetime.datetime = datetime.datetime.now().astimezone()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_today() -> datetime.date:
    """Docu"""
    out: datetime.date = compute_now().date()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def create_parser(*, description: str) -> argparse.ArgumentParser:
    """Docu"""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=description)
    parser.add_argument("--date", type=datetime.date.fromisoformat, default=compute_today())
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path.cwd())
    return parser
