#!/usr/bin/env bash
# Master CV review: a read-only Claude agent proposes CV Changes for the skills section of the Master CV,
# master-cv-review checks them (failed checks go back to the same session, at most 2 fix rounds) and writes
# logs/master_cv/review.md (CV Changes ticked, "apply to Master CV" unticked), CV_diff.pdf and keyword_score.json.
# The owner unticks unwanted changes and ticks "apply to Master CV"; the review-actions watcher then backs up and
# replaces resources/cv/CV.tex and resources/CV.pdf.
#   master_cv.sh
# stdout: the CheckReport of master-cv-review; exit 0 review written, 1 checks still failed after the fix rounds,
# 3 the agent or master-cv-review failed.
set -uo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
max_fix_rounds=2
cd "$root" || exit 3
out_dir="logs/master_cv"
mkdir -p "$out_dir"
proposal="$out_dir/proposal.json"
# shellcheck source=scripts/claude.sh
source scripts/claude.sh
schema="$(uv run python -c 'import json, bot.model._cv as c; print(json.dumps(c.CVChanges.model_json_schema()))')" \
    || exit 3
session=""

run_agent() {  # [--resume ID] prompt; prints the agent's JSON answer, fails with the agent's exit code
    # The prompt goes first: --add-dir, --tools and --allowedTools take every following value up to the next flag.
    claude_run "$@" --output-format json --json-schema "$schema" --add-dir "$root/data" --add-dir "$root/resources" \
        --add-dir "$root/config" --tools Read Grep Glob --allowedTools Read Grep Glob | tee -a "$out_dir/agent.log"
    return "${PIPESTATUS[0]}"
}

read_answer() {  # sets session and writes the proposal; fails if the agent gave no structured answer
    session="$(jq -r '.session_id // empty' <<<"$answer" 2>/dev/null)"
    if ! jq -e '.structured_output.changes' <<<"$answer" >/dev/null 2>&1; then
        echo "the agent gave no structured answer, see $out_dir/agent.log" >&2
        exit 3
    fi
    jq '.structured_output' <<<"$answer" > "$proposal"
}

if ! answer="$(run_agent "$(cat orchestrator/master_cv_prompt.md)

Repository root: $root")"; then
    echo "the agent failed, see $out_dir/agent.log" >&2
    exit 3
fi
read_answer

for ((round = 0; ; round++)); do
    report="$(uv run master-cv-review --proposal "$proposal")"
    check_status=$?
    echo "$report"
    ((check_status == 0)) && exit 0
    # Failed checks: exit 1 with a CheckReport that names errors. Anything else (a crash also exits 1) stops here.
    if ((check_status != 1)) || ! jq -e '.errors | length > 0' <<<"$report" >/dev/null 2>&1; then
        echo "master-cv-review failed (exit $check_status)" >&2
        exit 3
    fi
    ((round >= max_fix_rounds)) && exit 1
    if [[ -z "$session" ]]; then
        echo "the agent's answer has no session_id, so the fix round can't resume it, see $out_dir/agent.log" >&2
        exit 3
    fi
    if ! answer="$(run_agent --resume "$session" "master-cv-review rejected the CV Changes (fix round $((round + 1)) of $max_fix_rounds). Fix exactly the errors below, change nothing else, then answer again with the JSON result.

$report")"; then
        echo "the agent failed in fix round $((round + 1)), see $out_dir/agent.log" >&2
        exit 3
    fi
    read_answer
done
