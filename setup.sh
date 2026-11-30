#!/usr/bin/env bash
# Get a Job Bro: one-shot setup for a fresh machine (or a fresh start).
#
# Sets up everything the project needs to run on its own:
#   - Python virtualenv + dependencies
#   - .env (API keys, ntfy topic for phone notifications)
#   - systemd user timer: weekly hunt (default Tuesday 08:00, catches up after sleep)
#   - systemd socket: dashboard at http://getajobbro.localhost:8765 that starts on first visit
#
# Safe to re-run: existing .env values, venv and results are kept.
#
# Usage:
#   ./setup.sh                          interactive setup
#   ./setup.sh --yes                    non-interactive (no prompts; fill .env yourself)
#   ./setup.sh --schedule "Mon *-*-* 19:00:00"
#   ./setup.sh --no-ntfy                skip phone notifications (laptop pop-ups only)
#   ./setup.sh --linger                 also run the timer while you're logged out
#   ./setup.sh --uninstall              remove the timer + dashboard units (keeps your data)
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

SCHEDULE="Tue *-*-* 08:00:00"
INTERACTIVE=1; [[ -t 0 ]] || INTERACTIVE=0
USE_NTFY=1
LINGER=0
DASHBOARD_URL="http://getajobbro.localhost:8765"

# ── output helpers ───────────────────────────────────────
if [[ -t 1 ]]; then B=$'\e[1m'; DIM=$'\e[2m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; N=$'\e[0m'; else B= DIM= G= Y= R= N=; fi
step() { printf '\n%s==>%s %s%s%s\n' "$B" "$N" "$B" "$*" "$N"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; WARNINGS+=("$*"); }
die()  { printf '  %s✗ %s%s\n' "$R" "$*" "$N" >&2; exit 1; }
ask()  { # ask "Question" default(y|n) -> 0 for yes; always "no" when not interactive
  local q="$1" def="${2:-y}" ans
  [[ $INTERACTIVE -eq 1 ]] || return 1   # --yes / no terminal: never do optional extras
  read -r -p "  $q [$([[ $def == y ]] && echo Y/n || echo y/N)] " ans || true
  ans="${ans:-$def}"; [[ $ans =~ ^[Yy] ]]
}
WARNINGS=()

# ── args ─────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --yes|-y)     INTERACTIVE=0 ;;
    --schedule)   SCHEDULE="${2:?--schedule needs a value}"; shift ;;
    --no-ntfy)    USE_NTFY=0 ;;
    --linger)     LINGER=1 ;;
    --uninstall)  exec "$PROJECT_DIR/scheduler/uninstall.sh" ;;
    -h|--help)    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *)            die "unknown option: $1 (see --help)" ;;
  esac
  shift
done

printf '%sGet a Job Bro setup%s  %s%s%s\n' "$B" "$N" "$DIM" "$PROJECT_DIR" "$N"

# ── 1. system requirements ───────────────────────────────
step "Checking system requirements"
[[ "$(uname -s)" == Linux ]] || die "This setup uses systemd, so it needs Linux. (On macOS, run 'python server.py' and use launchd/cron for the weekly run.)"
command -v systemctl >/dev/null || die "systemctl not found: this setup needs systemd."
systemctl --user show-environment >/dev/null 2>&1 || die "No systemd user session. Log in to a desktop or SSH session (not 'su'/'sudo') and re-run."
ok "systemd $(systemctl --version | awk 'NR==1{print $2}') with a user session"

PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY="$c"; break; fi
done
[[ -n "$PY" ]] || die "Python 3.10+ is required (install python3 from your package manager)."
ok "$("$PY" --version)"

for tool in curl flock; do
  command -v "$tool" >/dev/null || die "'$tool' is required (install it from your package manager: curl, util-linux)."
done
ok "curl and flock"

if command -v notify-send >/dev/null; then ok "notify-send (laptop pop-ups)"
else warn "notify-send not found: no laptop pop-ups (install libnotify-bin). Phone notifications still work."; fi

CLAUDE_BIN="$(command -v claude || true)"; [[ -z "$CLAUDE_BIN" && -x "$HOME/.local/bin/claude" ]] && CLAUDE_BIN="$HOME/.local/bin/claude"
if [[ -n "$CLAUDE_BIN" ]]; then ok "claude CLI ($CLAUDE_BIN)"
else warn "claude CLI not found. The hunt needs it: install Claude Code and run 'claude' once to log in."; fi

# ── 2. python environment ────────────────────────────────
step "Python environment"
if [[ ! -x .venv/bin/python ]]; then
  "$PY" -m venv .venv || die "Could not create .venv (on Debian/Ubuntu: sudo apt install python3-venv)."
  ok "created .venv"
else
  ok ".venv already exists"
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
ok "dependencies installed from requirements.txt"

# ── 3. configuration (.env) ──────────────────────────────
step "Configuration (.env)"
if [[ ! -f .env ]]; then
  cp .env.example .env; ok "created .env from .env.example"
else
  ok ".env already exists (keeping your values)"
fi
chmod 600 .env

