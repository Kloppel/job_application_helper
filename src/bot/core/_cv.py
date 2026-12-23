"""Docu"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import subprocess
import tempfile
import typing

import loguru
import pydantic

from bot.common import _config, _io, _paths, _vocabulary
from bot.model import _cv

SKILL_SEPARATOR: str = " | "
LATEXMK: list[str] = ["latexmk", "-interaction=nonstopmode", "-halt-on-error"]
LEAD_PATTERN: re.Pattern[str] = re.compile(r"\\cvlead\{((?:[^{}]|\{[^{}]*\})*)\}(.*)", re.DOTALL)
COMMENT_PATTERN: re.Pattern[str] = re.compile(r"(?<!\\)%.*$", re.MULTILINE)
NOT_PLAIN_PATTERN: re.Pattern[str] = re.compile(r"[\\{}|~^]")
LATEX_SPECIAL_PATTERN: re.Pattern[str] = re.compile(r"([&%$#_])")
# Files of an earlier build next to the Master CV; the diff is built from the sources only.
BUILD_LEFTOVERS: list[str] = ["*.aux", "*.log", "*.xdv", "*.fls", "*.fdb_latexmk", "*.out", "*.pdf"]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SkillItem(_vocabulary.BaseModel):
    """Docu"""

    tex: str
    action: _vocabulary.CVChangeAction | None
    # The item between two separators as in the Master CV, with its whitespace and line breaks;
    # "" for an added term.
    raw: str = ""

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_piece(self, *, text: str) -> str:
        """Docu"""
        lead: str = self.raw[: len(self.raw) - len(self.raw.lstrip())]
        trail: str = self.raw[len(self.raw.rstrip()) :]
        out: str = f"{lead}{text}{trail}"
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SkillGroup(_vocabulary.BaseModel):
    """Docu"""

    name: str
    items: list[SkillItem]
    # Separators after the last item, e.g. "|" of "LiLT |".
    tail: str = ""

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def has_term(self, *, term: str) -> bool:
        """Docu"""
        key: str = build_term_key(text=term)
        out: bool = any(build_term_key(text=item.tex) == key for item in self.items)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_line(self, *, render: typing.Callable[[SkillItem], str | None]) -> str:
        """Docu"""
        # The Master CV's line breaks stay, so the diff of a changed CV.tex shows only the changed terms.
        kept: list[str] = []
        added: list[str] = []
        for item in self.items:
            text: str | None = render(item)
            if text is None:
                continue
            if item.action == _vocabulary.CVChangeAction.add:
                added.append(text)
            else:
                kept.append(item.build_piece(text=text))

        body: str = SKILL_SEPARATOR.strip().join(kept)
        if not added:
            return f"\\cvlead{{{self.name}}}{body}{self.tail}"
        if body.strip():
            body = f"{body.rstrip()}{SKILL_SEPARATOR}"
        else:
            body = " "
        out: str = f"\\cvlead{{{self.name}}}{body}{SKILL_SEPARATOR.join(added)}"
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class SkillsSection(_vocabulary.BaseModel):
    """Docu"""

    body_start: int
    body_end: int
    groups: list[SkillGroup]

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def from_tex(*, tex: str, title: str) -> SkillsSection:
        """Docu"""
        heading: str = f"\\cvsection{{{title}}}"
        heading_at: int = tex.find(heading)
        block_at: int = tex.find("\\begin{cvblock}", heading_at)
        body_end: int = tex.find("\\end{cvblock}", block_at)
        if min(heading_at, block_at, body_end) < 0:
            raise ValueError(f"Master CV has no {heading} followed by a cvblock: {heading_at=} {block_at=}")
        body_start: int = tex.index("\n", block_at) + 1

        groups: list[SkillGroup] = []
        for paragraph in re.split(r"\n\s*\n", tex[body_start:body_end]):
            groups.append(SkillsSection._parse_group(paragraph=COMMENT_PATTERN.sub("", paragraph)))
        out: SkillsSection = SkillsSection(body_start=body_start, body_end=body_end, groups=groups)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _parse_group(*, paragraph: str) -> SkillGroup:
        """Docu"""
        found: re.Match[str] | None = LEAD_PATTERN.match(paragraph.strip())
        if found is None:
            raise ValueError(f"skills section paragraph does not start with \\cvlead{{...}}: {paragraph!r}")
        pieces: list[str] = found.group(2).split("|")
        tail: str = ""
        while len(pieces) > 1 and not pieces[-1].strip():
            tail = f"|{pieces.pop()}{tail}"
        items: list[SkillItem] = [
            SkillItem(tex=" ".join(piece.split()), action=None, raw=piece)
            for piece in pieces
            if piece.strip()
        ]
        out: SkillGroup = SkillGroup(name=found.group(1), items=items, tail=tail)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def search_group(self, *, name: str) -> SkillGroup | None:
        """Docu"""
        key: str = build_term_key(text=name)
        for group in self.groups:
            if build_term_key(text=group.name) == key:
                return group
        return None

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def has_term(self, *, term: str) -> bool:
        """Docu"""
        out: bool = any(group.has_term(term=term) for group in self.groups)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def build_marked_groups(self, *, changes: list[_cv.CVChange]) -> list[SkillGroup]:
        """Docu"""
        out: list[SkillGroup] = []
        for group in self.groups:
            group_key: str = build_term_key(text=group.name)
            removed: set[str] = set()
            added: list[SkillItem] = []
            for change in changes:
                if build_term_key(text=change.group) != group_key:
                    continue
                if change.action == _vocabulary.CVChangeAction.remove:
                    removed.add(build_term_key(text=change.term))
                else:
                    added.append(SkillItem(tex=escape_latex(text=change.term), action=change.action))
            kept: list[SkillItem] = []
            for item in group.items:
                is_removed: bool = build_term_key(text=item.tex) in removed
                kept.append(
                    item.model_copy(
                        update={"action": _vocabulary.CVChangeAction.remove if is_removed else None}
                    )
                )
            out.append(SkillGroup(name=group.name, items=[*kept, *added], tail=group.tail))
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def replace_body(self, *, tex: str, lines: list[str]) -> str:
        """Docu"""
        body: str = "\n\n".join(lines) + "\n"
        out: str = tex[: self.body_start] + body + tex[self.body_end :]
        return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class CVChangeChecker(_vocabulary.BaseModel):
    """Docu"""

    skills_section: SkillsSection
    profile: str

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def check_file(self, *, path: pathlib.Path) -> list[str]:
        """Docu"""
        if not path.exists():
            return [f"{_paths.CV_CHANGES_NAME} is missing"]
        try:
            cv_changes: _cv.CVChanges = _cv.CVChanges.model_validate_json(path.read_bytes())
        except pydantic.ValidationError as exc:
            return [f"{_paths.CV_CHANGES_NAME} is invalid: {exc}"]
        out: list[str] = self.check(cv_changes=cv_changes)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def check(self, *, cv_changes: _cv.CVChanges) -> list[str]:
        """Docu"""
        out: list[str] = []
        if not cv_changes.keywords:
            out.append(f"{_paths.CV_CHANGES_NAME} lists no keywords of the posting")
        for change in cv_changes.changes:
            out.extend(self._check_change(change=change))
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_change(self, *, change: _cv.CVChange) -> list[str]:
        """Docu"""
        prefix: str = f"CV change {change.term!r}:"
        if not change.term or NOT_PLAIN_PATTERN.search(change.term) is not None:
            return [f"{prefix} the term must be plain text without LaTeX, braces, '|', '~' or '^'"]
        group: SkillGroup | None = self.skills_section.search_group(name=change.group)
        if group is None:
            return [f"{prefix} group {change.group!r} is not in the skills section of the Master CV"]

        match change.action:
            case _vocabulary.CVChangeAction.add:
                out: list[str] = self._check_added(change=change, prefix=prefix)
            case _vocabulary.CVChangeAction.remove:
                out = self._check_removed(change=change, prefix=prefix, group=group)
            case _ as unreachable:  # pragma: no cover
                typing.assert_never(unreachable)
        return out

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    @staticmethod
    def _check_removed(*, change: _cv.CVChange, prefix: str, group: SkillGroup) -> list[str]:
        """Docu"""
        if not group.has_term(term=change.term):
            return [f"{prefix} the term is not in group {change.group!r} of the Master CV"]
        return []

    # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    def _check_added(self, *, change: _cv.CVChange, prefix: str) -> list[str]:
        """Docu"""
        if self.skills_section.has_term(term=change.term):
            return [f"{prefix} the term is already in the skills section"]
        if change.evidence is None:
            raise ValueError(f"CVChange validation let an added term without evidence through: {change=}")
        evidence_key: str = " ".join(change.evidence.split()).casefold()
        profile_key: str = " ".join(self.profile.split()).casefold()
        if evidence_key not in profile_key:
            return [f"{prefix} the evidence is not a quote from data/profile.md: {change.evidence!r}"]
        return []


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_plain_text(*, tex: str) -> str:
    """Docu"""
    code: str = COMMENT_PATTERN.sub("", tex)
    unescaped: str = re.sub(r"\\([&%$#_])", r"\1", code.replace("\\\\", " "))
    without_commands: str = re.sub(r"\\[A-Za-z]+\*?", " ", unescaped)
    out: str = " ".join(re.sub(r"[{}]", "", without_commands).split())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_term_key(*, text: str) -> str:
    """Docu"""
    out: str = build_plain_text(tex=text).casefold()
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def escape_latex(*, text: str) -> str:
    """Docu"""
    out: str = LATEX_SPECIAL_PATTERN.sub(r"\\\1", text)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_marked_tex(
    *,
    master_tex: str,
    section_title: str,
    changes: list[_cv.CVChange],
    render: typing.Callable[[SkillItem], str | None],
) -> str:
    """Docu"""
    section: SkillsSection = SkillsSection.from_tex(tex=master_tex, title=section_title)
    lines: list[str] = [
        group.build_line(render=render) for group in section.build_marked_groups(changes=changes)
    ]
    out: str = section.replace_body(tex=master_tex, lines=lines)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def render_job_cv_item(item: SkillItem) -> str | None:
    """Docu"""
    if item.action == _vocabulary.CVChangeAction.remove:
        return None
    if item.action is None:
        return item.raw.strip()
    return item.tex


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def render_diff_item(item: SkillItem) -> str:
    """Docu"""
    match item.action:
        case _vocabulary.CVChangeAction.add:
            out: str = f"{{\\color{{green!50!black}}{item.tex}}}"
        case _vocabulary.CVChangeAction.remove:
            out = f"{{\\color{{red}}\\sout{{{item.tex}}}}}"
        case None:
            out = item.raw.strip()
        case _ as unreachable:  # pragma: no cover
            typing.assert_never(unreachable)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_job_cv_tex(*, master_tex: str, section_title: str, changes: list[_cv.CVChange]) -> str:
    """Docu"""
    out: str = build_marked_tex(
        master_tex=master_tex, section_title=section_title, changes=changes, render=render_job_cv_item
    )
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_diff_tex(*, master_tex: str, section_title: str, changes: list[_cv.CVChange]) -> str:
    """Docu"""
    diff_body: str = build_marked_tex(
        master_tex=master_tex, section_title=section_title, changes=changes, render=render_diff_item
    )

    class_end: int = diff_body.index("\n", diff_body.index("\\documentclass")) + 1
    out: str = diff_body[:class_end] + "\\usepackage[normalem]{ulem}\n" + diff_body[class_end:]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_missing_keywords(*, keywords: list[str], tex: str) -> list[str]:
    """Docu"""
    body: str = tex.split("\\begin{document}", 1)[-1]
    text: str = build_plain_text(tex=body).casefold()
    out: list[str] = []
    for keyword in keywords:
        pattern: str = rf"(?<!\w){re.escape(' '.join(keyword.split()).casefold())}(?!\w)"
        if re.search(pattern, text) is None:
            out.append(keyword)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_keyword_score(
    *, keywords: list[str], master_tex: str, section_title: str, changes: list[_cv.CVChange]
) -> _cv.KeywordScore:
    """Docu"""
    if not keywords:
        raise ValueError("the Keyword Score needs at least one keyword of the posting")
    job_cv_tex: str = build_job_cv_tex(master_tex=master_tex, section_title=section_title, changes=changes)
    missing_before: list[str] = search_missing_keywords(keywords=keywords, tex=master_tex)
    missing_after: list[str] = search_missing_keywords(keywords=keywords, tex=job_cv_tex)
    out: _cv.KeywordScore = _cv.KeywordScore(
        keywords=keywords,
        before=1 - len(missing_before) / len(keywords),
        after=1 - len(missing_after) / len(keywords),
        missing_before=missing_before,
        missing_after=missing_after,
    )
    loguru.logger.debug(f"{out=}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compile_cv(
    *, master_cv: pathlib.Path, tex: str, output: pathlib.Path, latexmk: list[str], tex_bin: pathlib.Path
) -> None:
    """Docu"""
    with tempfile.TemporaryDirectory() as tmp:
        build_dir: pathlib.Path = pathlib.Path(tmp) / "cv"
        # A copy of the Master CV folder (fonts, photo, latexmkrc), so resources/ stays untouched.
        shutil.copytree(master_cv.parent, build_dir, ignore=shutil.ignore_patterns(*BUILD_LEFTOVERS))
        (build_dir / master_cv.name).write_text(tex, encoding="utf-8")
        # launchd starts the watcher with a bare PATH; env sets one with MacTeX and keeps the rest.
        result: subprocess.CompletedProcess[str] = subprocess.run(
            ["/usr/bin/env", f"PATH={tex_bin}:/usr/bin:/bin", *latexmk, master_cv.name],
            cwd=build_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"latexmk failed on the CV: {result.stdout[-2000:]}")
        shutil.copy2(build_dir / master_cv.with_suffix(".pdf").name, output)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_cv_changes(*, folder: pathlib.Path) -> list[_cv.CVChange]:
    """Docu"""
    # Folders written before the CV Changes existed have no cv_changes.json.
    path: pathlib.Path = folder / _paths.CV_CHANGES_NAME
    if not path.exists():
        return []
    out: list[_cv.CVChange] = _cv.CVChanges.model_validate_json(path.read_bytes()).changes
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def read_keyword_score(*, folder: pathlib.Path) -> _cv.KeywordScore | None:
    """Docu"""
    path: pathlib.Path = folder / _paths.KEYWORD_SCORE_NAME
    if not path.exists():
        return None
    out: _cv.KeywordScore = _cv.KeywordScore.model_validate_json(path.read_bytes())
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def check_cv_changes(*, paths: _paths.Paths, section_title: str, path: pathlib.Path) -> list[str]:
    """Docu"""
    missing: list[str] = []
    if not paths.master_cv_tex().is_file():
        missing.append(f"Master CV is missing: {paths.master_cv_tex()}")
    if not paths.profile().is_file():
        missing.append(f"profile is missing: {paths.profile()}")
    if missing:
        return missing

    master_tex: str = paths.master_cv_tex().read_text(encoding="utf-8")
    checker: CVChangeChecker = CVChangeChecker(
        skills_section=SkillsSection.from_tex(tex=master_tex, title=section_title),
        profile=paths.profile().read_text(encoding="utf-8"),
    )
    out: list[str] = checker.check_file(path=path)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = _io.create_parser(
        description="Build the CV diff PDF and the Keyword Score of one application folder."
    )
    parser.add_argument("--folder", type=pathlib.Path, required=True)
    args: argparse.Namespace = parser.parse_args()

    paths: _paths.Paths = _paths.Paths(root=args.root.resolve(), date=args.date)
    settings: _config.Settings = _config.Settings.configure_from_toml(path=paths.settings_toml())
    folder: pathlib.Path = args.folder.resolve()
    cv_changes: _cv.CVChanges = _cv.CVChanges.model_validate_json(
        (folder / _paths.CV_CHANGES_NAME).read_bytes()
    )
    master_tex: str = paths.master_cv_tex().read_text(encoding="utf-8")
    section_title: str = settings.application.cv_skills_section

    diff_tex: str = build_diff_tex(
        master_tex=master_tex, section_title=section_title, changes=cv_changes.changes
    )
    compile_cv(
        master_cv=paths.master_cv_tex(),
        tex=diff_tex,
        output=folder / _paths.CV_DIFF_NAME,
        latexmk=LATEXMK,
        tex_bin=settings.application.tex_bin,
    )
    score: _cv.KeywordScore = build_keyword_score(
        keywords=cv_changes.keywords,
        master_tex=master_tex,
        section_title=section_title,
        changes=cv_changes.changes,
    )
    _io.write_text_atomic(path=folder / _paths.KEYWORD_SCORE_NAME, text=score.model_dump_json(indent=2))
    _io.emit(model=score)
