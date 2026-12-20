#!/usr/bin/env bash
# Stage 4 for one ranked job: prepare-application, a fresh writer agent, build + check-letter
# (failed checks go back to the same writer session, at most 2 fix rounds), finish-application.
#   write_application.sh D RANK [RUN_DIR]
# Run files (RUN_DIR, default logs/runs/manual_D): writer_<rank>.prepare.json, .log (agent answers),
# .json (writer result), .check_<round>.json, .finish.json.
# stdout: {"folder", "posting_status", "ok", "errors"}; exit 0 ok, 1 letter/folder check failed,
# 3 setup or agent failed, 4 posting closed.
set -uo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
date="$1"
rank="$2"
max_fix_rounds=2
cd "$root" || exit 3
run_dir="${3:-logs/runs/manual_$date}"
mkdir -p "$run_dir"
tag="$(cd "$run_dir" && pwd)/writer_$rank"
# shellcheck source=scripts/claude.sh
source scripts/claude.sh
read_dirs=(--add-dir "$root/data" --add-dir "$root/resources" --add-dir "$root/LaTeX_sample" --add-dir "$root/config")
if [[ -d Motivation_Letters ]]; then read_dirs+=(--add-dir "$root/Motivation_Letters"); fi

folder=""
status="unknown"
session=""

summary() {  # ok errors_json exit_code
    jq -n --arg folder "$folder" --arg status "$status" --argjson ok "$1" --argjson errors "$2" \
        '{folder: $folder, posting_status: $status, ok: $ok, errors: $errors}'
    exit "$3"
}

errors_of() {
    jq -ce '.errors' <<<"$1" 2>/dev/null || echo '["the tool crashed, see stderr"]'
}

run_writer() {  # [--resume ID] prompt
    (cd "$folder" && claude_run --output-format json --json-schema "$schema" "${read_dirs[@]}" \
        --allowedTools Read Write Edit WebFetch WebSearch 'Bash(cp:*)' \
        --permission-mode acceptEdits "$@") | tee -a "$tag.log"
}

read_answer() {  # sets session and status; fails if the agent gave no structured answer
    session="$(jq -r '.session_id // empty' <<<"$answer" 2>/dev/null)"
    status="$(jq -r '.structured_output.posting_status // empty' <<<"$answer" 2>/dev/null)"
    jq -r '.structured_output.notes // .result // empty' <<<"$answer" >&2 2>/dev/null
    if [[ -z "$status" ]]; then
        status="unknown"
        summary false "[\"the writer agent gave no structured answer, see $tag.log\"]" 3
    fi
    jq '.structured_output' <<<"$answer" > "$tag.json"
    if [[ "$status" == "closed" ]]; then
        summary false '["the posting is closed"]' 4
    fi
}

if ! prepared="$(uv run prepare-application --date "$date" --rank "$rank")"; then
    summary false '["prepare-application failed, see stderr"]' 3
fi
echo "$prepared" > "$tag.prepare.json"
folder="$(jq -r .folder <<<"$prepared")"
schema="$(uv run python -c 'import json, bot.model._writer as w; print(json.dumps(w.WriterResult.model_json_schema()))')"
prompt="$(cat orchestrator/writer_prompt.md)

## This application

- Repository root: $root
- Application folder (your working directory): $folder
- Letter: $(jq -r .tex <<<"$prepared")
- Ranking entry: $(jq -c .ranked_job <<<"$prepared")"

answer="$(run_writer "$prompt")"
read_answer

for ((round = 0; ; round++)); do
    check="$(scripts/build_letter.sh "$folder")"
    build_status=$?
    echo "$check" > "$tag.check_$round.json"
    ((build_status == 0)) && break
    if ((round >= max_fix_rounds)); then
        summary false "$(errors_of "$check")" 1
    fi
    answer="$(run_writer --resume "$session" "The letter was compiled and check-letter failed (fix round $((round + 1)) of $max_fix_rounds). Fix the .tex (or requirements.md) so that every error below disappears, change nothing else, then answer again with the JSON result.

$check")"
    read_answer
done

finish="$(uv run finish-application --folder "$folder" --writer-json "$tag.json")"
finish_status=$?
echo "$finish" > "$tag.finish.json"
((finish_status == 0)) && summary true '[]' 0
summary false "$(errors_of "$finish")" 1
