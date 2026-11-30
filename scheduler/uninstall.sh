#!/usr/bin/env bash
# Remove the systemd user units (timer + dashboard). Leaves the project,
# .venv, .env and output/ untouched. Re-install with ./setup.sh.
set -uo pipefail
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
systemctl --user disable --now jobscraper.timer jobscraper-dashboard.socket 2>/dev/null
systemctl --user stop jobscraper.service jobscraper-dashboard.service 2>/dev/null
rm -f "$UNIT_DIR"/jobscraper.service "$UNIT_DIR"/jobscraper.timer \
      "$UNIT_DIR"/jobscraper-dashboard.socket "$UNIT_DIR"/jobscraper-dashboard.service
systemctl --user daemon-reload
systemctl --user reset-failed 2>/dev/null
echo "Removed the Get a Job Bro timer and dashboard units."
