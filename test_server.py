import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui" / "index.html").write_text("<html><body>UI</body></html>")
    (tmp_path / "output").mkdir()
    import importlib, server
    importlib.reload(server)
    return TestClient(server.app)


def test_index_returns_html(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "UI" in res.text


def test_get_jobs_empty_when_no_file(client):
    res = client.get("/api/jobs")
    assert res.status_code == 200
    assert res.json() == []


def test_get_jobs_merges_status(client, tmp_path):
    jobs = [{"title": "Dev", "company": "Co", "url": "https://example.com",
             "score": 85, "verdict": "apply"}]
    (tmp_path / "output" / "jobs.json").write_text(json.dumps(jobs))
    (tmp_path / "output" / "status.json").write_text(
        json.dumps({"https://example.com": "applied"})
    )
    res = client.get("/api/jobs")
    data = res.json()
    assert data[0]["status"] == "applied"


def test_get_jobs_status_defaults_to_none(client, tmp_path):
    jobs = [{"title": "Dev", "url": "https://example.com", "score": 85}]
    (tmp_path / "output" / "jobs.json").write_text(json.dumps(jobs))
    res = client.get("/api/jobs")
    assert res.json()[0]["status"] == "none"


def test_get_leads_empty_when_no_file(client):
    res = client.get("/api/leads")
    assert res.status_code == 200
    assert res.json() == []


def test_get_leads_merges_status(client, tmp_path):
    leads = [{"title": "AI Engineer", "url": "https://linkedin.com/jobs/view/1",
              "source": "linkedin.com", "first_seen": "2026-08-08"}]
    (tmp_path / "output" / "leads.json").write_text(json.dumps(leads))
    (tmp_path / "output" / "status.json").write_text(
        json.dumps({"https://linkedin.com/jobs/view/1": "skipped"})
    )
    res = client.get("/api/leads")
    data = res.json()
    assert data[0]["status"] == "skipped"
    assert data[0]["first_seen"] == "2026-08-08"


def test_run_stats_empty_when_no_file(client):
    res = client.get("/api/run-stats")
    assert res.status_code == 200
    assert res.json() == []


def test_run_stats_returns_newest_first(client, tmp_path):
    history = [
        {"finished_at": "2026-08-07T10:00:00", "total": 42, "cost_usd": 0.31},
        {"finished_at": "2026-08-08T10:00:00", "total": 34, "cost_usd": 0.28},
    ]
    (tmp_path / "output" / "run_stats.json").write_text(json.dumps(history))
    res = client.get("/api/run-stats?limit=1")
    data = res.json()
    assert len(data) == 1
    assert data[0]["total"] == 34  # newest, not the first written


def test_get_run_jobs_returns_archived_list_with_status(client, tmp_path):
    (tmp_path / "output" / "runs").mkdir()
    jobs = [{"title": "Dev", "url": "https://example.com", "score": 85, "verdict": "apply"}]
    (tmp_path / "output" / "runs" / "2026-08-08T14-43-26.json").write_text(json.dumps(jobs))
    (tmp_path / "output" / "status.json").write_text(
        json.dumps({"https://example.com": "applied"})
    )
    res = client.get("/api/runs/2026-08-08T14-43-26")
    assert res.status_code == 200
    assert res.json()[0]["status"] == "applied"


def test_get_run_jobs_404_for_unknown_run(client):
    res = client.get("/api/runs/2026-01-01T00-00-00")
    assert res.status_code == 404


def test_get_run_jobs_rejects_path_traversal(client, tmp_path):
    (tmp_path / "output" / "secret.json").write_text('["leaked"]')
    for bad in ["../secret", "..%2Fsecret", "not-a-run-id"]:
        res = client.get(f"/api/runs/{bad}")
        assert res.status_code in (400, 404), f"{bad} should not resolve"
        assert "leaked" not in res.text


def test_post_status_saves_applied(client, tmp_path):
    res = client.post("/api/status",
                      json={"url": "https://example.com", "status": "applied"})
    assert res.status_code == 200
    data = json.loads((tmp_path / "output" / "status.json").read_text())
    assert data["https://example.com"] == "applied"


def test_post_status_none_removes_entry(client, tmp_path):
    (tmp_path / "output" / "status.json").write_text(
        json.dumps({"https://example.com": "applied"})
    )
    client.post("/api/status", json={"url": "https://example.com", "status": "none"})
    data = json.loads((tmp_path / "output" / "status.json").read_text())
    assert "https://example.com" not in data


def test_post_status_rejects_invalid_value(client):
    res = client.post("/api/status",
                      json={"url": "https://example.com", "status": "maybe"})
    assert res.status_code == 400


def test_cover_letter_found(client, tmp_path):
    (tmp_path / "output" / "cover_letters").mkdir()
    slug = "tech-holding__frontend-engineer-contract-remote"
    (tmp_path / "output" / "cover_letters" / f"{slug}.md").write_text("Dear hiring manager,")
    res = client.get("/api/cover-letter?company=Tech+Holding&title=Frontend+Engineer+%28Contract%29+-+Remote")
    assert res.status_code == 200
    assert "Dear hiring manager" in res.json()["content"]


def test_cover_letter_not_found(client):
    res = client.get("/api/cover-letter?company=Nobody&title=Nothing")
    assert res.status_code == 404


# ── /api/shutdown ────────────────────────────────────────

HDRS = {"host": "localhost:8765", "x-requested-with": "job-agent-ui"}


class _FakeUvicorn:
    should_exit = False


def test_shutdown_requires_custom_header(client):
    res = client.post("/api/shutdown", headers={"host": "localhost:8765"})
    assert res.status_code == 403


def test_shutdown_rejects_non_local_host(client):
    res = client.post("/api/shutdown", headers={"host": "evil.example:8765", "x-requested-with": "job-agent-ui"})
    assert res.status_code == 403


def test_shutdown_refused_while_run_in_progress(client, monkeypatch):
    import server
    monkeypatch.setattr(server, "uvicorn_server", _FakeUvicorn())
    server.run_lock.acquire()
    try:
        res = client.post("/api/shutdown", headers=HDRS)
    finally:
        server.run_lock.release()
    assert res.status_code == 409
    assert server.uvicorn_server.should_exit is False


def test_shutdown_503_when_not_started_via_main(client, monkeypatch):
    import server
    monkeypatch.setattr(server, "uvicorn_server", None)
    assert client.post("/api/shutdown", headers=HDRS).status_code == 503


def test_shutdown_sets_should_exit(client, monkeypatch):
    import server
    fake = _FakeUvicorn()
    monkeypatch.setattr(server, "uvicorn_server", fake)
    res = client.post("/api/shutdown", headers=HDRS)
    assert res.status_code == 200 and fake.should_exit is True


# ── enrichment / profile / schedule ──────────────────────

def test_get_jobs_enriches_from_raw_jobs(client, tmp_path):
    (tmp_path / "output" / "jobs.json").write_text(json.dumps([
        {"url": "https://x.com/job/1?ref=a", "title": "A", "score": 80},
        {"url": "https://x.com/job/2", "title": "B", "score": 70, "location": "Kept"},
    ]))
    (tmp_path / "output" / "raw_jobs.json").write_text(json.dumps([
        {"url": "https://x.com/job/1", "location": "Noida", "posted_date": "2026-11-28",
         "source": "naukri.com", "applicants_count": 12},
        {"url": "https://x.com/job/2", "location": "Pune", "source": "cutshort.io"},
    ]))
    jobs = {j["title"]: j for j in client.get("/api/jobs").json()}
    assert jobs["A"]["location"] == "Noida" and jobs["A"]["applicants_count"] == 12
    assert jobs["B"]["location"] == "Kept"          # never overwrite scored fields
    assert jobs["B"]["source"] == "cutshort.io"


def test_get_jobs_survives_corrupt_raw_jobs(client, tmp_path):
    (tmp_path / "output" / "jobs.json").write_text(json.dumps([{"url": "u", "title": "A"}]))
    (tmp_path / "output" / "raw_jobs.json").write_text("{not json")
    assert client.get("/api/jobs").json()[0]["title"] == "A"


def test_profile_first_name_from_resume(client, tmp_path):
    (tmp_path / "resume.md").write_text("\n## RAGHAV GOEL\n\nstuff")
    assert client.get("/api/profile").json() == {"first_name": "Raghav"}


def test_profile_null_without_resume(client):
    assert client.get("/api/profile").json() == {"first_name": None}


def test_schedule_parses_systemctl(client, monkeypatch):
    import server, subprocess
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, stdout="Tue 2026-12-01 08:00:00 IST\n", stderr=""))
    assert client.get("/api/schedule").json() == {"next_run": "2026-12-01T08:00"}


