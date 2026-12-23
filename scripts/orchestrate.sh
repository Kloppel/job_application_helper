#!/usr/bin/env bash
# Pipeline entry point: starts (or resumes) the Claude orchestrator session for one run.
#   scripts/orchestrate.sh [--days N]          new run over the last N days (default 1)
#   scripts/orchestrate.sh --resume RUN_ID     continue a crashed/stopped run (same session, same date)
#   scripts/orchestrate.sh --run-id RUN_ID     new run under this id (daily-run sets it to find its report)
# A run stopped by the account's usage limit is resumed automatically at the reset time (scripts/claude.sh).
# Exit code: the orchestrator's if it is not 0, else the one of write-verification-log (1 = run not passed).
# The readable log of the latest run is pipeline_<run id>.log in the repository root (a hard link of
# logs/runs/<run id>/pipeline.log): start line, verification block, exit code.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

days=1
resume=""
new_run_id=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --days) days="$2"; shift 2 ;;
        --resume) resume="$2"; shift 2 ;;
        --run-id) new_run_id="$2"; shift 2 ;;
        *) echo "usage: orchestrate.sh [--days N] [--resume RUN_ID | --run-id RUN_ID]" >&2; exit 64 ;;
    esac
done
[[ "$days" =~ ^[1-9][0-9]*$ ]] || { echo "orchestrate: --days needs a positive integer, got '$days'" >&2; exit 64; }
[[ -z "$resume" || -z "$new_run_id" ]] || { echo "orchestrate: --resume and --run-id exclude each other" >&2; exit 64; }

# One run at a time (scheduled or by hand). mkdir is atomic; a lock whose process is gone is stale and taken over.
lock="logs/run.lock"
run_in_progress() {
    echo "orchestrate: run in progress (pid $(cat "$lock/pid" 2>/dev/null || echo unknown)); not starting a second one" >&2
    exit 75
}
mkdir -p logs
if ! mkdir "$lock" 2>/dev/null; then
    lock_pid="$(cat "$lock/pid" 2>/dev/null || true)"
    if [[ -n "$lock_pid" ]] && kill -0 "$lock_pid" 2>/dev/null; then
        run_in_progress
    fi
    rm -rf "$lock"
    # Another start may take over the same stale lock between rm and mkdir.
    mkdir "$lock" 2>/dev/null || run_in_progress
fi
echo $$ > "$lock/pid"
pipeline_log=""
finish() {
    local code=$?
    [[ -z "$pipeline_log" ]] || echo "=== run $run_id ended $(date '+%F %T') | exit code $code ===" >> "$pipeline_log"
    rm -rf "$lock"
}
trap finish EXIT

if [[ -n "$resume" ]]; then
    run_id="$resume"
    run_dir="logs/runs/$run_id"
    [[ -f "$run_dir/session_id" ]] || { echo "no session_id in $run_dir" >&2; exit 64; }
    # report.json is rewritten after every stage, so it can't tell a finished run; this marker can.
    [[ ! -f "$run_dir/finished" ]] || { echo "orchestrate: run $run_id already finished" >&2; exit 64; }
    session_id="$(cat "$run_dir/session_id")"
    run_date="$(cat "$run_dir/date")"
    days="$(cat "$run_dir/days")"
    run_event="resumed"
    run_kind="resume"
else
    run_id="${new_run_id:-$(date +%Y%m%dT%H%M%S)}"
    run_dir="logs/runs/$run_id"
    mkdir -p "$run_dir"
    session_id="$(uuidgen | tr '[:upper:]' '[:lower:]')"
    run_date="$(date +%F)"
    echo "$session_id" > "$run_dir/session_id"
    echo "$run_date" > "$run_dir/date"
    echo "$days" > "$run_dir/days"
    run_event="started"
    run_kind="new"
fi

# Only the latest run's log stays in the root; the hard link makes every append land in the run's copy as well.
# It is written before uv sync, so a failing sync still leaves the log with its exit code.
pipeline_log="$run_dir/pipeline.log"
rm -f pipeline_*.log
touch "$pipeline_log"
ln -f "$pipeline_log" "pipeline_$run_id.log"
echo "=== run $run_id $run_event $(date '+%F %T') | date $run_date | days $days | $run_kind ===" >> "$pipeline_log"

