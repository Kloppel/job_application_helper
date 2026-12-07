import pytest
from pypdf import PdfReader, PdfWriter

from bot.pdf_merge import compress, merge


def blank(path, pages, width=595):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=width, height=842)
    with path.open("wb") as f:
        writer.write(f)
    return path


def test_merge_keeps_order_and_adds_bookmarks(tmp_path):
    a = blank(tmp_path / "letter.pdf", 1, width=500)
    b = blank(tmp_path / "cv.pdf", 2, width=600)
    out = tmp_path / "out" / "merged.pdf"
    result = merge([a, b], out)
    reader = PdfReader(out)
    assert result["pages"] == 3
    assert [round(float(p.mediabox.width)) for p in reader.pages] == [500, 600, 600]
    assert [o.title for o in reader.outline] == ["letter", "cv"]


def test_compress_keeps_pages(tmp_path):
    src = blank(tmp_path / "a.pdf", 2)
    result = compress(src, tmp_path / "a_compressed.pdf")
    assert result["pages"] == 2
