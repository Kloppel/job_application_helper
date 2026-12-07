#!/usr/bin/env bash
# Compile the motivation letter of one application folder (TeX Live in WSL) and check it.
#
#   scripts/build_letter.sh applications/<date>/<Company>_<Position>
#
# Runs latexmk on the folder's MotLet_*.tex, keeps the LaTeX log as build.log, removes the aux files, then runs
# `check-letter` (umlauts, language, page count, A4, template leftovers, company/title) and prints its JSON.
# Exit code: 0 compiled and checked ok, 1 check failed, 2 LaTeX failed.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIR="$(realpath "${1:?usage: build_letter.sh <application folder>}")"
REL="$(realpath --relative-to="$ROOT" "$DIR")"

shopt -s nullglob
texs=("$DIR"/MotLet_*.tex)
if ((${#texs[@]} != 1)); then
    echo "expected exactly one MotLet_*.tex in $REL" >&2
    exit 2
fi
tex="$(basename "${texs[0]}")"
job="${tex%.tex}"

cd "$DIR" || exit 2
latexmk -pdf -interaction=nonstopmode -halt-on-error -file-line-error "$tex" > build_latexmk.out 2>&1
status=$?
cp -f "$job.log" build.log 2>/dev/null
latexmk -c "$tex" > /dev/null 2>&1
rm -f build_latexmk.out "$job.synctex.gz" "$job.out"
if ((status != 0)); then
    echo "LaTeX failed for $REL/$tex; first errors:" >&2
    grep -m 5 -E '^(! |.*:[0-9]+: )' build.log >&2
    exit 2
fi

cd "$ROOT" || exit 2
scripts/uv.sh run --quiet check-letter "$REL"