uv sync --locked

source scripts/claude.sh
schema="$(uv run python -c 'import json; import bot.model._run_report as r; print(json.dumps(r.RunReport.model_json_schema(), indent=2))')"
# The orchestrator needs the shell, files and web search and runs unattended: exactly these tools are offered and
# pre-approved (no bypassPermissions, so deny rules in the Claude settings still apply). Its prompt confines writes
# to the run directory.
agent_tools="Bash,Read,Write,Edit,Grep,Glob,WebSearch,WebFetch"
agent_args=(
    --tools "$agent_tools"
    --allowedTools "$agent_tools"
    --output-format stream-json --verbose
)

status=0
if [[ -n "$resume" ]]; then
    echo "resuming run $run_id (session $session_id, date $run_date)" | tee -a "$run_dir/orchestrator.log"
    claude_run --resume "$session_id" "${agent_args[@]}" \
        "The run was interrupted. Read $run_dir/report.json (your progress so far) and the log files in $run_dir, then continue with the first stage that is not finished. Same date ($run_date), same rules." \
        >> "$run_dir/orchestrator.log" 2>&1 || status=$?
else
    prompt="$(cat orchestrator/orchestrator_prompt.md)

## This run

- date D: $run_date
- days N: $days
- run directory: $run_dir
- repository root (working directory): $root

## RunReport JSON schema (report.json must validate against it)

\`\`\`json
$schema
\`\`\`"
    echo "run $run_id (session $session_id, date $run_date, days $days)" | tee "$run_dir/orchestrator.log"
    claude_run --session-id "$session_id" "${agent_args[@]}" "$prompt" \
        >> "$run_dir/orchestrator.log" 2>&1 || status=$?
fi

# Account usage limit: wait for the reset the CLI names (at most CLAUDE_USAGE_MAX_WAIT) and resume the same
# session (context kept, background tools keep running). Only the log written since the last attempt is checked.
offset=0
for ((attempt = 1; status != 0 && attempt <= CLAUDE_RESUMES; attempt++)); do
    wait_s="$(claude_usage_limit_wait "$run_dir/orchestrator.log" "$offset")" || break
    if ((wait_s > CLAUDE_USAGE_MAX_WAIT)); then
        echo "orchestrate: usage limit resets in $((wait_s / 60)) min (> CLAUDE_USAGE_MAX_WAIT); giving up" \
            | tee -a "$run_dir/orchestrator.log" "$pipeline_log"
        break
    fi
    # GNU date (Linux/WSL) takes -d @epoch, BSD date (macOS) -r epoch.
    resume_at="$(date -d "@$(($(date +%s) + wait_s))" '+%F %H:%M' 2>/dev/null || date -r "$(($(date +%s) + wait_s))" '+%F %H:%M')"
    echo "orchestrate: usage limit reached; resuming session $session_id at $resume_at" \
        "(resume $attempt/$CLAUDE_RESUMES)" | tee -a "$run_dir/orchestrator.log" "$pipeline_log"
    sleep "$wait_s"
    offset="$(wc -c < "$run_dir/orchestrator.log" | tr -d " ")"
    status=0
    claude_run --resume "$session_id" "${agent_args[@]}" \
        "Your previous turn was cut off by the Claude usage limit. Continue this run exactly where you stopped: check background tools with scripts/bg.sh wait (they kept running), do not repeat stages or writers that already finished, and end with the final report.json as before. A tool that failed only because of the usage limit (see the end of its log) does not count as an attempt: run it again." \
        >> "$run_dir/orchestrator.log" 2>&1 || status=$?
done

if [[ $status -eq 0 ]]; then
    touch "$run_dir/finished"
else
    echo "orchestrator exited with $status; continue with: scripts/orchestrate.sh --resume $run_id" \
        | tee -a "$pipeline_log" >&2
fi
log_status=0
# pipefail: the pipeline's status is write-verification-log's, not tee's.
uv run write-verification-log --run-dir "$run_dir" --date "$run_date" | tee -a "$pipeline_log" || log_status=$?
exit $((status != 0 ? status : log_status))
