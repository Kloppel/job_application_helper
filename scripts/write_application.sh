#!/usr/bin/env bash
# Stage 4 for one ranked job: folder + template, a fresh writer agent (Codex), compile + check, merged PDF.
#
#   scripts/write_application.sh <YYYY-MM-DD> <rank> [run dir]
#
# 1. prepare-application  -> applications/<D>/<Company>_<Position>/ (job_posting.json, MotLet_*.tex, documents)
# 2. writer agent         -> codex exec in that folder (workspace-write: it can only write there), fresh context
# 3. build_letter.sh      -> latexmk + check-letter; on failure the writer is started again with the errors
#                            (at most MAX_FIX_ROUNDS times)
# 4. finish-application   -> Application_<name>_merged.pdf (+ _compressed.pdf if > 5 MB), folder checks
#
# Agent logs and JSON results go to the run dir (default logs/runs/manual_<D>). The last line printed is the
# finish-application JSON. Exit code: 0 ok, 1 letter or folder check failed, 3 agent/setup failure.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/codex.sh"
DAY="${1:?usage: write_application.sh <YYYY-MM-DD> <rank> [run dir]}"
RANK="${2:?usage: write_application.sh <YYYY-MM-DD> <rank> [run dir]}"
MAX_FIX_ROUNDS=2

cd "$ROOT" || exit 3
RUN_DIR="${3:-logs/runs/manual_$DAY}"
mkdir -p "$RUN_DIR"
# absolute, so it works from the application folder (codex --cd) and with an absolute run dir argument
RUN_DIR="$(realpath "$RUN_DIR")"
TAG="$RUN_DIR/writer_$RANK"

# Windows Python prints CRLF line endings
prep="$(scripts/uv.sh run --quiet prepare-application --date "$DAY" --rank "$RANK" | tr -d '\r')" ||
    { echo "$prep" >&2; exit 3; }
echo "$prep" > "$TAG.prepare.json"
FOLDER="$(sed -n 's/^  "folder": "\(.*\)",$/\1/p' <<< "$prep")"
[[ -n "$FOLDER" && -d "$FOLDER" ]] || { echo "prepare-application gave no folder: $prep" >&2; exit 3; }
echo "application folder: $FOLDER" >&2

run_writer() {  # $1 = round, $2 = check output of the previous round (empty in round 0)
    {
        cat orchestrator/writer_prompt.md
        printf '\n# This application\n\n- Folder: %s\n- Date: %s, rank %s\n' "$FOLDER" "$DAY" "$RANK"
        if [[ -n "$2" ]]; then
            printf '\n# Fix round %s\n\nThe compiled letter failed the automatic check. Fix every error below in the .tex file\n' "$1"
            printf '(and anything else you notice), keep everything that was fine, and give the final JSON again.\n\n```\n%s\n```\n' "$2"
        fi
    } | codex_exec "$TAG.log" \
        --cd "$ROOT/$FOLDER" \
        `# The writer may only write inside the application folder; it reads profile/template from the repo.` \
        --sandbox workspace-write \
        `# Web search: employer address / application instructions (company name + title only).` \
        -c 'web_search="live"' \
        --output-schema "$ROOT/orchestrator/writer.schema.json" \
        -o "$TAG.json" \
        -
}

check=""
for ((round = 0; round <= MAX_FIX_ROUNDS; round++)); do
    echo "writer round $round" >&2
    run_writer "$round" "$check" || { echo "codex exec failed (log: $TAG.log)" >&2; exit 3; }
    check="$(scripts/build_letter.sh "$FOLDER" 2>&1)"
    status=$?
    echo "$check" > "$TAG.check_$round.json"
    ((status == 0)) && break
    echo "letter check failed (round $round)" >&2
done
if ((status != 0)); then
    echo "$check"
    exit 1
fi

# Windows Python needs a Windows path for files outside the repo (e.g. a run dir under /tmp)
scripts/uv.sh run --quiet finish-application "$FOLDER" --writer-json "$(wslpath -w "$TAG.json")" | tee "$TAG.finish.json"
exit "${PIPESTATUS[0]}"
