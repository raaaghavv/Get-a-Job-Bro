# Weekly scheduler for Get a Job Bro

Runs `agent.py` every **Tuesday 08:00 IST** via a systemd user timer, with
laptop (`notify-send`) and phone (ntfy.sh) notifications on start / finish / failure.

Why Tuesday: it's a non-office day, and it picks up Monday's postings
(companies post during the day, so a Monday-morning run would miss them).

| File | Purpose |
|---|---|
| `run_weekly.sh` | Wrapper: notify start, run `agent.py`, log, notify result. Lock prevents overlap. |
| `jobscraper.service` / `.timer` | systemd units (`Persistent=true` = catch up if asleep at 08:00) |
| `jobscraper-dashboard.socket` / `.service` | Dashboard that starts on the first visit to the URL |
| `install.sh` | Copies units to `~/.config/systemd/user`, enables the timer and the dashboard socket |

Notification topic is `NTFY_TOPIC` in `.env` (gitignored). Subscribe to it in the ntfy app.
Messages are generic (counts/status only) because ntfy.sh is a public server.

## Dashboard: just open the link
**http://getajobbro.localhost:8765** (or http://127.0.0.1:8765). Bookmark it.

`jobscraper-dashboard.socket` keeps port 8765 open. The first visit starts
`jobscraper-dashboard.service` in a second or two; **Stop server** in the UI shuts it
down, and the next visit starts it again. Nothing runs until you open the page.
The dashboard uses 8765, not 8000, so it never blocks a dev server.

## Commands
```bash
./scheduler/install.sh                          # install / update
systemctl --user list-timers jobscraper.timer   # next run
./scheduler/run_weekly.sh                       # manual run (e.g. weekend), same notifications
systemctl --user start jobscraper.service       # trigger the scheduled job now
journalctl --user -u jobscraper.service         # weekly run logs
journalctl --user -u jobscraper-dashboard       # dashboard logs
systemctl --user disable --now jobscraper-dashboard.socket  # turn off start-on-visit
systemctl --user disable --now jobscraper.timer # turn off
```
Run logs: `output/logs/run-*.log`.

## Notes
- The timer only fires while you're logged in to your desktop session. Enable
  `loginctl enable-linger $USER` if you want it to run while logged out.
- The machine must be awake; after sleep, the missed run starts on wake.
