import json

import bot.applications as app
from bot.applications import TRANSLITERATIONS, folder_name, letter_source, slug, tex_body


def test_slug_and_folder_name():
    assert slug("Größe & Söhne (m/w/d)") == "Groesse_Soehne"
    assert folder_name("Acme-Tech GmbH", "Consultant Data Science (m/w/d)") == "Acme-Tech_Consultant_Data_Science"
    assert folder_name("McKinsey & Company", "Data Scientist - Transformation") == \
        "McKinsey_Company_Data_Scientist_Transformation"
    assert len(folder_name("A" * 60, "B" * 60)) <= 80


def test_letter_source_preamble():
    de = letter_source("de")
    assert "\\usepackage[T1]{fontenc}" in de and "[ngerman]{babel}" in de and "{Betreff}" in de
    assert de.index("\\documentclass") < de.index("fontenc") < de.index("\\begin{document}")
    en = letter_source("en")
    assert "[english]{babel}" in en and "Betreff" not in en


def test_transliteration_detection():
    found = {m.group(0) for m in TRANSLITERATIONS.finditer("Ich moechte fuer Sie arbeiten, Ueber uns, Bauer")}
    assert found == {"moechte", "fuer", "Ueber"}


def test_tex_body_strips_commands():
    body = tex_body("\\begin{letter}{Firma}\\opening{Sehr geehrte Damen,} Text mit \\textbf{Größe}.\\end{letter}")
    assert "Größe" in body and "textbf" not in body


def test_check_flags_problems(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "APPLIED_FILE", tmp_path / "none.json")
    (tmp_path / "MotLet_X.tex").write_text(
        "\\begin{letter}{Acme}\\opening{Dear Hiring Team,} Ich moechte bei Example Corp arbeiten.\\end{letter}",
        encoding="utf-8")
    (tmp_path / "job_posting.json").write_text(json.dumps({"company": "Acme", "title": "Analyst",
                                                           "letter_language": "de"}))
    result = app.check(tmp_path)
    assert not result["ok"]
    assert any("MotLet_X.pdf missing" in e for e in result["errors"])
