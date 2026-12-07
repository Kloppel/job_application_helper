import json
from datetime import date

import pytest

from bot.browser.company_enrich import read_urls, unwrap_redirect
from bot.browser.linkedin_enrich import ABOUT_XPATH, clean_about_text, parse_relative_age, status_from_text
from bot.sources.posting_text import (extract_posting, html_to_text, job_posting_from_json_ld,
                                      looks_like_application_form, title_score)

BODY = ("<p>Wir suchen Verstärkung für unser Team im Bereich chemische Analytik.</p>"
        "<ul><li>Analyse von Glas- und Keramikproben mit ICP-MS und Röntgenfluoreszenz</li>"
        "<li>Auswertung und Dokumentation der Ergebnisse</li></ul>"
        "<p>Ihr Profil: abgeschlossenes Studium der Chemie, Physik oder Materialwissenschaft, "
        "Erfahrung in der instrumentellen Analytik, sehr gute Deutsch- und Englischkenntnisse.</p>")


def ld_page(title="SpezialistIn Chemische Analytik (m/w/d)", body=BODY, graph=False):
    posting = {"@context": "https://schema.org", "@type": "JobPosting", "title": title, "description": body,
               "hiringOrganization": {"@type": "Organization", "name": "SCHOTT AG"}}
    data = {"@graph": [{"@type": "WebPage"}, posting]} if graph else posting
    return (f'<html><head><title>Karriere</title><script type="application/ld+json">{json.dumps(data)}</script>'
            "</head><body><nav>Menü</nav></body></html>")


def check(page_html, title="SpezialistIn Chemische Analytik (m/w/d)*", page_title="Karriere bei SCHOTT"):
    return extract_posting(page_html, "https://jobs.example.com/1", page_title, title, "SCHOTT", 200, 0.5)


def test_html_to_text_keeps_paragraphs_and_bullets():
    text = html_to_text(BODY)
    assert "\n- Analyse von Glas" in text
    assert "<" not in text
    assert html_to_text("&lt;p&gt;Hallo &amp;amp; Tschüss&lt;/p&gt;") == "Hallo & Tschüss"


def test_json_ld_posting_found_also_inside_graph():
    for page in (ld_page(), ld_page(graph=True)):
        posting = job_posting_from_json_ld(page)
        assert posting["title"].startswith("SpezialistIn")
        assert posting["company"] == "SCHOTT AG"
        assert "ICP-MS" in posting["description"]


def test_extract_prefers_json_ld():
    result = check(ld_page())
    assert result["ok"] and result["method"] == "json_ld" and result["company_mentioned"]


def test_extract_falls_back_to_main_text():
    page = (f"<html><head><title>SpezialistIn Chemische Analytik | SCHOTT</title></head><body>"
            f"<nav>Home Jobs Kontakt</nav><main><h1>SpezialistIn Chemische Analytik (m/w/d)</h1>{BODY}{BODY}"
            "</main><footer>Impressum Datenschutz</footer></body></html>")
    result = check(page, page_title="SpezialistIn Chemische Analytik | SCHOTT")
    assert result["ok"], result["reason"]
    assert result["method"] == "text"
    assert "ICP-MS" in result["description"]


def test_wrong_job_is_rejected():
    result = check(ld_page(title="Senior Sales Manager Pharma (m/w/d)",
                           body="<p>Vertrieb von Pharmaverpackungen an Großkunden in Europa.</p>" * 6),
                   page_title="Senior Sales Manager Pharma")
    assert not result["ok"] and result["reason"] == "title_mismatch"


def test_expired_and_short_pages_are_rejected():
    expired = ld_page(body="<p>Diese Stelle ist leider nicht mehr verfügbar.</p>" + BODY)
    assert check(expired)["reason"] == "expired"
    assert check(ld_page(body="<p>Kurz.</p>"), page_title="SpezialistIn Chemische Analytik")["reason"] in (
        "too_short", "no_text")


def test_title_score_ignores_gender_tags_and_star_forms():
    assert title_score("SpezialistIn Chemische Analytik (m/w/d)*", "Spezialist*in Chemische Analytik (w/m/d)") == 1.0
    assert title_score("Data Scientist (m/w/d)", "Financial Controller") == 0.0


