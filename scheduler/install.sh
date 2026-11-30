#!/usr/bin/env bash
# Install (or update) the systemd user units: the weekly timer and the
# on-demand dashboard. Safe to re-run. Usually called by ../setup.sh.
#
#   SCHEDULE="Tue *-*-* 08:00:00" ./scheduler/install.sh
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$DIR/.." && pwd)"
SCHEDULE="${SCHEDULE:-Tue *-*-* 08:00:00}"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

if [[ "$PROJECT_DIR" =~ [[:space:]] ]]; then
  echo "error: the project path contains spaces ($PROJECT_DIR)." >&2
  echo "       systemd unit paths can't contain them unescaped; move the folder and re-run." >&2
  exit 1
fi
if ! systemd-analyze calendar "$SCHEDULE" >/dev/null 2>&1; then
  echo "error: \"$SCHEDULE\" is not a valid systemd calendar spec (e.g. \"Tue *-*-* 08:00:00\")." >&2
  exit 1
fi

render() {  # render <template> <dest>
  local esc_dir esc_sched
  esc_dir=$(printf '%s' "$PROJECT_DIR" | sed 's/[&|\\]/\\&/g')
  esc_sched=$(printf '%s' "$SCHEDULE" | sed 's/[&|\\]/\\&/g')
  sed -e "s|@PROJECT_DIR@|$esc_dir|g" -e "s|@ON_CALENDAR@|$esc_sched|g" "$1" > "$2"
}

mkdir -p "$UNIT_DIR"
chmod +x "$DIR/run_weekly.sh"

# An older install started the dashboard as a one-off transient unit with the
# same name; stop it so the socket can take the port.
systemctl --user stop jobscraper-dashboard.service 2>/dev/null || true

for unit in jobscraper.service jobscraper.timer jobscraper-dashboard.socket jobscraper-dashboard.service; do
  render "$DIR/$unit" "$UNIT_DIR/$unit"
done

systemctl --user daemon-reload
systemctl --user enable --now jobscraper.timer
systemctl --user enable --now jobscraper-dashboard.socket
systemctl --user restart jobscraper-dashboard.socket
