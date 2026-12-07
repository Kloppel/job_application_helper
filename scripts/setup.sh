#!/usr/bin/env bash
# One-time / idempotent setup of the Windows Python environment.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UV="$ROOT/scripts/uv.sh"
CHROME="/mnt/c/Program Files (x86)/Google/Chrome/Application/chrome.exe"

"$UV" python install 3.13
"$UV" sync --locked

if [[ ! -f "$CHROME" && ! -f "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe" ]]; then
    echo "WARNING: Google Chrome not found; adjust chrome_exe in config/settings.toml" >&2
fi

"$UV" run python -c "import sys, playwright; print('python', sys.version.split()[0], '- playwright OK')"

# Letters (Stage 4) are compiled with TeX Live in WSL.
for tool in latexmk pdflatex pdftotext; do
    command -v "$tool" > /dev/null || echo "WARNING: $tool missing; run: sudo apt install texlive-latex-recommended" \
        "texlive-lang-german texlive-fonts-recommended latexmk poppler-utils" >&2
done
kpsewhich ngerman.ldf lmodern.sty > /dev/null || echo "WARNING: babel-german or lmodern missing (see above)" >&2
