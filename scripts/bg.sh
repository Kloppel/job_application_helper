#!/usr/bin/env bash
# Run a long pipeline command detached, so an agent's tool-call timeout can't kill it.
#
#   scripts/bg.sh start <dir> <name> <command...>   start; output goes to <dir>/<name>.out/.err, exit code to .exit
#   scripts/bg.sh wait  <dir> <name> [seconds]      wait up to N s (default 50); prints "running" or "done exit=N"
set -euo pipefail

action="${1:?start|wait}"; dir="${2:?dir}"; name="${3:?name}"
shift 3
mkdir -p "$dir"
base="$dir/$name"

case "$action" in
    start)
        rm -f "$base.exit"
        # setsid: own session/process group, so the caller's cleanup (e.g. Codex killing the process group of a
        # finished command) can't take the tool down with it.
        setsid nohup bash -c '"$@" > "$0.out" 2> "$0.err"; echo $? > "$0.exit"' "$base" "$@" > /dev/null 2>&1 < /dev/null &
        echo "started $name (pid $!)"
        ;;
    wait)
        limit="${1:-50}"
        for ((i = 0; i < limit; i++)); do
            [[ -f "$base.exit" ]] && break
            sleep 1
        done
        if [[ -f "$base.exit" ]]; then
            echo "done exit=$(cat "$base.exit")"
        else
            echo "running"
        fi
        echo "--- last progress lines ($base.err):"
        tail -n 3 "$base.err" 2>/dev/null || true
        ;;
    *)
        echo "unknown action $action" >&2; exit 2 ;;
esac