def test_read_urls_and_redirects(tmp_path):
    f = tmp_path / "urls.txt"
    f.write_text("# comment\nli:123  https://jobs.example.com/a  found via careers site #1\n"
                 "ba:10000-1-S  -  nothing found\nli:123  https://other.example.com  duplicate\n", encoding="utf-8")
    assert read_urls(str(f)) == {"li:123": "https://jobs.example.com/a", "ba:10000-1-S": None}
    wrapped = "https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fjobs.example.com%2Fa%3Fx%3D1&urlhash=x"
    assert unwrap_redirect(wrapped) == "https://jobs.example.com/a?x=1"
    assert unwrap_redirect("https://jobs.example.com/a") == "https://jobs.example.com/a"
    safety = ("https://www.linkedin.com/safety/go/?url=https%3A%2F%2Fjob%2Edeloitte%2Ecom%2Fjob-x_48456%3Futm_source%3D"
              "linkedin&urlhash=EMxy&isSdui=true")
    assert unwrap_redirect(safety) == "https://job.deloitte.com/job-x_48456?utm_source=linkedin"


def test_text_inside_shadow_roots_is_found():
    # what Element.getHTML({shadowRoots}) returns for a web-component careers page
    page = ("<html><head><title>SCHOTT | SpezialistIn Chemische Analytik (m/w/d)*</title></head><body>"
            "<schott-posting-container><template shadowrootmode=\"open\"><section><h2>Ihre Aufgaben</h2>"
            f"{BODY}{BODY}</section></template></schott-posting-container></body></html>")
    result = check(page, page_title="SCHOTT | SpezialistIn Chemische Analytik (m/w/d)*")
    assert result["ok"], result["reason"]
    assert "ICP-MS" in result["description"]


def test_tracking_parameters_are_removed():
    from bot.sources.posting_text import strip_tracking
    url = ("https://join.schott.com/job/Mainz-X/1436569833/?feedId=448933&utm_source=Veritone&etd=ABC%3d"
           "&piq_uuid=f7e4&clickuid=612&vendor=pandologic&lang=de")
    assert strip_tracking(url) == "https://join.schott.com/job/Mainz-X/1436569833/?lang=de"


TASKS = "\n".join(f"- Aufgabe {i}: Analytische Methoden der Röntgenfluoreszenz weiterentwickeln und bewerten" for i in range(8))
PROFILE = "\n".join(f"- Anforderung {i}: Studium der Chemie oder Physik mit Erfahrung in der Spektroskopie" for i in range(6))


def test_clean_description_cuts_tagline_buttons_and_faq_but_keeps_contact():
    from bot.sources.posting_text import clean_description
    text = ("Bei uns arbeiten 17.400 Expertinnen und Experten weltweit!\nMerken\nTeilen\n"
            "SpezialistIn Chemische Analytik (m/w/d)*\nIhre Aufgaben\n" + TASKS + "\nIhr Profil\n" + PROFILE +
            "\nJetzt bewerben\nIhr Kontakt\nErika Mustermann, Tel. +49 30 1234567\nIhre Aufgaben\n"
            "Bewerbungstipps\nAuf welchen Wegen kann ich mich bewerben?\nWie läuft der Bewerbungsprozess ab?\n"
            "Ähnliche Jobs\nLaborant (m/w/d)")
    cleaned, changed = clean_description(text, "SpezialistIn Chemische Analytik (m/w/d)*", 200)
    assert changed
    assert cleaned.startswith("SpezialistIn Chemische Analytik")
    assert "Erika Mustermann" in cleaned and "Anforderung 5" in cleaned
    for gone in ("17.400", "Merken", "Jetzt bewerben", "Bewerbungstipps", "Bewerbungsprozess", "Laborant"):
        assert gone not in cleaned
    assert cleaned.count("Ihre Aufgaben") == 1


def test_clean_description_ignores_trailer_words_early_and_refuses_big_cuts():
    from bot.sources.posting_text import clean_description
    early = "FAQ\nData Scientist (m/w/d)\n" + TASKS + "\n" + PROFILE
    assert "Anforderung 5" in clean_description(early, "Data Scientist", 200)[0]
    # a trailer heading right after 40 % would cut away more than half: keep the original
    half = TASKS + "\nDatenschutz\n" + PROFILE + "\n" + PROFILE.replace("Anforderung", "Wunsch")
    cleaned, changed = clean_description(half, "Data Scientist", 200)
    assert not changed and cleaned == half


