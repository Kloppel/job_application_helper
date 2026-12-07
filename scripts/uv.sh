#!/usr/bin/env bash
# Run the Windows uv.exe (via WSL interop) from the project root.
# All Python in this project runs on Windows through uv; see AGENTS.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Windows home directory (e.g. /mnt/c/Users/<you>); detected via cmd.exe unless WIN_HOME is set.
if [[ -z "${WIN_HOME:-}" ]]; then
    WIN_HOME="$(wslpath "$(cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')" 2>/dev/null || true)"
fi

UV="${UV_EXE:-}"
if [[ -z "$UV" ]]; then
    for candidate in \
        "$WIN_HOME/AppData/Local/Microsoft/WinGet/Links/uv.exe" \
        "$WIN_HOME"/AppData/Local/Microsoft/WinGet/Packages/astral-sh.uv_*/uv.exe \
        "$WIN_HOME/.local/bin/uv.exe"; do
        if [[ -x "$candidate" ]]; then UV="$candidate"; break; fi
    done
fi
if [[ -z "$UV" ]]; then
    echo "uv.exe not found; install it on Windows (winget install astral-sh.uv) or set UV_EXE" >&2
    exit 127
fi

# Windows Python writes pipes in the ANSI code page by default; force UTF-8 (umlauts in JSON output).
export PYTHONUTF8=1
export WSLENV="${WSLENV:+$WSLENV:}PYTHONUTF8"

cd "$ROOT"
exec "$UV" "$@"
