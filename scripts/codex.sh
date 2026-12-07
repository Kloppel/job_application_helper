# Shared Codex settings and capacity fallback, sourced by orchestrate.sh, rank.sh and write_application.sh.
#
#   CODEX_MODEL           model of every agent (default gpt-6.1-sol, pinned so a Codex update can't change it)
#   CODEX_FALLBACK_MODEL  model used when CODEX_MODEL is "at capacity" (default gpt-6-sol, previous generation)
#   CODEX_CAPACITY_WAIT   seconds to wait before the fallback (default 60)
#   CODEX_RESUMES         orchestrator only: how often a crashed session is resumed (default 3)
#   CODEX_USAGE_MAX_WAIT  orchestrator only: longest wait (s) for the account's usage limit to reset (default 12 h)
#   CODEX_USAGE_MARGIN    seconds added to the reset time Codex names (default 120)
#   CODEX_USAGE_RETRY     wait (s) if the reset time can't be read from the message (default 1800)

CODEX="${CODEX_BIN:-$(command -v codex || echo "$HOME/.local/bin/codex")}"
CODEX_MODEL="${CODEX_MODEL:-gpt-6.1-sol}"
CODEX_FALLBACK_MODEL="${CODEX_FALLBACK_MODEL:-gpt-6-sol}"
CODEX_CAPACITY_WAIT="${CODEX_CAPACITY_WAIT:-60}"
CODEX_RESUMES="${CODEX_RESUMES:-3}"
CODEX_USAGE_MAX_WAIT="${CODEX_USAGE_MAX_WAIT:-43200}"
CODEX_USAGE_MARGIN="${CODEX_USAGE_MARGIN:-120}"
CODEX_USAGE_RETRY="${CODEX_USAGE_RETRY:-1800}"

# True if the file contains Codex's capacity error (from byte offset $2 on, default the whole file).
codex_at_capacity() {
    tail -c +"$((${2:-0} + 1))" "$1" 2>/dev/null | grep -q 'Selected model is at capacity'
}

# If the file (from byte offset $2 on) contains Codex's usage-limit error ("You've hit your usage limit. … try again
# at 3:20 PM."), print the seconds until that reset time plus CODEX_USAGE_MARGIN (a time of day already past means
# tomorrow; an unreadable time gives CODEX_USAGE_RETRY). Fails if there is no such error.
codex_usage_limit_wait() {
    local msg at target now
    msg="$(tail -c +"$((${2:-0} + 1))" "$1" 2>/dev/null | grep -o '^ERROR: You.\{1,3\}ve hit your usage limit.*' | tail -n 1)"
    [[ -n "$msg" ]] || return 1
    now=$(date +%s)
    at="$(sed -n 's/.*try again at \(.*\)$/\1/p' <<< "$msg" | sed 's/\.\s*$//; s/\([0-9]\)\(st\|nd\|rd\|th\)\b/\1/g')"
    if [[ -n "$at" ]] && target=$(date -d "$at" +%s 2>/dev/null); then
        ((target > now)) || target=$((target + 86400))
        echo $((target - now + CODEX_USAGE_MARGIN))
    else
        echo "$CODEX_USAGE_RETRY"
    fi
}

# codex_exec <log> <codex exec args...>  (prompt on stdin)
# Runs `codex exec -m CODEX_MODEL`, appending its output to <log> (may be /dev/stderr). If it fails because the
# model is at capacity, waits CODEX_CAPACITY_WAIT s and runs the same prompt once more with CODEX_FALLBACK_MODEL.
# For fresh, short sessions (ranking, writers); the orchestrator resumes its session instead (orchestrate.sh).
codex_exec() {
    local log="$1" prompt out status
    shift
    prompt="$(cat)"
    out="$(mktemp)"
    "$CODEX" exec -m "$CODEX_MODEL" "$@" <<< "$prompt" 2>&1 | tee "$out" >> "$log"
    status=${PIPESTATUS[0]}
    if ((status != 0)) && codex_at_capacity "$out"; then
        echo "codex: $CODEX_MODEL at capacity, retrying in ${CODEX_CAPACITY_WAIT}s with $CODEX_FALLBACK_MODEL" |
            tee -a "$log" >&2
        sleep "$CODEX_CAPACITY_WAIT"
        "$CODEX" exec -m "$CODEX_FALLBACK_MODEL" "$@" <<< "$prompt" >> "$log" 2>&1
        status=$?
    fi
    rm -f "$out"
    return "$status"
}