def test_schedule_null_when_timer_missing(client, monkeypatch):
    import server, subprocess
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, stdout="\n", stderr=""))
    assert client.get("/api/schedule").json() == {"next_run": None}


def test_shutdown_accepts_named_localhost(client, monkeypatch):
    import server
    fake = _FakeUvicorn()
    monkeypatch.setattr(server, "uvicorn_server", fake)
    res = client.post("/api/shutdown", headers={"host": "getajobbro.localhost:8765", "x-requested-with": "job-agent-ui"})
    assert res.status_code == 200 and fake.should_exit is True


def test_shutdown_rejects_lookalike_host(client):
    res = client.post("/api/shutdown", headers={"host": "localhost.evil.com:8765", "x-requested-with": "job-agent-ui"})
    assert res.status_code == 403


def test_systemd_listen_fd(monkeypatch):
    import os, server
    monkeypatch.delenv("LISTEN_PID", raising=False)
    assert server._systemd_listen_fd() is None
    monkeypatch.setenv("LISTEN_PID", str(os.getpid()))
    monkeypatch.setenv("LISTEN_FDS", "1")
    assert server._systemd_listen_fd() == 3
    monkeypatch.setenv("LISTEN_PID", "1")          # meant for another process
    assert server._systemd_listen_fd() is None


def test_icon_routes_serve_files(client, tmp_path):
    (tmp_path / "ui" / "icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (tmp_path / "ui" / "apple-touch-icon.png").write_bytes(b"\x89PNG\r\n")
    svg = client.get("/icon.svg")
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    png = client.get("/apple-touch-icon.png")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"


def test_dashboard_assets_are_served(client, tmp_path):
    (tmp_path / "ui" / "styles.css").write_text("body{}")
    (tmp_path / "ui" / "app.js").write_text("console.log(1)")
    css = client.get("/styles.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    js = client.get("/app.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
