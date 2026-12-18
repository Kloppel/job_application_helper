"""Docu"""

import re
import unicodedata
import urllib.parse

MAX_FOLDER_NAME: int = 80
UMLAUTS: dict[str, str] = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
# "B.V." and "A/S" arrive in a folder slug as "-B-V" and "-A-S", hence the optional hyphens.
LEGAL_FORM: str = (
    r"g?gmbh|mbh|ag|se|kgaa|kg|co|ug|e-?v|ltd|limited|inc|llc|plc|b-?v|n-?v|a-?b|a-?s|asa|a-?p-?s|s-?a|sarl"
)
LEGAL_FORM_WORD: re.Pattern[str] = re.compile(rf"(?:{LEGAL_FORM})", re.IGNORECASE)
TRAILING_LEGAL_FORMS: re.Pattern[str] = re.compile(rf"(?:-(?:{LEGAL_FORM}))+$", re.IGNORECASE)
GENDER_TAG: re.Pattern[str] = re.compile(
    r"\(\s*(?:all genders|gn\*?)\s*\)|\(?\b[mwfd]\s*/\s*[mwfd]\s*/\s*(?:[dmwfx]|div)\b\)?",
    re.IGNORECASE,
)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_ascii(*, text: str) -> str:
    """Docu"""
    transliterated: str = text.translate(str.maketrans(UMLAUTS))
    decomposed: str = unicodedata.normalize("NFKD", transliterated)
    out: str = decomposed.encode("ascii", "ignore").decode("ascii")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_company_words(*, company: str) -> list[str]:
    """Docu"""
    words: list[str] = re.findall(r"[a-z0-9]+", compute_ascii(text=company).casefold())
    out: list[str] = [word for word in words if not LEGAL_FORM_WORD.fullmatch(word)]
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def is_on_domain(*, url: str, domain: str) -> bool:
    """Docu"""
    host: str = urllib.parse.urlsplit(url).hostname or ""
    out: bool = host == domain or host.endswith(f".{domain}")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_folder_name(*, company: str, position: str) -> str:
    """Docu"""
    company_slug: str = re.sub(r"[^A-Za-z0-9]+", "-", compute_ascii(text=company)).strip("-")
    company_part: str = TRAILING_LEGAL_FORMS.sub("", company_slug)
    position_untagged: str = GENDER_TAG.sub(" ", compute_ascii(text=position))
    position_part: str = re.sub(r"[^A-Za-z0-9-]+", "_", position_untagged).strip("_-")
    if not company_part or not position_part:
        raise ValueError(f"company and position must keep ASCII characters: {company=} {position=}")

    joined: str = f"{company_part}_{position_part}"
    out: str = joined[:MAX_FOLDER_NAME].rstrip("_-")
    return out
