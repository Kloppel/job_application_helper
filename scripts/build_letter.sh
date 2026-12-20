#!/usr/bin/env bash
# Compile the motivation letter of one application folder, keep the LaTeX log as build.log,
# remove the aux files, then run check-letter (its JSON is this script's stdout and exit code).
#   build_letter.sh FOLDER
# Exit code: 0 compiled and checked ok, 1 check failed, 2 LaTeX failed (stdout: the first LaTeX errors as JSON).
set -uo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
folder="$(cd "$1" && pwd)"
export PATH="/Library/TeX/texbin:$PATH"

shopt -s nullglob
tex_files=("$folder"/MotLet_*.tex)
if [[ ${#tex_files[@]} -ne 1 ]]; then
    echo "{\"errors\": [\"expected exactly one MotLet_*.tex in $folder\"], \"warnings\": [], \"words\": 0, \"pages\": 0}"
    exit 1
fi
tex="$(basename "${tex_files[0]}")"
stem="${tex%.tex}"

cd "$folder" || exit 2
rm -f "$stem.pdf" build.log
latexmk -pdf -interaction=nonstopmode -halt-on-error "$tex" > latexmk.out 2>&1
latex_status=$?
# "Missing character" lines only reach the .log file, so build.log is the .log, not the terminal output.
if [[ -f "$stem.log" ]]; then cp "$stem.log" build.log; else cp latexmk.out build.log; fi
latexmk -c "$tex" > /dev/null 2>&1
rm -f latexmk.out "$stem.log"
if ((latex_status != 0)); then
    grep -m 5 '^!' build.log | jq -R -s '{errors: (["LaTeX failed, see build.log"] + split("\n")[:-1]), warnings: [], words: 0, pages: 0}'
    exit 2
fi

cd "$root" || exit 2
exec uv run check-letter --folder "$folder"
