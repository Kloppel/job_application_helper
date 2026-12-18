"""Docu"""

import pathlib
import typing

import PIL.Image
import pypdf

from bot.core import _pdf_merge


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_merge_keeps_order_and_adds_one_bookmark_per_input(
    tmp_path: pathlib.Path, write_blank_pdf: typing.Callable[..., None]
) -> None:
    """Docu"""
    write_blank_pdf(path=tmp_path / "letter.pdf", pages=1)
    write_blank_pdf(path=tmp_path / "cv.pdf", pages=2)
    output: pathlib.Path = tmp_path / "out" / "merged.pdf"

    pages: int = _pdf_merge.merge_pdfs(inputs=[tmp_path / "cv.pdf", tmp_path / "letter.pdf"], output=output)

    assert pages == 3
    merged: pypdf.PdfReader = pypdf.PdfReader(output)
    assert [item.title for item in merged.outline] == ["cv", "letter"]
    assert [merged.get_destination_page_number(item) for item in merged.outline] == [0, 2]


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def test_compress_downscales_a_large_scan(tmp_path: pathlib.Path) -> None:
    """Docu"""
    scan: PIL.Image.Image = PIL.Image.effect_noise((3000, 3000), 60).convert("RGB")
    scan.save(tmp_path / "scan.pdf", "PDF", quality=95)
    compressed: pathlib.Path = _pdf_merge.build_compressed_path(output=tmp_path / "scan.pdf")
    assert compressed == tmp_path / "scan_compressed.pdf"

    _pdf_merge.compress_pdf(source=tmp_path / "scan.pdf", output=compressed)

    image: PIL.Image.Image | None = pypdf.PdfReader(compressed).pages[0].images[0].image
    assert image is not None
    assert image.size == (1600, 1600)
    assert compressed.stat().st_size < (tmp_path / "scan.pdf").stat().st_size
