#!/usr/bin/env bash
# Stage status_mails: mail agent (read-only Claude) -> status_mails.agent.json (read-mail-agent), then
# apply-status-mails.
#   match_mails.sh D
set -euo pipefail

date="$1"
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
source scripts/claude.sh

jobs_dir="data/jobs/$date"
if [[ ! -f "$jobs_dir/status_mails.json" ]]; then
    echo "missing $jobs_dir/status_mails.json (run collect-status-mails first)" >&2
    exit 1
fi

# Without mails there is nothing to match; apply-status-mails then only moves the state on.
mails="$(jq '.mails | length' "$jobs_dir/status_mails.json")"
if ((mails > 0)); then
    # The schema is derived from the model, so it can't drift from what apply-status-mails reads.
    schema="$(uv run python -c 'import json; import bot.model._status_mail as m; print(json.dumps(m.AgentMailMatches.model_json_schema()))')"
    envelope="$(mktemp)"
    trap 'rm -f "$envelope"' EXIT

    sed -e "s/{{DATE}}/$date/g" orchestrator/status_mails_prompt.md \
        | claude_run --output-format json --json-schema "$schema" \
            --tools Read --allowedTools Read > "$envelope"
    uv run read-mail-agent --date "$date" --envelope "$envelope"
fi

uv run apply-status-mails --date "$date"
