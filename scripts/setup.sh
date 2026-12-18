#!/usr/bin/env bash
# Idempotent macOS setup: Python environment, external tools, bot Chrome profile, personal-data templates.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

missing=0
check() {
    if eval "$2" >/dev/null 2>&1; then echo "ok       $1"; else echo "MISSING  $1 ($3)"; missing=1; fi
}

command -v uv >/dev/null || { echo "uv is missing: brew install uv" >&2; exit 1; }
uv sync --locked

{ read -r chrome_exe; read -r profile_dir; } < <(uv run python -c 'import pathlib; import bot.common._config as c; s = c.Settings.configure_from_toml(path=pathlib.Path("config/settings.toml")).chrome; print(s.exe); print(s.profile_dir)')
check "Google Chrome" "test -x \"$chrome_exe\"" "install Chrome or fix [chrome] exe in config/settings.toml"
check "latexmk" "command -v latexmk" "brew install --cask mactex-no-gui / apt install latexmk texlive-lang-german texlive-fonts-recommended"
check "jq" "command -v jq" "brew install jq / apt install jq"
check "babel-german + lmodern" "PATH=/Library/TeX/texbin:\$PATH kpsewhich ngerman.ldf lmodern.sty" "sudo tlmgr install babel-german lm"
check "claude" "command -v claude" "install Claude Code and log in"

mkdir -p "$profile_dir"
echo "ok       bot Chrome profile dir: $profile_dir"

[[ -f data/profile.md ]] || { cp data/profile.example.md data/profile.md; echo "created  data/profile.md (fill it in)"; }
[[ -f data/applied.json ]] || { cp data/applied.example.json data/applied.json; echo "created  data/applied.json (replace the examples)"; }

exit $missing