def test_log_link_appends_json_lines(tmp_path):
    from bot.models import log_link
    path = tmp_path / "links.jsonl"
    log_link(path, tool="company-enrich", job_id="li:1", kind="employer_page", url="https://jobs.example.com/1",
             result="ok")
    log_link(path, tool="linkedin-enrich", job_id="li:2", kind="linkedin_view", url="https://www.linkedin.com/jobs/view/2/",
             result="ok")
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [l["kind"] for l in lines] == ["employer_page", "linkedin_view"]
    assert all(l["ts"].endswith("+00:00") for l in lines)


def test_job_board_hosts():
    from bot.browser.company_enrich import is_job_board
    boards = ["stepstone.de", "yourfirm.de", "indeed.com"]
    assert is_job_board("https://www.yourfirm.de/job/detail/YF-48148/", boards)
    assert is_job_board("https://de.indeed.com/viewjob?jk=1", boards)
    assert not is_job_board("https://join.schott.com/job/1", boards)
    assert not is_job_board("https://notstepstone.de/x", boards)


@pytest.mark.parametrize("text, days", [
    ("Berlin · Reposted 3 weeks ago · Over 100 applicants", 21),
    ("Amsterdam · 2 days ago · 40 applicants", 2),
    ("London · 5 hours ago", 0),
    ("Stockholm · 1 month ago", 30),
    ("Berlin · vor 2 Wochen erneut gepostet · Über 100 Bewerber", 14),
    ("München · vor einem Monat", 30),
    ("Köln · vor 3 Tagen", 3),
    ("Berlin · Over 100 applicants", None),
])
def test_parse_relative_age(text, days):
    assert parse_relative_age(text) == days


def test_status_from_text_uses_only_the_top_card():
    text = ("Data Scientist\nBerlin · Reposted 4 weeks ago\nNo longer accepting applications\nAbout the job\n"
            "…\nSimilar jobs\nML Engineer · 1 day ago")
    assert status_from_text(text, date(2026, 10, 13)) == {"listed_at": date(2026, 9, 15), "closed": True}
    text = "Data Scientist\nBerlin\nInfo zur Stelle\nNimmt keine Bewerbungen mehr an · vor 1 Tag"
    assert status_from_text(text, date(2026, 10, 13)) == {"listed_at": None, "closed": False}


# Text of an ATS application form (umantis, KPMG 2026-11-03), shortened.
FORM = """(Senior) Consultant - FS Consulting - Quantitative Risk & AI
Login
Click on Login if you have already set up your profile.
Personal data
Title
First name
Last name
Email address/login
Date of birth
Cell phone
Documents
Please upload your documents as PDFs (no zip-files please).
Resume
Maximum 50 MB
Data release
Please confirm
I have read the privacy statement and understand that KPMG AG collects, retains and processes my data.
Continue
Cancel"""
FORM_URL = "https://recruitingapp-2791.umantis.com/Vacancies/9351/Application/New/2"


def test_application_form_detected():
    assert looks_like_application_form(FORM, FORM_URL)
    assert looks_like_application_form(FORM)  # enough form labels even without the URL
    page_html = "<html><body><main>" + "".join(f"<p>{line}</p>" for line in FORM.splitlines()) + "</main></body></html>"
    result = extract_posting(page_html, FORM_URL, "KPMG", "(Senior) Consultant - FS Consulting - Quantitative Risk & AI",
                             "KPMG", 200, 0.5)
    assert not result["ok"] and result["reason"] == "application_form"


def test_posting_with_apply_instructions_is_not_a_form():
    posting = ("Your tasks\nBuild risk models.\nYour profile\nPhD in physics.\nWhat we offer\nFlexible hours.\n"
               "Upload your CV and continue on our portal.\nResume\nCover letter\nContinue\nCancel\nLogin\nFirst name")
    assert not looks_like_application_form(posting, "https://jobs.example.com/apply/123")


def test_clean_about_text():
    assert clean_about_text("Details zum Jobangebot\n\nWe build models.\n… mehr") == "We build models."
    assert clean_about_text("About the job\nWe build models. … see more\n") == "We build models."
    assert clean_about_text("We build more models.") == "We build more models."


def test_about_xpath_covers_all_headings():
    for heading in ("About the job", "Info zur Stelle", "Details zum Jobangebot"):
        assert f"'{heading}'" in ABOUT_XPATH
