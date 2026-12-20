"""Docu"""

import pydantic

from bot.common import _vocabulary


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class WriterResult(_vocabulary.BaseModel):
    """Docu"""

    posting_status: _vocabulary.PostingStatus = pydantic.Field(
        description="closed if the posting no longer accepts applications or its deadline has passed"
    )
    letter_language: _vocabulary.LetterLanguage
    documents: list[str] = pydantic.Field(
        description="PDF file names in the folder that follow the letter in the merged PDF, in order"
    )
    missing_documents: list[str] = pydantic.Field(
        description="documents the posting asks for that the owner must provide (e.g. salary expectation)"
    )
    recipient_source: str = pydantic.Field(
        description="where the address came from: posting, company website URL, or 'not found'"
    )
    gaps: list[str] = pydantic.Field(description="requirements of the posting the profile does not show")
    notes: str = pydantic.Field(description="what the owner must still check or add, in 1-3 sentences")
