#!/usr/bin/env bash
# Stage 3: start the ranking agent (Codex, read-only) for one day, then check its output.
#
#   scripts/rank.sh <YYYY-MM-DD> [log file]
#
# Writes data/jobs/<D>/ranking.json (schema: orchestrator/ranking.schema.json; the agent's raw answer is kept as
# ranking.agent.json) and prints the select-ranking / verify-ranking JSON.
# Exit code: 0 ranking valid, 1 verification failed, 3 Codex failed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/codex.sh"
DAY="${1:?usage: rank.sh <YYYY-MM-DD> [log file]}"
LOG="${2:-/dev/stderr}"
OUT="data/jobs/$DAY/ranking.json"

cd "$ROOT"
[[ -f "data/jobs/$DAY/raw_jobs.json" ]] || { echo "data/jobs/$DAY/raw_jobs.json not found" >&2; exit 3; }

{
    cat orchestrator/ranking_prompt.md
    printf '\n# This run\n\n- Date D: %s\n' "$DAY"
} | codex_exec "$LOG" \
    --cd "$ROOT" \
    `# The ranking agent only reads files.` \
    --sandbox read-only \
    --output-schema orchestrator/ranking.schema.json \
    -o "$OUT.tmp" \
    - || { echo "codex exec failed (log: $LOG)" >&2; exit 3; }

# Keep the agent's own answer; select-ranking re-applies the selection rule (top_n, R&D minimum, region groups) to
# its top + reserve, drops jobs already known to be closed/stale, and prints the verify-ranking JSON.
cp "$OUT.tmp" "data/jobs/$DAY/ranking.agent.json"
mv "$OUT.tmp" "$OUT"
scripts/uv.sh run select-ranking --date "$DAY" --drop-unavailable
