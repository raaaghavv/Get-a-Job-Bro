import json
import os
import queue
import re
import subprocess
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

app = FastAPI(title="Get a Job Bro")

STATUS_FILE = Path("output/status.json")
JOBS_FILE = Path("output/jobs.json")
LEADS_FILE = Path("output/leads.json")
RUN_STATS_FILE = Path("output/run_stats.json")
RUNS_DIR = Path("output/runs")
COVER_LETTERS_DIR = Path("output/cover_letters")
RAW_JOBS_FILE = Path("output/raw_jobs.json")
RESUME_FILE = Path("resume.md")

# Scored jobs only carry the analysis fields; these come from the raw scrape so
# the dashboard can show where/when/how crowded each posting is.
RAW_FIELDS = ("location", "posted_date", "source", "applicants_count",
              "employment_type", "seniority_level")

# Run ids are generated as "%Y-%m-%dT%H-%M-%S". Matching that exactly keeps a
# user-supplied id from walking out of RUNS_DIR.
RUN_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}$")

run_lock = threading.Lock()

# Set by the __main__ block so /api/shutdown can ask uvicorn to exit cleanly.
# None when the app is imported elsewhere (tests, other ASGI hosts).
uvicorn_server: "uvicorn.Server | None" = None
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
HOST, PORT = "127.0.0.1", 8765   # own port, so it never fights a dev server on 8000


def _is_local_host(host: str) -> bool:
    """127.0.0.1 / localhost, or any *.localhost name (browsers resolve those locally)."""
    return host in LOCAL_HOSTS or host.endswith(".localhost")


def _systemd_listen_fd() -> int | None:
    """The listening socket systemd passed in (socket activation), if any.

    systemd sets LISTEN_PID/LISTEN_FDS and hands sockets over starting at fd 3.
    """
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS", "0") or 0) >= 1:
        return 3
    return None


def _read_status() -> dict:
    if STATUS_FILE.exists():
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    return {}


def _write_status(data: dict) -> None:
    STATUS_FILE.parent.mkdir(exist_ok=True)
    STATUS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _url_key(url: str) -> str:
    return (url or "").split("#")[0].split("?")[0].rstrip("/").lower()


