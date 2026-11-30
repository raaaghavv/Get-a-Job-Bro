<p align="center">
  <img src="ui/icon.svg" alt="Get a Job Bro" width="96">
</p>

<h1 align="center">Get a Job Bro</h1>

<p align="center">An autonomous job hunt. It scrapes the boards, scores every posting against your resume with Claude, and drafts a cover letter for each one worth your time, all reviewable in a local dashboard.</p>

<p align="center">
  <img src="docs/screenshots/dashboard-light.png" alt="The Get a Job Bro dashboard" width="860">
</p>

## How it works

```
resume.md
   │
   ▼
1. Build search config   Claude extracts target roles, key skills, and
   │                     search queries from your resume
   ▼
2. Discover & scrape     Firecrawl runs the queries, then scrapes each
   │                     result page and extracts individual postings
   ▼
3. Analyze & score       Claude scores every posting 0–100 against your
   │                     profile (stack match, seniority, remote signals,
   │                     freshness, red flags) and gives a verdict
   ▼
4. Cover letters         For each "apply" verdict, Claude drafts a short
   │                     cover letter using a suggested angle per job
   ▼
output/jobs.json + output/cover_letters/*.md
```

A FastAPI server (`server.py`) exposes the pipeline and results, and `ui/` is the dashboard (plain HTML, CSS and JavaScript, no build step) with live progress (Server-Sent Events), score/verdict filtering, applied/skipped tracking, and a cover-letter viewer.

## Stack

- **Python + FastAPI** — pipeline orchestration and API
- **[Firecrawl](https://firecrawl.dev)** — web search and structured scraping (LLM extraction with a JSON schema)
- **[Claude Code CLI](https://claude.com/claude-code)** — resume analysis, job scoring, and cover-letter writing via prompt files in `prompts/`
- **Plain HTML, CSS and JavaScript** — zero-build dashboard in `ui/`

## Setup on a new machine (Linux)

```bash
git clone <this repo> && cd ai-job-scraper
./setup.sh
```

`setup.sh` checks requirements, creates `.venv`, installs dependencies, fills `.env` (asks for your
keys and generates a private ntfy topic), installs the weekly systemd timer (Tuesday 08:00 by default)
and the on-demand dashboard at **http://getajobbro.localhost:8765**, then sends a test notification.
It is safe to re-run. Options: `--schedule "Mon *-*-* 19:00:00"`, `--no-ntfy`, `--linger`, `--yes`,
`--uninstall`. You still need to add `resume.md` and log in to the `claude` CLI once.

## Setup (manual)

Requirements: Python 3.10+, the `claude` CLI installed and authenticated, and a Firecrawl API key.

```bash
pip install -r requirements.txt
cp .env.example .env        # add your FIRECRAWL_API_KEY
```

Then add your own `resume.md` in the project root (markdown resume — it is gitignored and never leaves your machine).

## Run

```bash
# Web dashboard
python server.py            # → http://127.0.0.1:8765

# Or, after ./scheduler/install.sh, just open http://getajobbro.localhost:8765
# (systemd starts the server on the first visit)

# Or headless
python agent.py
```

Results land in `output/` (gitignored): `jobs.json` (scored jobs), `raw_jobs.json` (everything scraped), and `cover_letters/`.

## Tests

```bash
pytest
```

## Project structure

```
agent.py          # 4-step pipeline (search config → scrape → analyze → cover letters)
server.py         # FastAPI: jobs, status, cover letters, run progress (SSE), shutdown
ui/               # dashboard: index.html, styles.css, app.js, icons
prompts/          # Claude prompt files for each AI step
scheduler/        # weekly timer, on-demand dashboard, notifications (systemd)
setup.sh          # one-command setup for a fresh Linux machine
docs/             # README screenshot and icon
CLAUDE.md         # your personal agent context (target roles, preferences); gitignored, create your own
test_pipeline.py  # pipeline unit tests (Claude/Firecrawl mocked)
test_server.py    # API tests
conftest.py       # test setup (skips real backoff waits)
```

## Credits

Based on [ai-job-scraper](https://github.com/Kurt-Chan/ai-job-scraper) by Kurt-Chan.
