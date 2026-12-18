# shellcheck shell=bash
# Shared Claude CLI settings. Sourced by rank.sh, write_application.sh and orchestrate.sh.
# Models are aliases of the Claude CLI; --fallback-model takes over when the main model is overloaded.
#
#   CLAUDE_RESUMES         orchestrator only: how often a stopped session is resumed (default 3)
#   CLAUDE_USAGE_MAX_WAIT  orchestrator only: longest wait (s) for the account's usage limit to reset (default 12 h)
#   CLAUDE_USAGE_MARGIN    seconds added to the reset time the CLI names (default 120)
#   CLAUDE_USAGE_RETRY     wait (s) if the reset time can't be read (default 1800)
CLAUDE_BIN="${CLAUDE_BIN:-$(command -v claude)}"
CLAUDE_MODEL="${CLAUDE_MODEL:-opus}"
CLAUDE_FALLBACK_MODEL="${CLAUDE_FALLBACK_MODEL:-sonnet}"
CLAUDE_RESUMES="${CLAUDE_RESUMES:-3}"
CLAUDE_USAGE_MAX_WAIT="${CLAUDE_USAGE_MAX_WAIT:-43200}"
CLAUDE_USAGE_MARGIN="${CLAUDE_USAGE_MARGIN:-120}"
CLAUDE_USAGE_RETRY="${CLAUDE_USAGE_RETRY:-1800}"

claude_run() {
    "$CLAUDE_BIN" -p --model "$CLAUDE_MODEL" --fallback-model "$CLAUDE_FALLBACK_MODEL" "$@"
}

# claude_usage_limit_wait LOG [OFFSET]
# If the stream-json log (from byte OFFSET on) shows the account's usage limit, print the seconds until the reset
# plus CLAUDE_USAGE_MARGIN; fails if it doesn't. The CLI reports the limit as a `rate_limit_event` with
# status "rejected" and `resetsAt` (Unix seconds); the result line only has a local time ("You've hit your
# session limit · resets 3pm (Europe/Berlin)"), so without the event the wait is CLAUDE_USAGE_RETRY.
claude_usage_limit_wait() {
    local log_text resets_at now
    log_text="$(tail -c +"$((${2:-0} + 1))" "$1" 2>/dev/null)"
    resets_at="$(jq -Rr 'fromjson? | select(.type == "rate_limit_event" and .rate_limit_info.status == "rejected")
        | .rate_limit_info.resetsAt // 0' <<<"$log_text" | tail -n 1)"
    if [[ -z "$resets_at" ]]; then
        grep -q "You've hit your" <<<"$log_text" || return 1
        resets_at=0
    fi
    if ((resets_at == 0)); then
        echo "$CLAUDE_USAGE_RETRY"
        return 0
    fi
    now="$(date +%s)"
    echo $((resets_at > now ? resets_at - now + CLAUDE_USAGE_MARGIN : CLAUDE_USAGE_MARGIN))
}