def _raw_index() -> dict:
    if not RAW_JOBS_FILE.exists():
        return {}
    try:
        raw = json.loads(RAW_JOBS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    index = {}
    for r in raw if isinstance(raw, list) else []:
        if isinstance(r, dict) and r.get("url"):
            index.setdefault(r["url"], r)
            index.setdefault(_url_key(r["url"]), r)
    return index


def _enrich(jobs: list[dict]) -> list[dict]:
    """Copy location/date/source details from raw_jobs.json onto scored jobs."""
    index = _raw_index()
    for job in jobs:
        url = job.get("url", "")
        raw = index.get(url) or index.get(_url_key(url))
        if not raw:
            continue
        for field in RAW_FIELDS:
            if job.get(field) in (None, "") and raw.get(field) not in (None, ""):
                job[field] = raw[field]
    return jobs


@app.get("/")
async def index():
    return FileResponse("ui/index.html")


@app.get("/styles.css")
async def styles_css():
    return FileResponse("ui/styles.css", media_type="text/css")


@app.get("/app.js")
async def app_js():
    return FileResponse("ui/app.js", media_type="text/javascript")


@app.get("/icon.svg")
async def icon_svg():
    return FileResponse("ui/icon.svg", media_type="image/svg+xml")


@app.get("/apple-touch-icon.png")
async def apple_touch_icon():
    return FileResponse("ui/apple-touch-icon.png", media_type="image/png")


@app.get("/api/jobs")
async def get_jobs():
    if not JOBS_FILE.exists():
        return JSONResponse([])
    jobs = _enrich(json.loads(JOBS_FILE.read_text(encoding="utf-8")))
    status = _read_status()
    for job in jobs:
        job["status"] = status.get(job.get("url", ""), "none")
    return JSONResponse(jobs)


@app.get("/api/profile")
async def get_profile():
    """The candidate's first name (from resume.md's first line), for the greeting."""
    first_name = None
    if RESUME_FILE.exists():
        for line in RESUME_FILE.read_text(encoding="utf-8").splitlines():
            text = line.strip().lstrip("#").strip()
            if text:
                word = re.split(r"\s+", text)[0]
                if re.fullmatch(r"[A-Za-z][A-Za-z'.-]*", word):
                    first_name = word.capitalize()
                break
    return {"first_name": first_name}


@app.get("/api/schedule")
async def get_schedule():
    """Next run of the weekly systemd timer, or null if it isn't installed."""
    try:
        out = subprocess.run(
            ["systemctl", "--user", "show", "jobscraper.timer",
             "-p", "NextElapseUSecRealtime", "--value"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    m = re.search(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}):\d{2}", out)
    return {"next_run": f"{m.group(1)}T{m.group(2)}" if m else None}


@app.get("/api/leads")
async def get_leads():
    """Unanalyzed snippets from unscrapable sources, for manual judgment.

    Shares status.json with /api/jobs — both are keyed by URL, so marking a
    lead applied or skipped uses the same /api/status endpoint.
    """
    if not LEADS_FILE.exists():
        return JSONResponse([])
    leads = json.loads(LEADS_FILE.read_text(encoding="utf-8"))
    status = _read_status()
    for lead in leads:
        lead["status"] = status.get(lead.get("url", ""), "none")
    return JSONResponse(leads)


@app.get("/api/run-stats")
async def get_run_stats(limit: int = Query(10, ge=1, le=50)):
    """Cost history, newest first — so the UI can show it after a reload."""
    if not RUN_STATS_FILE.exists():
        return JSONResponse([])
    history = json.loads(RUN_STATS_FILE.read_text(encoding="utf-8"))
    return JSONResponse(list(reversed(history))[:limit])


@app.get("/api/runs/{run_id}")
async def get_run_jobs(run_id: str):
    """The analyzed jobs from one past run, with current status joined."""
    if not RUN_ID_RE.match(run_id):
        raise HTTPException(status_code=400, detail="Invalid run id")
    path = RUNS_DIR / f"{run_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No archived jobs for that run")
    jobs = _enrich(json.loads(path.read_text(encoding="utf-8")))
    status = _read_status()
    for job in jobs:
        job["status"] = status.get(job.get("url", ""), "none")
    return JSONResponse(jobs)


class StatusUpdate(BaseModel):
    url: str
    status: str


@app.post("/api/status")
async def update_status(body: StatusUpdate):
    if body.status not in ("applied", "skipped", "none"):
        raise HTTPException(status_code=400, detail="status must be applied, skipped, or none")
    data = _read_status()
    if body.status == "none":
        data.pop(body.url, None)
    else:
        data[body.url] = body.status
    _write_status(data)
    return {"ok": True}


@app.get("/api/cover-letter")
async def get_cover_letter(company: str = Query(...), title: str = Query(...)):
    from agent import _slug
    slug = f"{_slug(company)}__{_slug(title)}"
    path = COVER_LETTERS_DIR / f"{slug}.md"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Cover letter not found")
    return {"content": path.read_text(encoding="utf-8")}


@app.post("/api/shutdown")
async def shutdown(request: Request):
    """Stop the dashboard server (the UI's "Stop server" button).

    Guarded because a localhost port is reachable from any web page the user
    has open: the Host check blocks DNS rebinding, and the custom header can't
    be sent cross-origin without a CORS preflight, which this app never allows.
    """
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    if not _is_local_host(host) or request.headers.get("x-requested-with") != "job-agent-ui":
        raise HTTPException(status_code=403, detail="Forbidden")
    if run_lock.locked():
        raise HTTPException(status_code=409, detail="A run is in progress; stopping now would kill it.")
    if uvicorn_server is None:
        raise HTTPException(status_code=503, detail="Server was not started via server.py")
    uvicorn_server.should_exit = True
    return {"ok": True}


@app.get("/api/run")
async def run_agent():
    if not run_lock.acquire(blocking=False):
        async def _busy():
            yield f"data: {json.dumps({'step': 'busy'})}\n\n"
        return StreamingResponse(_busy(), media_type="text/event-stream")

    q: queue.Queue = queue.Queue()

    def _on_progress(step: int, label: str, status: str) -> None:
        q.put({"step": step, "label": label, "status": status})

    def _pipeline_thread() -> None:
        try:
            from agent import run_pipeline
            result = run_pipeline(on_progress=_on_progress)
            q.put({"step": "complete", **result})
        except Exception as exc:
            q.put({"step": "error", "message": str(exc)})
        finally:
            run_lock.release()
            q.put(None)

    threading.Thread(target=_pipeline_thread, daemon=True).start()

    async def _event_stream():
        import asyncio
        loop = asyncio.get_running_loop()
        while True:
            event = await loop.run_in_executor(None, q.get)
            if event is None:
                break
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")


if __name__ == "__main__":
    # Under systemd socket activation (scheduler/jobscraper-dashboard.socket) the
    # port is already open and is handed to us; otherwise bind it ourselves.
    fd = _systemd_listen_fd()
    config = uvicorn.Config(app, fd=fd) if fd is not None else uvicorn.Config(app, host=HOST, port=PORT)
    uvicorn_server = uvicorn.Server(config)
    uvicorn_server.run()
