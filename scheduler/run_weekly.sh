#!/usr/bin/env bash
# Weekly job-hunt run with start/finish notifications.
# Called by the systemd user timer (jobscraper.timer); can also be run by hand:
#   ./scheduler/run_weekly.sh
set -uo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

# systemd user services start with a minimal PATH; the `claude` CLI lives here.
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"

# NTFY_TOPIC lives in .env (gitignored). Only that one value is read here.
NTFY_TOPIC="$(grep -E '^NTFY_TOPIC=' .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d '"' || true)"

LOG_DIR="$PROJECT_DIR/output/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/run-$(date +%Y-%m-%d_%H-%M).log"

# notify <title> <message> [priority] [tags]
# Messages are deliberately generic (counts/status only): ntfy.sh is a public server.
notify() {
  local title="$1" msg="$2" prio="${3:-default}" tags="${4:-briefcase}"
  notify-send --app-name="Get a Job Bro" "$title" "$msg" 2>/dev/null || true
  if [[ -n "$NTFY_TOPIC" ]]; then
    curl -fsS --max-time 15 \
      -H "Title: $title" -H "Priority: $prio" -H "Tags: $tags" \
      -d "$msg" "https://ntfy.sh/$NTFY_TOPIC" >/dev/null 2>&1 || true
  fi
}

DASHBOARD_URL="http://getajobbro.localhost:8765"

# With jobscraper-dashboard.socket installed, systemd starts the dashboard on
# the first visit to the URL, so nothing needs starting here. Without it, start
# the server detached so it outlives this script.
start_dashboard() {
  systemctl --user is-active --quiet jobscraper-dashboard.socket 2>/dev/null && return 0
  curl -fsS --max-time 3 -o /dev/null http://127.0.0.1:8765/ 2>/dev/null && return 0
  setsid nohup .venv/bin/python server.py >>"$LOG_DIR/server.log" 2>&1 < /dev/null &
  sleep 2
}

# Don't let two runs overlap (e.g. a manual run during the scheduled one).
exec 9>"$PROJECT_DIR/output/.run.lock"
if ! flock -n 9; then
  notify "Get a Job Bro · run skipped" "Another run is already in progress." default warning
  exit 0
fi

notify "Get a Job Bro · hunt started" "Weekly job search started at $(date +%H:%M)." low hourglass_flowing_sand

START=$SECONDS
.venv/bin/python agent.py >"$LOG" 2>&1
CODE=$?
MINS=$(( (SECONDS - START) / 60 ))

if [[ $CODE -eq 0 ]] && grep -q '^Done!' "$LOG"; then
  SUMMARY="$(grep -E '^Done!' "$LOG" | tail -1)"
  COST="$(grep -oE 'Cost — \$[0-9.]+' "$LOG" | tail -1 || true)"
  if start_dashboard; then HINT="Review on your laptop: $DASHBOARD_URL"; else HINT="Run python server.py to review."; fi
  notify "Get a Job Bro · hunt finished" "$SUMMARY (${MINS} min${COST:+, $COST}). $HINT" high white_check_mark
else
  notify "Get a Job Bro · run FAILED" "Exit code $CODE after ${MINS} min. Check output/logs/$(basename "$LOG")." urgent rotating_light
fi
exit $CODE
