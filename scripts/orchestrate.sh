#!/usr/bin/env bash
# Entry point of the pipeline: starts the Codex orchestrator (see orchestrator/orchestrator_prompt.md).
# Usage: scripts/orchestrate.sh [--days N]   (N = how many days back to collect postings, default 1; e.g. 7 for a week)
#        scripts/orchestrate.sh --resume RUN_ID   (continue a crashed/stopped run's Codex session, e.g. after the
#                                                 usage limit; waits for the reset time named in its log)
set -euo pipefail

DAYS=1
RESUME_ID=""
usage() { echo "usage: $0 [--days N] | --resume RUN_ID" >&2; exit 64; }
while (($#)); do
    case "$1" in
        --days) DAYS="${2:-}"; shift 2 || shift ;;
        --days=*) DAYS="${1#--days=}"; shift ;;
        --resume) RESUME_ID="${2:-}"; shift 2 || shift; [[ -n "$RESUME_ID" ]] || usage ;;
        *) usage ;;
    esac
done
[[ "$DAYS" =~ ^[1-9][0-9]*$ ]] || { echo "orchestrate: --days needs a positive integer, got '$DAYS'" >&2; exit 64; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/codex.sh"
cd "$ROOT"

if [[ -n "$RESUME_ID" ]]; then
    RUN_ID="$RESUME_ID"
    RUN_DIR="logs/runs/$RUN_ID"
    [[ -s "$RUN_DIR/orchestrator.log" ]] || { echo "orchestrate: $RUN_DIR/orchestrator.log not found" >&2; exit 64; }
    [[ ! -s "$RUN_DIR/report.json" ]] || { echo "orchestrate: $RUN_ID already finished ($RUN_DIR/report.json)" >&2; exit 64; }
    DAY="$(sed -n 's/^- Date: //p' "$RUN_DIR/orchestrator.log" | head -n 1)"
    [[ -n "$DAY" ]] || DAY="${RUN_ID%%_*}"
else
    RUN_ID="$(date +%Y-%m-%d_%H%M%S)"
    DAY="$(date -I)"
    RUN_DIR="logs/runs/$RUN_ID"
    mkdir -p "$RUN_DIR"
fi

# Make sure the Windows Python environment matches uv.lock before any stage runs.
scripts/uv.sh sync --locked --quiet

# The orchestrator may fail or be stopped; the verification log is written in any case (no set -e from here).
set +e
if [[ -n "$RESUME_ID" ]]; then
    codex_status=1  # continue below, as after a crash
    echo "orchestrate: resuming run $RUN_ID (date $DAY)" | tee -a "$RUN_DIR/orchestrator.log"
else
    {
        cat orchestrator/orchestrator_prompt.md
        printf '\n# This run\n\n- Run ID: %s\n- Run directory: %s\n- Date: %s\n- Lookback: %s day(s)\n' \
            "$RUN_ID" "$RUN_DIR" "$DAY" "$DAYS"
    } | "$CODEX" exec \
        -m "$CODEX_MODEL" \
        --cd "$ROOT" \
        `# Full access is required: Codex's sandbox blocks the WSL interop socket, so uv.exe/Chrome can't start.` \
        `# The orchestrator prompt restricts writes to the run directory.` \
        --sandbox danger-full-access \
        `# Live web search, used to find employer postings for jobs without a description (Stage 2f).` \
        -c 'web_search="live"' \
        --output-schema orchestrator/run_report.schema.json \
        -o "$RUN_DIR/report.json" \
        - 2>&1 | tee "$RUN_DIR/orchestrator.log"
    codex_status=${PIPESTATUS[1]}
fi

# Resume the same session (all context kept, background tools keep running) instead of losing the run:
# - model at capacity: after CODEX_CAPACITY_WAIT with the fallback model;
# - account usage limit: at the reset time Codex names (at most CODEX_USAGE_MAX_WAIT), with the normal model;
# - --resume: whatever stopped the run (the whole log is checked; otherwise resume right away).
# Only the log written since the last attempt is checked.
offset=0
for ((resume = 1; resume <= CODEX_RESUMES; resume++)); do
    ((codex_status != 0)) || break
    if wait_s="$(codex_usage_limit_wait "$RUN_DIR/orchestrator.log" "$offset")"; then
        why="the Codex usage limit was reached" model="$CODEX_MODEL"
        if ((wait_s > CODEX_USAGE_MAX_WAIT)); then
            echo "orchestrate: usage limit resets in $((wait_s / 60)) min (> CODEX_USAGE_MAX_WAIT); giving up." \
                "Continue later with: scripts/orchestrate.sh --resume $RUN_ID" | tee -a "$RUN_DIR/orchestrator.log"
            break
        fi
    elif codex_at_capacity "$RUN_DIR/orchestrator.log" "$offset"; then
        why="the model was at capacity" model="$CODEX_FALLBACK_MODEL" wait_s="$CODEX_CAPACITY_WAIT"
    elif [[ -n "$RESUME_ID" && "$offset" == 0 ]]; then
        why="the run was stopped" model="$CODEX_MODEL" wait_s=0
    else
        break
    fi
    session="$(sed -n 's/^session id: //p' "$RUN_DIR/orchestrator.log" | head -n 1)"
    [[ -n "$session" ]] || break
    echo "orchestrate: $why; resuming session $session with $model at $(date -d "+$wait_s sec" '+%Y-%m-%d %H:%M')" \
        "(resume $resume/$CODEX_RESUMES)" | tee -a "$RUN_DIR/orchestrator.log"
    sleep "$wait_s"
    offset=$(stat -c %s "$RUN_DIR/orchestrator.log")
    printf '%s\n' \
        "Your previous turn was cut off because $why. Continue this run exactly where you" \
        "stopped: check the state of background tools with scripts/bg.sh wait (they kept running), do not repeat" \
        "stages or writers that already finished, and end with the final report as before. A tool that failed only" \
        "because of the Codex usage limit or model capacity (see the end of its log) does not count as an attempt:" \
        "run it again." |
        "$CODEX" exec resume "$session" \
            -m "$model" \
            -c 'sandbox_mode="danger-full-access"' \
            -c 'web_search="live"' \
            --output-schema orchestrator/run_report.schema.json \
            -o "$RUN_DIR/report.json" \
            - 2>&1 | tee -a "$RUN_DIR/orchestrator.log"
    codex_status=${PIPESTATUS[1]}
done

# Supervisor log (AGENTS.md §6): every check of this run + run summary -> data/jobs/<D>/verification.log
echo
scripts/uv.sh run --quiet write-verification-log --run-dir "$RUN_DIR" --date "$DAY" | tr -d '\r'
log_status=${PIPESTATUS[0]}
echo "Report: $RUN_DIR/report.json"
((codex_status == 0 && log_status == 0))
