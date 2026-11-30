import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest


def test_discover_pages_interleaves_results_across_queries():
    import agent
    results = {
        "q1": [SimpleNamespace(url=f"https://a.com/{i}", title="", description="") for i in range(3)],
        "q2": [SimpleNamespace(url=f"https://b.com/{i}", title="", description="") for i in range(2)],
        "q3": [],
    }
    fake_app = SimpleNamespace(search=lambda q, limit: SimpleNamespace(web=results[q]))

    pages = agent.discover_pages(fake_app, ["q1", "q2", "q3"])

    assert [p["url"] for p in pages] == [
        "https://a.com/0",
        "https://b.com/0",
        "https://a.com/1",
        "https://b.com/1",
        "https://a.com/2",
    ]


def test_discover_pages_dedupes_regional_subdomains():
    import agent
    results = {
        "q1": [SimpleNamespace(url="https://www.indeed.com/viewjob?jk=abc", title="", description="")],
        "q2": [
            SimpleNamespace(url="https://in.indeed.com/viewjob?jk=abc", title="", description=""),
            SimpleNamespace(url="https://uk.linkedin.com/jobs/view/123", title="", description=""),
        ],
        "q3": [SimpleNamespace(url="https://www.linkedin.com/jobs/view/123", title="", description="")],
    }
    fake_app = SimpleNamespace(search=lambda q, limit: SimpleNamespace(web=results[q]))

    pages = agent.discover_pages(fake_app, ["q1", "q2", "q3"])

    assert [p["url"] for p in pages] == [
        "https://www.indeed.com/viewjob?jk=abc",
        "https://uk.linkedin.com/jobs/view/123",
    ]


def test_canonical_host_leaves_regular_domains_alone():
    import agent
    assert agent._canonical_host("www.indeed.com") == "indeed.com"
    assert agent._canonical_host("ng.indeed.com") == "indeed.com"
    assert agent._canonical_host("ph.jobstreet.com") == "jobstreet.com"
    assert agent._canonical_host("onlinejobs.ph") == "onlinejobs.ph"
    assert agent._canonical_host("glassdoor.co.uk") == "glassdoor.co.uk"
    assert agent._canonical_host("reddit.com") == "reddit.com"


def _page(url, title="T", description="D"):
    return {"url": url, "title": title, "description": description}


