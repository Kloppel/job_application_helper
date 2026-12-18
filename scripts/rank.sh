#!/usr/bin/env bash
# Stage 3: ranking agent (read-only Claude) -> ranking.agent.json, then the selection rule -> ranking.json.
#   rank.sh D [--days N]
set -euo pipefail

date="$1"
shift
days=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --days) days="$2"; shift 2 ;;
        *) echo "unknown argument: $1" >&2; exit 1 ;;
    esac
done

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
source scripts/claude.sh

jobs_dir="data/jobs/$date"
if [[ ! -f "$jobs_dir/raw_jobs.json" ]]; then
    echo "missing $jobs_dir/raw_jobs.json" >&2
    exit 1
fi

# The schema is derived from the model, so it can't drift from what select-ranking reads.
schema="$(uv run python -c 'import json; import bot.model._ranking as r; print(json.dumps(r.AgentRanking.model_json_schema()))')"
envelope="$(mktemp)"
trap 'rm -f "$envelope"' EXIT

# The prompt goes over stdin: --tools takes a variable number of values.
sed -e "s/{{DATE}}/$date/g" -e "s/{{DAYS}}/$days/g" orchestrator/ranking_prompt.md \
    | claude_run --output-format json --json-schema "$schema" \
        --tools Read Grep Glob --allowedTools Read Grep Glob > "$envelope"

uv run python - "$envelope" "$jobs_dir/ranking.agent.json" <<'EOF'
import json
import pathlib
import sys

import bot.model._ranking as r

envelope = json.loads(pathlib.Path(sys.argv[1]).read_text())
if envelope.get("is_error") or envelope.get("structured_output") is None:
    sys.exit(f"ranking agent failed: {envelope.get('subtype')} {str(envelope.get('result'))[:500]}")
answer = r.AgentRanking.model_validate(envelope["structured_output"])
pathlib.Path(sys.argv[2]).write_text(answer.model_dump_json(indent=2))
sys.stderr.write(f"ranking agent: {len(answer.top)} top, {len(answer.reserve)} reserve, {len(answer.excluded)} excluded\n")
EOF

uv run select-ranking --date "$date" --drop-unavailable
