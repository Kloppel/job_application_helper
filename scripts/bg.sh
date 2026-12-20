#!/usr/bin/env bash
# Long-running tools outlive the agent's 10-minute command limit this way.
#   bg.sh start <name> <dir> <command...>   detached; stdout in <dir>/<name>.out, stderr in <dir>/<name>.err,
#                                           exit code in <dir>/<name>.exit
#   bg.sh wait  <name> <dir> [max_s=540]    exit 0 when finished (prints the tool's exit code, stdout tail and
#                                           stderr tail), 3 while running
set -euo pipefail
action="$1" name="$2" dir="$3"
shift 3
case "$action" in
    start)
        mkdir -p "$dir"
        rm -f "$dir/$name.exit"
        # setsid (via perl; macOS has no setsid command): own session and process group, so the agent's cleanup of
        # a finished command can't take the tool down with it.
        nohup perl -MPOSIX -e 'POSIX::setsid(); exec @ARGV or die "exec: $!"' \
            bash -c '"$@" > "$0.out" 2> "$0.err"; echo $? > "$0.exit"' "$dir/$name" "$@" \
            >/dev/null 2>&1 </dev/null &
        echo "started $name (pid $!)"
        ;;
    wait)
        max_s="${1:-540}"
        for ((waited = 0; waited < max_s; waited += 5)); do
            if [[ -f "$dir/$name.exit" ]]; then
                echo "finished $name with exit code $(cat "$dir/$name.exit")"
                echo "--- stdout ($dir/$name.out):"
                tail -n 40 "$dir/$name.out"
                echo "--- stderr ($dir/$name.err):"
                tail -n 15 "$dir/$name.err"
                exit 0
            fi
            sleep 5
        done
        echo "still running: $name"
        exit 3
        ;;
    *)
        echo "usage: bg.sh start|wait <name> <dir> ..." >&2
        exit 1
        ;;
esac