def _fake_scrape_app(calls):
    """App whose scrape() records the URL and returns one posting."""
    def scrape(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(json={"jobs": [{"title": "Dev", "url": url}]})
    return SimpleNamespace(scrape=scrape)


def test_unscrapable_host_uses_snippet_without_scraping(monkeypatch):
    import agent
    def boom(*a, **kw):
        raise AssertionError("scrape() must not be called for unscrapable hosts")
    monkeypatch.setattr(agent, "FirecrawlApp",
                        lambda api_key: SimpleNamespace(scrape=boom))
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test")
    monkeypatch.setattr(agent, "discover_pages", lambda app, q: [
        _page("https://www.linkedin.com/jobs/view/1", title="AI Engineer"),
        _page("https://uk.linkedin.com/jobs/view/2"),
        _page("https://www.reddit.com/r/jobbit/comments/1"),
    ])

    jobs = agent.scrape_jobs(["q"])

    assert len(jobs) == 3
    assert all(j["extraction"] == "snippet" for j in jobs)
    assert jobs[0]["title"] == "AI Engineer"
    assert {j["source"] for j in jobs} == {"linkedin.com", "reddit.com"}


def test_unscrapable_pages_do_not_consume_scrape_budget(monkeypatch):
    import agent
    calls = []
    monkeypatch.setattr(agent, "MAX_PAGES_TO_SCRAPE", 2)
    monkeypatch.setattr(agent, "FirecrawlApp", lambda api_key: _fake_scrape_app(calls))
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test")
    pages = [
        _page("https://www.linkedin.com/jobs/view/1"),
        _page("https://www.reddit.com/r/jobbit/comments/1"),
        _page("https://wellfound.com/a"),
        _page("https://wellfound.com/b"),
    ]
    monkeypatch.setattr(agent, "discover_pages", lambda app, q: pages)

    jobs = agent.scrape_jobs(["q"])

    # both supported pages scraped despite the cap of 2 and two unscrapable pages ahead of them
    assert calls == ["https://wellfound.com/a", "https://wellfound.com/b"]
    kinds = sorted(j["extraction"] for j in jobs)
    assert kinds == ["scraped", "scraped", "snippet", "snippet"]


def test_scrape_cap_still_applies_to_supported_hosts(monkeypatch):
    import agent
    calls = []
    monkeypatch.setattr(agent, "MAX_PAGES_TO_SCRAPE", 2)
    monkeypatch.setattr(agent, "FirecrawlApp", lambda api_key: _fake_scrape_app(calls))
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test")
    pages = [_page(f"https://wellfound.com/{i}") for i in range(5)]
    monkeypatch.setattr(agent, "discover_pages", lambda app, q: pages)

    agent.scrape_jobs(["q"])

    assert len(calls) == 2


def test_snippet_fallback_shape_matches_scraped_posting():
    import agent
    snippet = agent._snippet_fallback(_page("https://example.com/job"))[0]
    assert set(snippet) == {"title", "company", "location", "url", "description",
                            "posted_date", "source", "extraction"}


def test_snippet_does_not_fabricate_location():
    import agent
    snippet = agent._snippet_fallback(_page("https://example.com/job"))[0]
    assert snippet["location"] == "", "a search snippet carries no location evidence"


def test_extraction_provenance_tagged(monkeypatch):
    import agent
    calls = []
    monkeypatch.setattr(agent, "FirecrawlApp", lambda api_key: _fake_scrape_app(calls))
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test")
    monkeypatch.setattr(agent, "discover_pages", lambda app, q: [
        _page("https://wellfound.com/a"),
        _page("https://www.reddit.com/r/jobbit/comments/1"),
    ])

    jobs = agent.scrape_jobs(["q"])

    by_url = {j["url"]: j["extraction"] for j in jobs}
    assert by_url["https://wellfound.com/a"] == "scraped"
    assert by_url["https://www.reddit.com/r/jobbit/comments/1"] == "snippet"


def _rec(url, extraction="snippet", source=None, **extra):
    from urllib.parse import urlparse
    import agent
    return {"url": url, "extraction": extraction,
            "source": source or agent._canonical_host(urlparse(url).netloc),
            "title": "T", **extra}


def test_split_leads_separates_scraped_from_snippets():
    import agent
    jobs = [
        _rec("https://wellfound.com/a", "scraped"),
        _rec("https://www.linkedin.com/jobs/view/1"),
        _rec("https://naukri.com/b", "scraped"),
    ]
    analyzable, leads = agent.split_leads(jobs)
    assert [j["url"] for j in analyzable] == ["https://wellfound.com/a", "https://naukri.com/b"]
    assert [j["url"] for j in leads] == ["https://www.linkedin.com/jobs/view/1"]


def test_lead_filter_drops_linkedin_category_pages():
    import agent
    jobs = [
        _rec("https://www.linkedin.com/jobs/view/123"),
        _rec("https://www.linkedin.com/jobs/full-stack-developer-jobs"),
        _rec("https://www.linkedin.com/jobs/search?keywords=python"),
    ]
    _, leads = agent.split_leads(jobs)
    assert [l["url"] for l in leads] == ["https://www.linkedin.com/jobs/view/123"]


def test_lead_filter_keeps_hosts_without_a_pattern():
    import agent
    # the filter suppresses known noise; it must not whitelist
    jobs = [_rec("https://someboard.io/anything")]
    _, leads = agent.split_leads(jobs)
    assert len(leads) == 1


def test_merge_leads_preserves_first_seen():
    import agent
    existing = [{"url": "https://www.linkedin.com/jobs/view/1", "title": "Old",
                 "first_seen": "2026-08-01", "last_seen": "2026-08-01"}]
    new = [{"url": "https://www.linkedin.com/jobs/view/1", "title": "Old"}]
    merged = agent.merge_leads(existing, new, "2026-08-08")
    assert len(merged) == 1
    assert merged[0]["first_seen"] == "2026-08-01"
    assert merged[0]["last_seen"] == "2026-08-08"


def test_merge_leads_keeps_unseen_entries_and_dedupes_subdomains():
    import agent
    existing = [{"url": "https://www.linkedin.com/jobs/view/1", "title": "Gone",
                 "first_seen": "2026-08-01", "last_seen": "2026-08-01"}]
    new = [
        {"url": "https://uk.linkedin.com/jobs/view/1", "title": "Same job, regional host"},
        {"url": "https://www.linkedin.com/jobs/view/2", "title": "Brand new"},
    ]
    merged = agent.merge_leads(existing, new, "2026-08-08")
    urls = {m["url"] for m in merged}
    # the regional duplicate collapses onto the existing entry, not a third row
    assert len(merged) == 2
    assert "https://www.linkedin.com/jobs/view/2" in urls
    new_entry = next(m for m in merged if m["url"].endswith("/2"))
    assert new_entry["first_seen"] == "2026-08-08"


def test_run_pipeline_merges_apify_linkedin_and_prefers_it_on_dedup(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.md").write_text("# Resume")
    (tmp_path / "output").mkdir()

    # Firecrawl's snippet has none of the useful fields; the Apify record for
    # the SAME url carries a real date and seniority — it must win the merge.
    firecrawl_dupe = _rec("https://www.linkedin.com/jobs/view/1", "snippet",
                          title="stale snippet title")
    firecrawl_only = _rec("https://naukri.com/x", "scraped")
    apify_record = {**_rec("https://www.linkedin.com/jobs/view/1", "scraped"),
                    "title": "AI Engineer", "posted_date": "2026-08-30",
                    "seniority_level": "Entry level"}

    with patch.object(agent, "build_search_config", return_value={"search_queries": ["q"]}), \
         patch.object(agent, "scrape_jobs", return_value=[firecrawl_dupe, firecrawl_only]), \
         patch.object(agent, "scrape_linkedin_via_apify", return_value=[apify_record]), \
         patch.object(agent, "analyze_jobs", return_value=[]), \
         patch.object(agent, "firecrawl_credits_remaining", return_value=None), \
         patch.object(agent, "generate_cover_letters"):
        agent.run_pipeline()

    raw = json.loads((tmp_path / "output" / "raw_jobs.json").read_text())
    linkedin = next(j for j in raw if "linkedin" in j["url"])
    assert linkedin["title"] == "AI Engineer"          # Apify's record won
    assert linkedin["seniority_level"] == "Entry level"
    assert any(j["url"] == "https://naukri.com/x" for j in raw)  # Firecrawl's own find kept


def test_run_pipeline_excludes_snippets_from_raw_jobs(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.md").write_text("# Resume")
    (tmp_path / "output").mkdir()

    scraped = _rec("https://wellfound.com/a", "scraped")
    lead = _rec("https://www.linkedin.com/jobs/view/1")

    with patch.object(agent, "build_search_config", return_value={"search_queries": ["q"]}), \
         patch.object(agent, "scrape_jobs", return_value=[scraped, lead]), \
         patch.object(agent, "analyze_jobs", return_value=[]), \
         patch.object(agent, "firecrawl_credits_remaining", return_value=None), \
         patch.object(agent, "scrape_linkedin_via_apify", return_value=[]), \
         patch.object(agent, "generate_cover_letters"):
        agent.run_pipeline()

    raw = json.loads((tmp_path / "output" / "raw_jobs.json").read_text())
    assert [j["url"] for j in raw] == ["https://wellfound.com/a"]
    leads = json.loads((tmp_path / "output" / "leads.json").read_text())
    assert [l["url"] for l in leads] == ["https://www.linkedin.com/jobs/view/1"]
    assert leads[0]["first_seen"]


def _claude_envelope(result_text, cost=0.25, out=800):
    return json.dumps({
        "result": result_text,
        "total_cost_usd": cost,
        "usage": {"input_tokens": 100, "cache_read_input_tokens": 5000,
                  "cache_creation_input_tokens": 900, "output_tokens": out},
    })


def test_run_claude_returns_result_field_and_tallies_cost(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p.md").write_text("do the thing")
    agent.reset_cost()

    completed = SimpleNamespace(returncode=0, stdout=_claude_envelope("the answer"), stderr="")
    with patch.object(agent.subprocess, "run", return_value=completed) as run:
        text = agent.run_claude("prompts/p.md")

    assert text == "the answer"
    assert "--output-format" in run.call_args[0][0]
    assert "json" in run.call_args[0][0]
    assert agent._cost["cost_usd"] == 0.25
    assert agent._cost["claude_calls"] == 1
    # input tokens sum plain + cache-read + cache-creation
    assert agent._cost["input_tokens"] == 6000
    assert agent._cost["output_tokens"] == 800


def test_run_claude_passes_prompt_via_stdin_not_argv(tmp_path, monkeypatch):
    # A batch of postings with real descriptions can exceed the OS's per-argument
    # length limit (MAX_ARG_STRLEN) well before hitting total ARG_MAX, and
    # subprocess raises OSError("Argument list too long") passing it as an argv
    # element. stdin has no such limit — this is the regression guard.
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p.md").write_text("base prompt")
    agent.reset_cost()

    huge_context = "x" * 500_000  # far past a typical argv-string ceiling
    completed = SimpleNamespace(returncode=0, stdout=_claude_envelope("ok"), stderr="")
    with patch.object(agent.subprocess, "run", return_value=completed) as run:
        agent.run_claude("prompts/p.md", context=huge_context)

    argv = run.call_args[0][0]
    assert not any(huge_context in str(a) for a in argv), "prompt must not travel via argv"
    assert run.call_args.kwargs["input"].endswith(huge_context)


def test_run_claude_cost_accumulates_across_calls(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p.md").write_text("x")
    agent.reset_cost()

    completed = SimpleNamespace(returncode=0, stdout=_claude_envelope("a", cost=0.1), stderr="")
    with patch.object(agent.subprocess, "run", return_value=completed):
        agent.run_claude("prompts/p.md")
        agent.run_claude("prompts/p.md")

    assert agent._cost["claude_calls"] == 2
    assert abs(agent._cost["cost_usd"] - 0.2) < 1e-9


def test_run_claude_raises_on_non_json_envelope(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p.md").write_text("x")
    completed = SimpleNamespace(returncode=0, stdout="not json at all", stderr="")
    with patch.object(agent.subprocess, "run", return_value=completed):
        with pytest.raises(RuntimeError, match="non-JSON envelope"):
            agent.run_claude("prompts/p.md")


def test_firecrawl_credits_returns_none_without_key(monkeypatch):
    import agent
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    assert agent.firecrawl_credits_remaining() is None


def test_record_run_stats_appends_history(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()
    agent.record_run_stats({"total": 3, "cost_usd": 0.5})
    agent.record_run_stats({"total": 4, "cost_usd": 0.7})

    history = json.loads((tmp_path / "output" / "run_stats.json").read_text())
    assert [h["total"] for h in history] == [3, 4]
    assert all(h["finished_at"] for h in history)


def test_archive_run_jobs_writes_per_session_copy(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent, "RUNS_DIR", tmp_path / "output" / "runs")
    agent.archive_run_jobs("2026-08-08T14-43-26", [{"title": "Dev", "score": 80}])

    archived = json.loads((tmp_path / "output" / "runs" / "2026-08-08T14-43-26.json").read_text())
    assert archived[0]["title"] == "Dev"


def test_pruning_only_runs_when_history_overflows(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()
    runs = tmp_path / "output" / "runs"
    monkeypatch.setattr(agent, "RUNS_DIR", runs)
    monkeypatch.setattr(agent, "MAX_RUN_HISTORY", 2)

    for i in range(2):
        rid = f"2026-08-0{i + 1}T00-00-00"
        agent.archive_run_jobs(rid, [{"title": f"job{i}"}])
        agent.record_run_stats({"run_id": rid})

    # under the cap: nothing pruned
    assert len(list(runs.glob("*.json"))) == 2

    rid = "2026-08-03T00-00-00"
    agent.archive_run_jobs(rid, [{"title": "job2"}])
    agent.record_run_stats({"run_id": rid})

    # over the cap: oldest archive dropped along with its stats row
    remaining = sorted(p.stem for p in runs.glob("*.json"))
    assert remaining == ["2026-08-02T00-00-00", "2026-08-03T00-00-00"]


def test_run_pipeline_archives_jobs_under_run_id(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.md").write_text("# Resume")
    (tmp_path / "output").mkdir()
    monkeypatch.setattr(agent, "RUNS_DIR", tmp_path / "output" / "runs")

    analyzed = [{"title": "Dev", "url": "https://e.com", "score": 85, "verdict": "apply"}]
    with patch.object(agent, "build_search_config", return_value={"search_queries": ["q"]}), \
         patch.object(agent, "scrape_jobs", return_value=[_rec("https://e.com", "scraped")]), \
         patch.object(agent, "analyze_jobs", return_value=analyzed), \
         patch.object(agent, "firecrawl_credits_remaining", return_value=None), \
         patch.object(agent, "scrape_linkedin_via_apify", return_value=[]), \
         patch.object(agent, "generate_cover_letters"):
        result = agent.run_pipeline()

    archived = json.loads((tmp_path / "output" / "runs" / f"{result['run_id']}.json").read_text())
    assert archived == analyzed
    stats = json.loads((tmp_path / "output" / "run_stats.json").read_text())
    assert stats[-1]["run_id"] == result["run_id"]


def test_record_run_stats_caps_history(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()
    monkeypatch.setattr(agent, "MAX_RUN_HISTORY", 3)
    for i in range(5):
        agent.record_run_stats({"total": i})

    history = json.loads((tmp_path / "output" / "run_stats.json").read_text())
    assert [h["total"] for h in history] == [2, 3, 4]


def test_run_pipeline_emits_all_step_events(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.md").write_text("# Resume")
    (tmp_path / "output").mkdir()

    mock_config = {"search_queries": ["frontend dev remote"]}
    mock_raw_jobs = [{"title": "Dev", "company": "Co", "location": "Remote",
                      "url": "https://example.com", "description": "",
                      "posted_date": "", "source": "example.com"}]
    mock_analyzed = [{"title": "Dev", "company": "Co", "url": "https://example.com",
                      "score": 85, "verdict": "apply", "match_reasons": [],
                      "red_flags": [], "suggested_angle": ""}]

    events = []

    with patch.object(agent, "build_search_config", return_value=mock_config), \
         patch.object(agent, "scrape_jobs", return_value=mock_raw_jobs), \
         patch.object(agent, "analyze_jobs", return_value=mock_analyzed), \
         patch.object(agent, "firecrawl_credits_remaining", side_effect=[500, 460]), \
         patch.object(agent, "scrape_linkedin_via_apify", return_value=[]), \
         patch.object(agent, "generate_cover_letters"):
        result = agent.run_pipeline(on_progress=lambda s, l, st: events.append((s, st)))

    step_statuses = {(s, st) for s, st in events}
    assert (1, "running") in step_statuses
    assert (1, "done") in step_statuses
    assert (2, "running") in step_statuses
    assert (2, "done") in step_statuses
    assert (3, "running") in step_statuses
    assert (3, "done") in step_statuses
    assert (4, "running") in step_statuses
    assert (4, "done") in step_statuses
    assert result["total"] == 1
    assert result["above_threshold"] == 1
    assert result["firecrawl_credits"] == 40  # 500 before, 460 after


def test_run_pipeline_raises_when_resume_missing(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    with pytest.raises(RuntimeError, match="Missing resume.md"):
        agent.run_pipeline()


def test_run_pipeline_works_without_callback(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "resume.md").write_text("# Resume")
    (tmp_path / "output").mkdir()

    mock_config = {"search_queries": ["q"]}
    mock_raw_jobs = [{"title": "Dev", "company": "Co", "location": "Remote",
                      "url": "https://example.com", "description": "",
                      "posted_date": "", "source": "example.com"}]
    mock_analyzed = [{"title": "Dev", "url": "https://example.com", "score": 50,
                      "verdict": "skip", "match_reasons": [], "red_flags": [],
                      "suggested_angle": ""}]

    with patch.object(agent, "build_search_config", return_value=mock_config), \
         patch.object(agent, "scrape_jobs", return_value=mock_raw_jobs), \
         patch.object(agent, "analyze_jobs", return_value=mock_analyzed), \
         patch.object(agent, "firecrawl_credits_remaining", return_value=None), \
         patch.object(agent, "scrape_linkedin_via_apify", return_value=[]), \
         patch.object(agent, "generate_cover_letters"):
        result = agent.run_pipeline()

    assert result["total"] == 1
    assert result["above_threshold"] == 0
    # credit lookup unavailable must report None, not a misleading zero
    assert result["firecrawl_credits"] is None


@pytest.mark.parametrize("reply,expected", [
    ('[{"a": 1}]', [{"a": 1}]),                                    # already bare
    ('```json\n[{"a": 1}]\n```', [{"a": 1}]),                       # fenced
    ('```\n[{"a": 1}]\n```', [{"a": 1}]),                           # fenced, no lang
    ('Now producing the scored output.\n\n```json\n[{"a": 1}]\n```', [{"a": 1}]),  # preamble + fence
    ('Here you go: [{"a": 1}] — hope that helps', [{"a": 1}]),      # prose either side
    ('{"a": 1}', {"a": 1}),                                         # object, for build_queries
])
def test_run_claude_json_recovers_wrapped_payloads(reply, expected, tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p.md").write_text("x")
    with patch.object(agent, "run_claude", return_value=reply):
        assert agent.run_claude_json("prompts/p.md") == expected


def test_run_claude_json_still_raises_on_pure_prose(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p.md").write_text("x")
    reply = "I see prompts/analyze.md has uncommitted changes. What would you like?"
    with patch.object(agent, "run_claude", return_value=reply):
        with pytest.raises(RuntimeError, match="invalid JSON"):
            agent.run_claude_json("prompts/p.md")


def _seed_raw_jobs(tmp_path, count):
    (tmp_path / "output").mkdir(exist_ok=True)
    raw = [{"title": f"Job {i}", "url": f"https://e.com/{i}"} for i in range(count)]
    (tmp_path / "output" / "raw_jobs.json").write_text(json.dumps(raw))
    return raw


def test_analyze_jobs_writes_jobs_json(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    _seed_raw_jobs(tmp_path, 1)

    analyzed = [{"title": "Dev", "score": 85, "verdict": "apply"}]
    with patch.object(agent, "run_claude", return_value=json.dumps(analyzed)):
        result = agent.analyze_jobs()

    assert result == analyzed
    assert json.loads((tmp_path / "output" / "jobs.json").read_text()) == analyzed


def test_analyze_jobs_batches_and_passes_postings_inline(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent, "ANALYSIS_BATCH_SIZE", 2)
    _seed_raw_jobs(tmp_path, 5)

    with patch.object(agent, "run_claude", return_value="[]") as rc:
        agent.analyze_jobs()

    # 5 postings at batch size 2 -> 3 calls
    assert rc.call_count == 3
    contexts = [c.args[1] for c in rc.call_args_list]
    assert "Score these 2 job postings" in contexts[0]
    assert "Score these 1 job postings" in contexts[-1]
    # postings travel in the prompt, not via a file the model must read
    assert "https://e.com/0" in contexts[0]
    assert "https://e.com/4" in contexts[-1]


def test_analyze_jobs_keeps_good_batches_when_one_fails(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent, "ANALYSIS_BATCH_SIZE", 1)
    _seed_raw_jobs(tmp_path, 3)

    # middle batch answers conversationally, exactly the failure seen in the wild
    replies = [json.dumps([{"title": "A", "score": 80}]),
               "I see prompts/analyze.md has uncommitted changes. What would you like?",
               json.dumps([{"title": "C", "score": 70}])]
    with patch.object(agent, "run_claude", side_effect=replies):
        result = agent.analyze_jobs()

    assert [j["title"] for j in result] == ["A", "C"]


def test_analyze_jobs_raises_when_every_batch_fails(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent, "ANALYSIS_BATCH_SIZE", 1)
    _seed_raw_jobs(tmp_path, 2)

    with patch.object(agent, "run_claude", return_value="not json"):
        with pytest.raises(RuntimeError, match="Every analysis batch failed"):
            agent.analyze_jobs()


# ── Apify LinkedIn source ─────────────────────────────────
_APIFY_ITEM = {
    "link": "https://www.linkedin.com/jobs/view/123",
    "title": "AI Engineer",
    "companyName": "Acme",
    "location": "Noida, Uttar Pradesh, India",
    "descriptionText": "Build RAG pipelines.",
    "postedAt": "2026-08-28",
    "seniorityLevel": "Entry level",
    "applicantsCount": 12,
    "employmentType": "Full-time",
}


def test_apify_job_maps_to_posting_shape():
    import agent
    job = agent._apify_job(_APIFY_ITEM)
    assert job["source"] == "linkedin.com"
    assert job["extraction"] == "scraped"       # analyzed, not a manual lead
    assert job["company"] == "Acme"
    assert job["posted_date"] == "2026-08-28"
    assert job["seniority_level"] == "Entry level"
    assert job["applicants_count"] == 12


def test_apify_job_skips_records_without_url_or_title():
    import agent
    assert agent._apify_job({"title": "No link"}) is None
    assert agent._apify_job({"link": "https://x.com/1"}) is None


def test_apify_job_coerces_string_applicants_count():
    # observed live: applicantsCount arrives as '25', not an int
    import agent
    job = agent._apify_job({**_APIFY_ITEM, "applicantsCount": "168"})
    assert job["applicants_count"] == 168
    assert isinstance(job["applicants_count"], int)


def test_apify_job_drops_unparseable_applicants_count():
    import agent
    job = agent._apify_job({**_APIFY_ITEM, "applicantsCount": "over 200"})
    assert "applicants_count" not in job


def test_apify_job_treats_not_applicable_seniority_as_absent():
    # observed live: this actor returns "Not Applicable" as its placeholder for
    # "field not populated" on most jobs — must not be treated as a real value
    import agent
    job = agent._apify_job({**_APIFY_ITEM, "seniorityLevel": "Not Applicable"})
    assert "seniority_level" not in job


def test_apify_job_omits_absent_optional_fields():
    import agent
    job = agent._apify_job({"link": "https://l.com/1", "title": "Dev"})
    assert "seniority_level" not in job
    assert "applicants_count" not in job


def test_scrape_linkedin_skips_without_token(monkeypatch, capsys):
    import agent
    monkeypatch.delenv("APIFY_API_TOKEN", raising=False)
    assert agent.scrape_linkedin_via_apify({"target_roles": ["Dev"]}) == []
    assert "APIFY_API_TOKEN not set" in capsys.readouterr().out


def test_scrape_linkedin_returns_empty_when_actor_fails(monkeypatch):
    import agent
    monkeypatch.setenv("APIFY_API_TOKEN", "t")

    class _Boom:
        def actor(self, _): raise RuntimeError("actor is down")
    import sys, types
    fake = types.ModuleType("apify_client")
    fake.ApifyClient = lambda token: _Boom()
    monkeypatch.setitem(sys.modules, "apify_client", fake)

    # a broken LinkedIn source must not raise — the rest of the run continues
    assert agent.scrape_linkedin_via_apify({"target_roles": ["Dev"]}) == []


def test_scrape_linkedin_collects_and_limits(monkeypatch):
    import agent, sys, types
    monkeypatch.setenv("APIFY_API_TOKEN", "t")
    monkeypatch.setattr(agent, "APIFY_JOB_LIMIT", 10)
    calls = []

    class _Dataset:
        def iterate_items(self): return iter([_APIFY_ITEM])

    class _Actor:
        def call(self, run_input, **kwargs):
            calls.append(run_input)
            return SimpleNamespace(default_dataset_id="d1")

    class _Client:
        def __init__(self, token): pass
        def actor(self, name): return _Actor()
        def dataset(self, _): return _Dataset()

    fake = types.ModuleType("apify_client")
    fake.ApifyClient = _Client
    monkeypatch.setitem(sys.modules, "apify_client", fake)

    jobs = agent.scrape_linkedin_via_apify({"target_roles": ["AI Engineer", "Full Stack Developer"]})

    assert len(calls) == 2                       # remote-India and NCR
    assert calls[0]["limitPerSource"] == 5       # budget split across searches
    assert '"AI Engineer"' in calls[0]["keywords"]
    assert {c["location"] for c in calls} == {"India", "Delhi Metropolitan Area"}
    assert len(jobs) == 2 and all(j["source"] == "linkedin.com" for j in jobs)


# ── retry with backoff ───────────────────────────────────

class _HttpErr(Exception):
    def __init__(self, status_code, msg=""):
        super().__init__(msg or f"HTTP {status_code}")
        self.status_code = status_code


def test_with_retry_recovers_from_transient_errors(monkeypatch):
    import agent
    waits = []
    monkeypatch.setattr(agent, "_sleep", waits.append)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _HttpErr(429)
        return "ok"

    assert agent.with_retry(flaky, "test") == "ok"
    assert calls["n"] == 3
    assert len(waits) == 2 and waits[1] > waits[0]   # backoff grows


def test_with_retry_gives_up_after_max_attempts(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "_sleep", lambda s: None)
    calls = {"n": 0}

    def always_429():
        calls["n"] += 1
        raise _HttpErr(429)

    with pytest.raises(_HttpErr):
        agent.with_retry(always_429, "test")
    assert calls["n"] == agent.RETRY_ATTEMPTS


def test_with_retry_does_not_retry_permanent_errors(monkeypatch):
    import agent
    monkeypatch.setattr(agent, "_sleep", lambda s: pytest.fail("must not wait"))
    calls = {"n": 0}

    def bad_key():
        calls["n"] += 1
        raise _HttpErr(401, "Unauthorized")

    with pytest.raises(_HttpErr):
        agent.with_retry(bad_key, "test")
    assert calls["n"] == 1


def test_is_transient_matches_message_text():
    import agent
    assert agent._is_transient(RuntimeError("Rate limit exceeded"))
    assert agent._is_transient("HTTP Error: 429")
    assert not agent._is_transient(RuntimeError("Website Not Supported"))


def test_backoff_delay_is_exponential_and_capped():
    import agent
    d1, d3 = agent._backoff_delay(1), agent._backoff_delay(3)
    assert 1.5 <= d1 <= 2.5 and 6 <= d3 <= 10
    assert agent._backoff_delay(20) <= agent.RETRY_MAX_DELAY_S * 1.25


def test_run_claude_retries_transient_failure(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    Path("p.md").write_text("prompt")
    monkeypatch.setattr(agent, "_sleep", lambda s: None)
    fail = MagicMock(returncode=1, stdout="", stderr="API Error: 529 overloaded")
    ok = MagicMock(returncode=0, stdout=json.dumps({"result": "hi", "usage": {}, "total_cost_usd": 0}), stderr="")
    with patch("agent.subprocess.run", side_effect=[fail, ok]) as run:
        assert agent.run_claude("p.md") == "hi"
    assert run.call_count == 2


def test_run_claude_does_not_retry_permanent_failure(tmp_path, monkeypatch):
    import agent
    monkeypatch.chdir(tmp_path)
    Path("p.md").write_text("prompt")
    fail = MagicMock(returncode=1, stdout="", stderr="Invalid API key")
    with patch("agent.subprocess.run", return_value=fail) as run:
        with pytest.raises(RuntimeError, match="subprocess failed"):
            agent.run_claude("p.md")
    assert run.call_count == 1
