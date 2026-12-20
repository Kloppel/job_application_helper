"""Docu"""

import argparse
import pathlib

import PIL.Image
import pypdf

from bot.common import _io, _vocabulary

MAX_IMAGE_SIDE: int = 1600
JPEG_QUALITY: int = 70
BYTES_PER_MB: int = 1_048_576


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class MergeResult(_vocabulary.BaseModel):
    """Docu"""

    output: pathlib.Path
    pages: int
    size_mb: float
    compressed: pathlib.Path | None


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compute_size_mb(*, path: pathlib.Path) -> float:
    """Docu"""
    out: float = path.stat().st_size / BYTES_PER_MB
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def merge_pdfs(*, inputs: list[pathlib.Path], output: pathlib.Path) -> int:
    """Docu"""
    if not inputs:
        raise ValueError(f"no PDFs to merge into {output}")

    writer: pypdf.PdfWriter = pypdf.PdfWriter()
    for path in inputs:
        writer.append(path, outline_item=path.stem)
    output.parent.mkdir(parents=True, exist_ok=True)
    writer.write(output)
    out: int = len(writer.pages)
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def compress_pdf(*, source: pathlib.Path, output: pathlib.Path) -> None:
    """Docu"""
    writer: pypdf.PdfWriter = pypdf.PdfWriter(clone_from=source)
    for page in writer.pages:
        for image_file in page.images:
            if image_file.image is None:
                continue
            image: PIL.Image.Image = image_file.image.convert("RGB")
            image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            image_file.replace(image, quality=JPEG_QUALITY)
        page.compress_content_streams()
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    writer.write(output)


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def build_compressed_path(*, output: pathlib.Path) -> pathlib.Path:
    """Docu"""
    out: pathlib.Path = output.with_name(f"{output.stem}_compressed.pdf")
    return out


# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
def main() -> None:
    """Docu"""
    _io.configure_logger()
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description="Merge PDFs in the given order.")
    parser.add_argument("-o", "--output", type=pathlib.Path, required=True)
    parser.add_argument("--compress", action="store_true")
    parser.add_argument("inputs", type=pathlib.Path, nargs="+")
    args: argparse.Namespace = parser.parse_args()

    pages: int = merge_pdfs(inputs=args.inputs, output=args.output)
    compressed: pathlib.Path | None = None
    if args.compress:
        compressed = build_compressed_path(output=args.output)
        compress_pdf(source=args.output, output=compressed)

    result: MergeResult = MergeResult(
        output=args.output.resolve(),
        pages=pages,
        size_mb=round(compute_size_mb(path=args.output), 2),
        compressed=compressed,
    )
    _io.emit(model=result)
