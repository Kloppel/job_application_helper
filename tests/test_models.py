import os
from datetime import datetime, timezone

import pytest

import bot.models
from bot.models import Job, detect_language, load_jobs, replace_file, save_jobs


def test_detect_language():
    assert detect_language("Wir suchen eine Person mit Erfahrung in der Datenanalyse und für die Entwicklung von Modellen") == "de"
    assert detect_language("You will work with our team on the development of models and you are able to") == "en"
    assert detect_language("Data Scientist") == "unknown"
    assert detect_language(None) == "unknown"


def test_save_and_load_roundtrip(tmp_path):
    job = Job(job_id="li:1", source="linkedin_alert", url="https://www.linkedin.com/jobs/view/1/",
              title="Data Scientist – Zürich", company="Ä GmbH", scraped_at=datetime.now(timezone.utc))
    path = tmp_path / "jobs.json"
    save_jobs(path, [job])
    assert "Zürich" in path.read_text(encoding="utf-8")  # no \u escapes
    assert load_jobs(path) == [job]
    assert not path.with_suffix(".json.tmp").exists()


def test_replace_file_retries_a_locked_target(tmp_path, monkeypatch):
    calls = []
    real_replace = os.replace

    def flaky_replace(src, dst):  # Windows: target held open by a scanner/reader for a moment (WinError 5)
        calls.append(dst)
        if len(calls) < 3:
            raise PermissionError(5, "Zugriff verweigert")
        real_replace(src, dst)

    monkeypatch.setattr(bot.models.os, "replace", flaky_replace)
    monkeypatch.setattr(bot.models.time, "sleep", lambda s: None)
    src, dst = tmp_path / "a.tmp", tmp_path / "a.json"
    src.write_text("new")
    dst.write_text("old")
    replace_file(src, dst)
    assert dst.read_text() == "new" and len(calls) == 3

    calls.clear()
    src.write_text("newer")
    with pytest.raises(PermissionError):
        replace_file(src, dst, attempts=2)