env_get() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"' || true; }
env_set() {  # env_set KEY VALUE: replace or append, without shell-quoting surprises
  KEY="$1" VALUE="$2" .venv/bin/python - <<'PY'
import os, re
key, value = os.environ["KEY"], os.environ["VALUE"]
path = ".env"
text = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
line = f"{key}={value}"
if re.search(rf"^{re.escape(key)}=.*$", text, flags=re.M):
    text = re.sub(rf"^{re.escape(key)}=.*$", lambda m: line, text, count=1, flags=re.M)
else:
    text = text.rstrip("\n") + ("\n" if text else "") + line + "\n"
open(path, "w", encoding="utf-8").write(text)
PY
}
is_placeholder() { [[ -z "$1" || "$1" == your_* ]]; }

prompt_secret() {  # prompt_secret KEY "description" required(1|0)
  local key="$1" desc="$2" required="$3" cur val
  cur="$(env_get "$key")"
  if ! is_placeholder "$cur"; then ok "$key is set"; return; fi
  if [[ $INTERACTIVE -eq 1 ]]; then
    read -r -s -p "  $desc (Enter to skip): " val || true; echo
    if [[ -n "$val" ]]; then env_set "$key" "$val"; ok "$key saved"; return; fi
  fi
  if [[ $required == 1 ]]; then warn "$key is empty. Add it to .env before the first run."
  else warn "$key is empty (optional)."; fi
}
prompt_secret FIRECRAWL_API_KEY "Firecrawl API key (https://firecrawl.dev)" 1
prompt_secret APIFY_API_TOKEN   "Apify token for LinkedIn (https://console.apify.com/settings/integrations)" 0

if [[ $USE_NTFY -eq 1 ]]; then
  TOPIC="$(env_get NTFY_TOPIC)"
  if [[ -z "$TOPIC" ]]; then
    TOPIC="jobagent-$(head -c 64 /dev/urandom | base64 | tr -dc 'a-z0-9' | head -c 12)"
    env_set NTFY_TOPIC "$TOPIC"; ok "generated a private ntfy topic"
  else
    ok "ntfy topic already set"
  fi
else
  ok "phone notifications skipped (--no-ntfy)"
fi

if [[ -f resume.md ]]; then ok "resume.md found"
else warn "resume.md is missing. Add your resume as markdown in $PROJECT_DIR/resume.md before the first run."; fi
mkdir -p output/logs

# ── 4. systemd units ─────────────────────────────────────
step "Weekly timer + on-demand dashboard"
if ss -ltn 2>/dev/null | grep -q '127.0.0.1:8765 ' && ! systemctl --user is-active --quiet jobscraper-dashboard.socket; then
  die "Port 8765 is already in use by another program. Free it and re-run."
fi
SCHEDULE="$SCHEDULE" "$PROJECT_DIR/scheduler/install.sh"
NEXT="$(systemctl --user show jobscraper.timer -p NextElapseUSecRealtime --value 2>/dev/null || true)"
ok "timer: $SCHEDULE${NEXT:+ (next run: $NEXT)}"
ok "dashboard socket listening on 127.0.0.1:8765"

if [[ $LINGER -eq 1 ]]; then
  if loginctl enable-linger "$USER" 2>/dev/null; then ok "linger enabled: the timer also runs while you're logged out"
  else warn "Could not enable linger (try: sudo loginctl enable-linger $USER)."; fi
elif [[ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]]; then
  printf '  %s· the timer runs while you are logged in; use --linger to run it logged out too%s\n' "$DIM" "$N"
fi

# ── 5. smoke test ────────────────────────────────────────
step "Checking it works"
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8765/ || true)"
if [[ "$code" == 200 ]]; then ok "dashboard started on first request (HTTP 200)"
else warn "dashboard did not answer (HTTP ${code:-none}). See: journalctl --user -u jobscraper-dashboard"; fi

if [[ $USE_NTFY -eq 1 ]] && ask "Send a test notification to your phone and laptop now?" y; then
  notify-send --app-name="Get a Job Bro" "Get a Job Bro is set up" "Notifications work." 2>/dev/null || true
  if curl -fsS --max-time 15 -H "Title: Get a Job Bro is set up" -H "Tags: tada" \
       -d "Notifications work. Next hunt: ${NEXT:-see the dashboard}" "https://ntfy.sh/$TOPIC" >/dev/null; then
    ok "test notification sent"
  else
    warn "could not reach ntfy.sh to send the test notification"
  fi
fi

# ── summary ──────────────────────────────────────────────
printf '\n%sDone.%s\n\n' "$B$G" "$N"
printf '  Dashboard    %s%s%s  (or http://127.0.0.1:8765); bookmark it\n' "$B" "$DASHBOARD_URL" "$N"
printf '  Weekly hunt  %s\n' "${NEXT:-$SCHEDULE}"
[[ $USE_NTFY -eq 1 ]] && printf '  Phone        install the ntfy app, subscribe to topic %s%s%s,\n               and turn on "instant delivery" in its settings\n' "$B" "$TOPIC" "$N"
printf '  Run now      ./scheduler/run_weekly.sh   or the "Run hunt" button\n'
printf '  Remove       ./setup.sh --uninstall\n'
if [[ ${#WARNINGS[@]} -gt 0 ]]; then
  printf '\n%sStill to do:%s\n' "$Y" "$N"
  for w in "${WARNINGS[@]}"; do printf '  - %s\n' "$w"; done
fi
