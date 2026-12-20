#!/usr/bin/env bash
# Merge PDFs in the given order, from any folder: merge_pdfs.sh [--compress] -o out.pdf a.pdf b.pdf …
# One bookmark per input; --compress also writes out_compressed.pdf.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
exec uv run --project "$root" merge-pdfs "$@"
