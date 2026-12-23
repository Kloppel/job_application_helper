#!/usr/bin/env bash
# Idempotent macOS setup: Python environment, external tools, bot Chrome profile, personal-data templates.
#   scripts/setup.sh                       setup and checks
#   scripts/setup.sh --install-schedule    daily run at 06:00 (launchd) + wake at 05:55 (pmset, asks for sudo)
#                                          + Review File watcher (launchd)
#   scripts/setup.sh --uninstall-schedule  remove all three again
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

# Neutral label: it shows up under "Login Items & Extensions" in the System Settings.
label="local.pipeline.daily"
plist="$HOME/Library/LaunchAgents/$label.plist"
review_label="local.pipeline.review"
review_plist="$HOME/Library/LaunchAgents/$review_label.plist"
case "${1:-}" in
    --install-schedule)
        mkdir -p "$(dirname "$plist")" logs
        # launchd starts jobs with a bare PATH: keep the one of this shell (uv, claude, latexmk, jq).
        # StartCalendarInterval runs a time missed during sleep once on wake; RunAtLoad catches up after a
        # power-off at login. daily-run itself starts at most one run per day and none before 06:00.
        cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$label</string>
    <key>ProgramArguments</key>
    <array>
        <string>$(command -v uv)</string><string>run</string><string>--project</string><string>$root</string>
        <string>daily-run</string><string>--root</string><string>$root</string>
        <string>--not-before</string><string>06:00</string>
    </array>
    <key>WorkingDirectory</key><string>$root</string>
    <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH</string></dict>
    <key>StartCalendarInterval</key><dict><key>Hour</key><integer>6</integer><key>Minute</key><integer>0</integer></dict>
    <key>RunAtLoad</key><true/>
    <key>StandardOutPath</key><string>$root/logs/daily.log</string>
    <key>StandardErrorPath</key><string>$root/logs/daily.log</string>
</dict>
</plist>
EOF
        # A click on the end-of-run notification opens the results only through terminal-notifier.
        if command -v brew >/dev/null; then
            brew install terminal-notifier
        else
            echo "WARNING  no Homebrew: install terminal-notifier by hand, else a click on the notification opens nothing" >&2
        fi
        # With notifications off, terminal-notifier prints "Notifications are not allowed ..." and exits 3 or
        # even 0, and the end-of-run notification never shows.
        if command -v terminal-notifier >/dev/null \
            && { ! notifier_output="$(terminal-notifier -title Pipeline -message "Test: notifications work" -group pipeline 2>&1)" \
                || [[ "$notifier_output" == *"not allowed"* ]]; }; then
            echo "WARNING  terminal-notifier can't show notifications: allow them in System Settings → Notifications → terminal-notifier → Allow Notifications" >&2
        fi
        # The Review Files of the last 7 days live in changing day folders, which WatchPaths can't follow;
        # review-actions checks them every 5 s and acts only on new ticks.
        cat > "$review_plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$review_label</string>
    <key>ProgramArguments</key>
    <array>
        <string>$(command -v uv)</string><string>run</string><string>--project</string><string>$root</string>
        <string>review-actions</string><string>--root</string><string>$root</string>
    </array>
    <key>WorkingDirectory</key><string>$root</string>
    <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH</string></dict>
    <key>StartInterval</key><integer>5</integer>
    <key>RunAtLoad</key><true/>
    <key>StandardOutPath</key><string>$root/logs/review.log</string>
    <key>StandardErrorPath</key><string>$root/logs/review.log</string>
</dict>
</plist>
EOF
        for job in "$label:$plist" "$review_label:$review_plist"; do
            launchctl bootout "gui/$(id -u)/${job%%:*}" 2>/dev/null || true
            launchctl bootstrap "gui/$(id -u)" "${job#*:}"
        done
        echo "installed $plist (daily 06:00, log: logs/daily.log)"
        echo "installed $review_plist (Review File watcher, log: logs/review.log)"
        echo "wake at 05:55 needs admin rights (replaces other pmset repeat events):"
        sudo pmset repeat wakeorpoweron MTWRFSU 05:55:00
        exit 0 ;;
    --uninstall-schedule)
        for job in "$label:$plist" "$review_label:$review_plist"; do
            launchctl bootout "gui/$(id -u)/${job%%:*}" 2>/dev/null || true
            rm -f "${job#*:}"
            echo "removed ${job#*:}"
        done
        echo "cancel the 05:55 wake (cancels all pmset repeat events):"
        sudo pmset repeat cancel
        exit 0 ;;
    "") ;;
    *) echo "usage: setup.sh [--install-schedule | --uninstall-schedule]" >&2; exit 64 ;;
esac

missing=0
check() {
    if eval "$2" >/dev/null 2>&1; then echo "ok       $1"; else echo "MISSING  $1 ($3)"; missing=1; fi
}

command -v uv >/dev/null || { echo "uv is missing: brew install uv" >&2; exit 1; }
uv sync --locked

{ read -r chrome_exe; read -r profile_dir; } < <(uv run python -c 'import pathlib; import bot.common._config as c; s = c.Settings.configure_from_toml(path=pathlib.Path("config/settings.toml")).chrome; print(s.exe); print(s.profile_dir)')
check "Google Chrome" "test -x \"$chrome_exe\"" "install Chrome or fix [chrome] exe in config/settings.toml"
check "latexmk" "command -v latexmk" "brew install --cask mactex-no-gui / apt install latexmk texlive-lang-german texlive-fonts-recommended"
check "jq" "command -v jq" "brew install jq / apt install jq"
check "babel-german + lmodern" "PATH=/Library/TeX/texbin:\$PATH kpsewhich ngerman.ldf lmodern.sty" "sudo tlmgr install babel-german lm"
check "claude" "command -v claude" "install Claude Code and log in"
check "humanizer plugin" "claude plugin list --json | jq -e 'any(.[]; (.id | startswith(\"humanizer@\")) and .enabled)'" "claude plugin marketplace add blader/humanizer && claude plugin install humanizer@humanizer"
check "terminal-notifier" "command -v terminal-notifier" "scripts/setup.sh --install-schedule / brew install terminal-notifier"

mkdir -p "$profile_dir"
echo "ok       bot Chrome profile dir: $profile_dir"

[[ -f data/profile.md ]] || { cp data/profile.example.md data/profile.md; echo "created  data/profile.md (fill it in)"; }
[[ -f data/applied.json ]] || { cp data/applied.example.json data/applied.json; echo "created  data/applied.json (replace the examples)"; }

exit $missing
