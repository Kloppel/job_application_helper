#!/usr/bin/env bash
# Merge PDFs in the order given (from any folder in WSL):
#
#   scripts/merge_pdfs.sh -o Application.pdf MotLet.pdf CV.pdf Degree_Certificate.pdf
#   scripts/merge_pdfs.sh --compress -o Application.pdf a.pdf b.pdf      # also writes Application_compressed.pdf
#
# Python runs on Windows (scripts/uv.sh changes to the repo root), so every path is made absolute relative to
# *your* current folder and converted to a Windows path first.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

winpath() { wslpath -w "$(realpath -m -- "$1")"; }

args=()
while (($#)); do
    case "$1" in
        -o|--output) args+=("$1" "$(winpath "${2:?missing file after $1}")"); shift 2 ;;
        --output=*) args+=("--output" "$(winpath "${1#--output=}")"); shift ;;
        -h|--help|--compress) args+=("$1"); shift ;;
        -*) echo "unknown option: $1" >&2; exit 2 ;;
        *) args+=("$(winpath "$1")"); shift ;;
    esac
done

exec "$ROOT/scripts/uv.sh" run --quiet merge-pdfs "${args[@]}"
