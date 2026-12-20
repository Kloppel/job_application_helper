"""Docu"""

import re

from bot.common import _naming, _vocabulary

# The region countries in the spellings of the Arbeitsagentur (German) and of LinkedIn (English, German).
COUNTRY_NAMES: dict[str, _vocabulary.CountryCode] = {
    "austria": "AT",
    "belgien": "BE",
    "belgium": "BE",
    "daenemark": "DK",
    "denmark": "DK",
    "deutschland": "DE",
    "england": "GB",
    "germany": "DE",
    "ireland": "IE",
    "irland": "IE",
    "luxembourg": "LU",
    "luxemburg": "LU",
    "netherlands": "NL",
    "niederlande": "NL",
    "norway": "NO",
    "norwegen": "NO",
    "oesterreich": "AT",
    "schweden": "SE",
    "schweiz": "CH",
    "sweden": "SE",
    "switzerland": "CH",
    "united kingdom": "GB",
    "vereinigtes koenigreich": "GB",
}


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def search_country(*, text: str) -> _vocabulary.CountryCode | None:
    """Docu"""
    folded: str = _naming.compute_ascii(text=text).casefold()
    for country_name, country_code in COUNTRY_NAMES.items():
        if re.search(rf"\b{country_name}\b", folded):
            return country_code
    return None
