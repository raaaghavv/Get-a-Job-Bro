# agent.py
import json
import os
import re
import random
import subprocess
import sys
import time
from collections import Counter
from decimal import Decimal
from datetime import datetime, timedelta
from itertools import zip_longest
from pathlib import Path
from urllib.parse import urljoin, urlparse

from dotenv import load_dotenv
from firecrawl import FirecrawlApp

load_dotenv()


# ── retry with backoff ────────────────────────────────────
# External services rate-limit (HTTP 429) and hiccup (502/503/504, timeouts,
# dropped connections). Retrying those after a growing pause usually succeeds;
# anything else (bad key, no credits, "Website Not Supported") fails fast so we
# never burn credits or minutes repeating a call that cannot work.
RETRY_ATTEMPTS = 4          # total tries per call
RETRY_BASE_DELAY_S = 2.0    # waits ~2s, 4s, 8s (+ jitter), capped below
RETRY_MAX_DELAY_S = 60.0
_TRANSIENT_STATUS = {408, 425, 429, 500, 502, 503, 504, 529}
_TRANSIENT_MARKERS = ("429", "rate limit", "rate-limit", "too many requests", "timed out",
                      "timeout", "temporarily unavailable", "service unavailable",
                      "bad gateway", "gateway timeout", "overloaded", "connection reset",
                      "connection aborted", "connection error", "remote end closed")

def _sleep(seconds: float) -> None:
    time.sleep(seconds)  # indirection so tests can skip real waiting

def _is_transient(exc_or_text) -> bool:
    """True if a failure looks temporary (rate limit, server hiccup, network)."""
    if isinstance(exc_or_text, BaseException):
        status = getattr(exc_or_text, "status_code", None) or getattr(
            getattr(exc_or_text, "response", None), "status_code", None)
        if status is not None:
            return status in _TRANSIENT_STATUS
        if isinstance(exc_or_text, (TimeoutError, ConnectionError)):
            return True
        text = str(exc_or_text)
    else:
        text = str(exc_or_text or "")
    text = text.lower()
    return any(m in text for m in _TRANSIENT_MARKERS)

def _backoff_delay(attempt: int) -> float:
    """Exponential delay for the Nth failed attempt (1-based), with jitter."""
    delay = min(RETRY_BASE_DELAY_S * (2 ** (attempt - 1)), RETRY_MAX_DELAY_S)
    return delay * random.uniform(0.75, 1.25)

def with_retry(fn, what: str, attempts: int | None = None):
    """Call fn(); on a transient failure wait (exponential backoff) and retry.

    Non-transient errors, and the final failed attempt, are re-raised unchanged.
    """
    attempts = attempts or RETRY_ATTEMPTS
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as e:
            if attempt >= attempts or not _is_transient(e):
                raise
            delay = _backoff_delay(attempt)
            print(f"    {what}: transient error ({str(e)[:80]}) — retry {attempt}/{attempts - 1} in {delay:.0f}s")
            _sleep(delay)

# ── config ──────────────────────────────────────────────
THRESHOLD = 70
RESUME_FILE = "resume.md"

# Stage 2 (scrape) limits — a search hit is often a listing/category page
# (e.g. ph.jobstreet.com/nextjs-jobs) that contains many postings. We scrape
# each discovered URL and extract the individual postings from it. Cap the
# number of pages scraped per run so credit usage stays bounded.
MAX_PAGES_TO_SCRAPE = 20
SCRAPE_TIMEOUT_MS = 120000  # listing pages are JS-heavy

# Firecrawl permanently refuses these hosts with "Website Not Supported":
# LinkedIn blocks scraping services outright, and Firecrawl does not support
# social media. Scraping them burns a slot and a credit for nothing, so we skip
# the scrape call and keep the search snippet instead — no retry or timeout
# change helps here.
UNSCRAPABLE_HOSTS = {"linkedin.com", "reddit.com"}

# Snippets from those hosts are never analyzed — a title and one line of
# description give Claude nothing to score. They become "leads" for manual
# review instead, but only when they point at one specific posting: LinkedIn
# search results are dominated by category pages ("1000+ Full Stack Developer
# jobs in India") that link to nothing in particular. Hosts absent from this
# map keep all their snippets — the filter suppresses known noise rather than
# whitelisting.
LEAD_URL_PATTERNS = {"linkedin.com": "/jobs/view/"}

# ── LinkedIn via Apify ────────────────────────────────────
# Firecrawl cannot scrape LinkedIn at all, so it only ever reached us as a
# search snippet. This actor queries LinkedIn's public job search directly and
# returns structured postings — including posted date, seniority level and
# applicant count, none of which our scraped sources reliably expose.
# Pay-per-result at $0.001/job, so the limit below is the cost dial.
APIFY_ACTOR = "curious_coder/linkedin-jobs-scraper"
APIFY_JOB_LIMIT = 100
APIFY_TIMEOUT_S = 300
# Hard billing ceiling per actor call. The actor is pay-per-result, so this is
# the backstop if limitPerSource is ignored or the actor misbehaves; Apify aborts
# the run rather than billing past it.
APIFY_MAX_CHARGE_USD = 0.50
# LinkedIn matches these against its own geo taxonomy, where "NCR" is not a term
# and "Delhi" excludes jobs tagged to Noida or Gurugram. "Delhi Metropolitan
# Area" is LinkedIn's own name for the NCR region and covers Noida, Gurugram,
# Faridabad and Ghaziabad — where the candidate actually lives.
APIFY_LOCATIONS = ["India", "Delhi Metropolitan Area"]

# What Firecrawl should pull out of each scraped page.
EXTRACT_PROMPT = (
    "Extract every individual job posting on this page. For each posting capture "
    "the job title, the hiring company, the location, the direct URL to that "
    "specific posting (not this listing/search page), the date it was posted, and "
    "a short description. If the page is already a single job posting, return just "
    "that one. Ignore navigation links, ads, related searches, and other pages."
)
JOB_EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "jobs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "company": {"type": "string"},
                    "location": {"type": "string"},
                    "url": {
                        "type": "string",
                        "description": "Direct link to the individual job posting.",
                    },
                    "posted_date": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["title"],
            },
        }
    },
    "required": ["jobs"],
}

# ── step 0: build search config from resume ───────────────
def build_search_config() -> dict:
    """Ask Claude to extract search config from the resume."""
    config = run_claude_json("prompts/build_queries.md")
    Path("output/search_config.json").write_text(json.dumps(config, indent=2))
    print(f"  Roles: {config.get('target_roles')}")
    print(f"  Skills: {config.get('key_skills')}")
    print(f"  Queries ({len(config.get('search_queries', []))}): ready")
    return config

# ── url canonicalization ──────────────────────────────────
def _canonical_host(host: str) -> str:
    """Collapse www. and two-letter regional prefixes (in.indeed.com,
    uk.linkedin.com, ph.jobstreet.com) so one site isn't treated as many."""
    host = host.lower()
    if host.startswith("www."):
        host = host[4:]
    labels = host.split(".")
    if len(labels) >= 3 and len(labels[0]) == 2:
        host = ".".join(labels[1:])
    return host

def _dedup_key(url: str) -> str:
    """Key for URL deduplication: canonical host + path + query."""
    p = urlparse(url)
    return f"{_canonical_host(p.netloc)}{p.path}?{p.query}"

# ── step 1a: discover candidate pages via search ─────────
def discover_pages(app: "FirecrawlApp", search_queries: list[str]) -> list[dict]:
    """Run each search query and return unique candidate pages.

    A page may be a single posting OR a listing/category page that contains
    many postings — stage 1b sorts that out by scraping.

    Results are interleaved round-robin across queries (first hit of each
    query, then second of each, ...) so the MAX_PAGES_TO_SCRAPE cap doesn't
    starve sources whose queries run later in the list.
    """
    seen_urls: set[str] = set()
    results_per_query: list[list[dict]] = []

    for query in search_queries:
        print(f"  Searching: {query[:70]}...")
        hits: list[dict] = []
        try:
            response = with_retry(lambda: app.search(query, limit=10), "Search")
            for r in response.web or []:
                url = r.url
                if not url or _dedup_key(url) in seen_urls:
                    continue
                seen_urls.add(_dedup_key(url))
                hits.append({
                    "url": url,
                    "title": r.title or "",
                    "description": r.description or "",
                })
        except Exception as e:
            print(f"  Query failed: {e}")
        print(f"    {len(hits)} new result(s)")
        results_per_query.append(hits)

    return [page for group in zip_longest(*results_per_query) for page in group if page]

# ── snippet fallback ──────────────────────────────────────
def _snippet_fallback(page: dict) -> list[dict]:
    """Treat a search snippet as a single posting.

    Used when a scrape fails, yields nothing structured, or is skipped because
    the host is unscrapable. Unknown fields are left empty rather than guessed
    — in particular location, which a search snippet says nothing about;
    claiming "Remote" here would hand every snippet an unearned location score.
    """
    listing_url = page["url"]
    return [{
        "title": page["title"],
        "company": "",
        "location": "",
        "url": listing_url,
        "description": page["description"],
        "posted_date": "",
        "source": _canonical_host(urlparse(listing_url).netloc),
        "extraction": "snippet",
    }]

def _is_lead(job: dict) -> bool:
    """True if a snippet points at one specific posting, not a category page."""
    pattern = LEAD_URL_PATTERNS.get(job.get("source", ""))
    return pattern is None or pattern in job.get("url", "")

def split_leads(jobs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split scraped postings (analyzable) from snippet leads (manual review).

    Snippets never reach the analyzer: in a 260-posting run, 31 snippets were
    scored and 0 survived into the output, because a title alone cannot compete
    with a fully scraped posting. They go to the leads list instead.
    """
    analyzable = [j for j in jobs if j.get("extraction") == "scraped"]
    snippets = [j for j in jobs if j.get("extraction") == "snippet"]
    leads = [j for j in snippets if _is_lead(j)]

    dropped = Counter(j["source"] for j in snippets if not _is_lead(j))
    if dropped:
        print(f"  Dropped {sum(dropped.values())} category-page snippet(s): {dict(dropped)}")
    print(f"  {len(analyzable)} posting(s) to analyze; {len(leads)} lead(s) for manual review")
    return analyzable, leads

def merge_leads(existing: list[dict], new: list[dict], today: str) -> list[dict]:
    """Accumulate leads across runs so an unreviewed one never disappears.

    A lead that stops showing up in search keeps its entry (and its original
    first_seen); marking it in the UI is what takes it off the list.
    """
    merged = {_dedup_key(j["url"]): dict(j) for j in existing if j.get("url")}
    for job in new:
        if not job.get("url"):
            continue
        key = _dedup_key(job["url"])
        if key in merged:
            merged[key]["last_seen"] = today
        else:
            merged[key] = {**job, "first_seen": today, "last_seen": today}
    return list(merged.values())

# ── step 1b: scrape each page and extract individual postings ─
def extract_postings(app: "FirecrawlApp", page: dict) -> list[dict]:
    """Scrape one page and extract the individual job postings it contains.

    Falls back to the search snippet (treated as a single posting) if the
    scrape fails or the page yields no structured postings, so we never lose
    a result that was already an individual posting.
    """
    listing_url = page["url"]
    source = _canonical_host(urlparse(listing_url).netloc)

    try:
        doc = with_retry(lambda: app.scrape(
            listing_url,
            formats=[{"type": "json", "prompt": EXTRACT_PROMPT, "schema": JOB_EXTRACT_SCHEMA}],
            only_main_content=True,
            timeout=SCRAPE_TIMEOUT_MS,
        ), f"Scrape {source}")
    except Exception as e:
        print(f"    Scrape failed ({source}): {e} — keeping search snippet")
        return _snippet_fallback(page)

    data = doc.json if isinstance(doc.json, dict) else {}
    raw_postings = data.get("jobs") or []
    if not raw_postings:
        return _snippet_fallback(page)

    postings: list[dict] = []
    for p in raw_postings:
        if not isinstance(p, dict) or not (p.get("title") or "").strip():
            continue
        # Resolve the posting URL relative to the page; fall back to the page URL.
        posting_url = (p.get("url") or "").strip()
        posting_url = urljoin(listing_url, posting_url) if posting_url else listing_url
        postings.append({
            "title": p.get("title", "").strip(),
            "company": (p.get("company") or "").strip(),
            "location": (p.get("location") or "").strip(),
            "url": posting_url,
            "description": (p.get("description") or "").strip(),
            "posted_date": (p.get("posted_date") or "").strip(),
            "source": source,
            "extraction": "scraped",
        })
    return postings or _snippet_fallback(page)

# ── step 1: search → scrape → individual postings ─────────
def scrape_jobs(search_queries: list[str]) -> list[dict]:
    app = FirecrawlApp(api_key=os.environ["FIRECRAWL_API_KEY"])

    pages = discover_pages(app, search_queries)
    print(f"  Discovered {len(pages)} candidate pages; scraping up to {MAX_PAGES_TO_SCRAPE}...")

    seen_urls: set[str] = set()
    jobs: list[dict] = []
    scraped = 0

    for page in pages:
        host = _canonical_host(urlparse(page["url"]).netloc)

        # Unscrapable hosts never consume a scrape slot — we already know the
        # call would fail, so take the snippet and move on.
        if host in UNSCRAPABLE_HOSTS:
            print(f"  Snippet ({host}): {page['url'][:60]}...")
            postings = _snippet_fallback(page)
        else:
            if scraped >= MAX_PAGES_TO_SCRAPE:
                continue
            print(f"  Scraping: {page['url'][:70]}...")
            postings = extract_postings(app, page)
            scraped += 1

        for job in postings:
            url = job["url"]
            if not url or _dedup_key(url) in seen_urls:
                continue
            seen_urls.add(_dedup_key(url))
            jobs.append(job)

    by_source = Counter(j["source"] for j in jobs)
    by_extraction = Counter(j["extraction"] for j in jobs)
    print(f"  Scraped {scraped} page(s); {len(jobs)} posting(s) "
          f"({by_extraction['scraped']} scraped, {by_extraction['snippet']} snippet)")
    print(f"  By source: {dict(by_source.most_common())}")

    return jobs

# ── run cost accounting ───────────────────────────────────
# Every Claude call reports its own cost, so we accumulate per run rather than
# guessing. Reset at the start of each pipeline run; the server serialises runs
# behind a lock, so a single module-level tally is safe.
_cost = {"cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0, "claude_calls": 0}

def reset_cost() -> None:
    _cost.update(cost_usd=0.0, input_tokens=0, output_tokens=0, claude_calls=0)

def firecrawl_credits_remaining() -> int | None:
    """Remaining Firecrawl credits, or None if unavailable.

    Snapshotting this before and after a run captures searches as well as
    scrapes; per-document credits_used would miss the search calls.
    """
    try:
        return FirecrawlApp(api_key=os.environ["FIRECRAWL_API_KEY"]).get_credit_usage().remaining_credits
    except Exception:
        return None

# ── LinkedIn via Apify ────────────────────────────────────
def _apify_job(item: dict) -> dict | None:
    """Map one actor result onto our posting shape.

    Keeps the LinkedIn-only extras the analyzer can use — seniority_level and
    applicants_count answer exactly the two questions our scraped sources leave
    unanswered ("is this pitched above me?" and "how crowded is it?").
    """
    url = (item.get("link") or "").strip()
    title = (item.get("title") or "").strip()
    if not url or not title:
        return None
    job = {
        "title": title,
        "company": (item.get("companyName") or "").strip(),
        "location": (item.get("location") or "").strip(),
        "url": url,
        "description": (item.get("descriptionText") or "").strip()[:2000],
        "posted_date": (item.get("postedAt") or "").strip(),
        "source": "linkedin.com",
        "extraction": "scraped",
    }
    # "Not Applicable" is this actor's placeholder for "field not populated",
    # observed on essentially every job in a live sample — treat it as absent
    # rather than a real value, so analyze.md's seniority-level rule doesn't
    # key off a placeholder.
    seniority = item.get("seniorityLevel")
    if seniority and seniority != "Not Applicable":
        job["seniority_level"] = seniority
    # applicantsCount arrives as a numeric string ('25'); coerce so analyze.md's
    # numeric comparisons (under 25 / over 100) work rather than string-compare.
    applicants = item.get("applicantsCount")
    if applicants not in (None, ""):
        try:
            job["applicants_count"] = int(str(applicants).replace(",", "").strip())
        except ValueError:
            pass  # unparseable — omit rather than pass through a bad value
    if item.get("employmentType"):
        job["employment_type"] = item["employmentType"]
    return job

def scrape_linkedin_via_apify(config: dict) -> list[dict]:
    """Pull structured LinkedIn postings through the Apify actor.

    Returns [] rather than raising on any failure: these actors work by getting
    past LinkedIn's blocking and break periodically when LinkedIn changes it.
    A dead LinkedIn source must not take the whole run down with it.
    """
    token = os.environ.get("APIFY_API_TOKEN")
    if not token:
        print("  APIFY_API_TOKEN not set — skipping LinkedIn")
        return []

    roles = config.get("target_roles") or ["Full Stack Developer"]
    keywords = " OR ".join(f'"{r}"' for r in roles[:4])
    # Split the budget across remote-India and NCR, mirroring the query rules.
    searches = [{"keywords": keywords, "location": loc} for loc in APIFY_LOCATIONS]
    per_search = max(1, APIFY_JOB_LIMIT // len(searches))

    try:
        from apify_client import ApifyClient
        client = ApifyClient(token)
    except Exception as e:
        print(f"  Apify client unavailable — skipping LinkedIn: {e}")
        return []

    jobs: list[dict] = []
    for search in searches:
        run_input = {**search, "limitPerSource": per_search}
        print(f"  Apify LinkedIn: {search['location']} (limit {per_search})...")
        try:
            def _run_actor(run_input=run_input):
                run = client.actor(APIFY_ACTOR).call(
                    run_input=run_input,
                    max_items=per_search,
                    max_total_charge_usd=Decimal(str(APIFY_MAX_CHARGE_USD)),
                    run_timeout=timedelta(seconds=APIFY_TIMEOUT_S),
                )
                return list(client.dataset(run.default_dataset_id).iterate_items())
            # Each Apify attempt is a billed run, so retry once, not 3 times.
            items = with_retry(_run_actor, "Apify LinkedIn", attempts=2)
        except Exception as e:
            print(f"    Apify run failed: {e}")
            continue
        mapped = [j for j in (_apify_job(i) for i in items) if j]
        print(f"    {len(mapped)} posting(s)")
        jobs.extend(mapped)

    return jobs

# ── claude runner ─────────────────────────────────────────
def run_claude(prompt_file: str, context: str = "") -> str:
    """Run a Claude prompt file and return the text result.
    Read tool is allowed so Claude can read resume/jobs files.
    Write tool is not allowed, forcing Claude to print output instead.
    Optional context is appended to the prompt for inline data injection.

    Uses --output-format json so each call reports its own token usage and
    cost; the model's actual answer comes back in the "result" field.
    """
    prompt = Path(prompt_file).read_text(encoding="utf-8")
    if context:
        prompt = prompt + "\n" + context
    # The prompt goes on stdin, not argv: a batch of ~75 job postings (Apify's
    # descriptions run long) can exceed the OS's ARG_MAX for a single argument
    # ("Argument list too long"), which a CLI arg has no way around.
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        result = subprocess.run(
            ["claude", "-p", "--output-format", "json", "--allowedTools", "Read"],
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=".",
        )
        if result.returncode == 0:
            break
        print(f"Claude error: {result.stderr}")
        if attempt >= RETRY_ATTEMPTS or not _is_transient(f"{result.stderr}\n{result.stdout}"):
            raise RuntimeError("Claude subprocess failed")
        delay = _backoff_delay(attempt)
        print(f"    Claude: transient error — retry {attempt}/{RETRY_ATTEMPTS - 1} in {delay:.0f}s")
        _sleep(delay)

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Claude returned non-JSON envelope for {prompt_file}: {e}")

    usage = payload.get("usage") or {}
    _cost["cost_usd"] += payload.get("total_cost_usd") or 0.0
    _cost["input_tokens"] += sum(usage.get(k, 0) or 0 for k in
                                 ("input_tokens", "cache_read_input_tokens",
                                  "cache_creation_input_tokens"))
    _cost["output_tokens"] += usage.get("output_tokens", 0) or 0
    _cost["claude_calls"] += 1
    return (payload.get("result") or "").strip()

_FENCE_RE = re.compile(r"```(?:json)?\s*(.+?)\s*```", re.S)

def _extract_json(raw: str) -> str:
    """Pull the JSON payload out of a reply that carries prose or fences.

    The prompts ask for bare JSON, but the model intermittently prefixes a
    sentence ("Now producing the scored output.") or wraps the array in a
    ```json fence. That is a formatting slip around otherwise valid data, so
    recover it rather than discarding the whole batch.
    """
    fenced = _FENCE_RE.search(raw)
    if fenced:
        return fenced.group(1).strip()
    # No fence — take the outermost array or object embedded in the prose.
    for opener, closer in (("[", "]"), ("{", "}")):
        start, end = raw.find(opener), raw.rfind(closer)
        if start != -1 and end > start:
            return raw[start:end + 1]
    return raw

def run_claude_json(prompt_file: str, context: str = ""):
    """Run a Claude prompt that must return JSON, and parse it."""
    raw = run_claude(prompt_file, context)
    if not raw:
        raise RuntimeError(f"Claude returned empty output for {prompt_file}")
    for candidate in (raw, _extract_json(raw)):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as e:
            last_error = e
    raise RuntimeError(
        f"Claude returned invalid JSON for {prompt_file}: {last_error}\n---\n{raw[:300]}")

# ── step 2: analyze scraped jobs via Claude ───────────────
# Postings are sent inline, in batches, rather than having Claude read the file
# itself: the Read tool stops at 2000 lines, so once a run passed ~200 postings
# it silently handed the model a truncated array and got prose back instead of
# JSON. Batching also means one bad response costs one batch, not the whole run.
ANALYSIS_BATCH_SIZE = 75

def analyze_jobs() -> list[dict]:
    """Score raw_jobs.json in batches and write output/jobs.json."""
    today = datetime.now().strftime("%Y-%m-%d")
    raw = json.loads(Path("output/raw_jobs.json").read_text(encoding="utf-8"))
    batches = [raw[i:i + ANALYSIS_BATCH_SIZE] for i in range(0, len(raw), ANALYSIS_BATCH_SIZE)]

    all_jobs: list[dict] = []
    failed = 0
    for n, batch in enumerate(batches, 1):
        print(f"  Analyzing batch {n}/{len(batches)} ({len(batch)} postings)...")
        context = (f"Today's date is {today}.\n\n"
                   f"Score these {len(batch)} job postings:\n\n{json.dumps(batch, indent=2)}")
        try:
            scored = run_claude_json("prompts/analyze.md", context=context)
        except RuntimeError as e:
            print(f"  Batch {n} failed — skipping it, keeping the rest: {e}")
            failed += 1
            continue
        if isinstance(scored, list):
            all_jobs.extend(scored)
        else:
            print(f"  Batch {n} returned {type(scored).__name__} instead of a list — skipping")
            failed += 1

    # An empty result is a legitimate answer (nothing cleared the bar); only a
    # batch that errored or came back malformed counts as a failure.
    if batches and failed == len(batches):
        raise RuntimeError("Every analysis batch failed — see the errors above.")
    if failed:
        print(f"  {failed} of {len(batches)} batches failed; kept {len(all_jobs)} job(s) from the rest")

    Path("output/jobs.json").write_text(json.dumps(all_jobs, indent=2))
    return all_jobs

# ── cover letters ─────────────────────────────────────────
def _slug(text: str, max_len: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:max_len]

def generate_cover_letters(jobs: list[dict]):
    out_dir = Path("output/cover_letters")
    out_dir.mkdir(parents=True, exist_ok=True)

    for job in jobs:
        company = job.get("company") or "unknown"
        title = job.get("title") or "role"
        slug = f"{_slug(company)}__{_slug(title)}"
        out_path = out_dir / f"{slug}.md"

        print(f"  Writing cover letter: {company} — {title[:50]}...")
        try:
            letter = run_claude("prompts/cover_letter.md", context=json.dumps(job, indent=2))
            out_path.write_text(letter, encoding="utf-8")
        except Exception as e:
            print(f"  Failed for {slug}: {e}")

MAX_RUN_HISTORY = 50
RUNS_DIR = Path("output/runs")

def archive_run_jobs(run_id: str, jobs: list[dict]) -> None:
    """Keep this run's analyzed jobs so past sessions stay browsable.

    output/jobs.json is overwritten every run; this is the per-session copy.
    """
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / f"{run_id}.json").write_text(json.dumps(jobs, indent=2))

def _prune_run_archives(keep_ids: set[str]) -> None:
    """Drop archived job lists for runs that fell out of the history window."""
    if not RUNS_DIR.exists():
        return
    for path in RUNS_DIR.glob("*.json"):
        if path.stem not in keep_ids:
            path.unlink()

def record_run_stats(result: dict) -> None:
    """Append this run's cost to output/run_stats.json.

    Kept as history rather than a single value so cost can be compared across
    runs, and so the UI can show the last run's figures after a page reload.
    """
    path = Path("output/run_stats.json")
    try:
        history = json.loads(path.read_text()) if path.exists() else []
    except json.JSONDecodeError:
        history = []
    history.append({"finished_at": datetime.now().isoformat(timespec="seconds"), **result})
    kept = history[-MAX_RUN_HISTORY:]
    path.write_text(json.dumps(kept, indent=2))
    # Only prune when the window actually dropped something — a corrupt or
    # missing stats file must not take every archive down with it.
    if len(history) > len(kept):
        _prune_run_archives({r["run_id"] for r in kept if r.get("run_id")})

# ── pipeline orchestrator ──────────────────────────────────
def run_pipeline(on_progress=None) -> dict:
    """Run the full 4-step pipeline.

    Calls on_progress(step, label, status) at each stage where:
      step   — int 1-4
      label  — human-readable step name
      status — "running" or "done"

    Returns job counts plus what the run cost — Claude tokens/dollars and
    Firecrawl credits. Raises RuntimeError on any failure.
    """
    def emit(step, label, status):
        if on_progress:
            on_progress(step, label, status)

    Path("output").mkdir(exist_ok=True)

    if not Path(RESUME_FILE).exists():
        raise RuntimeError(f"Missing {RESUME_FILE} — add your resume before running.")

    reset_cost()
    run_id = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    credits_before = firecrawl_credits_remaining()

    emit(1, "Building search config", "running")
    config = build_search_config()
    search_queries = config.get("search_queries", [])
    if not search_queries:
        raise RuntimeError("No search queries generated — check prompts/build_queries.md")
    emit(1, "Building search config", "done")

    emit(2, "Scraping jobs", "running")
    jobs = scrape_jobs(search_queries)

    # LinkedIn comes from Apify rather than Firecrawl, which cannot scrape it.
    # Dedupe against what Firecrawl found so a posting seen both ways counts once;
    # the Apify record wins because it carries a real date and seniority level.
    apify_jobs = scrape_linkedin_via_apify(config)
    if apify_jobs:
        apify_keys = {_dedup_key(j["url"]) for j in apify_jobs}
        jobs = apify_jobs + [j for j in jobs if _dedup_key(j["url"]) not in apify_keys]
        print(f"  LinkedIn via Apify: {len(apify_jobs)} posting(s) merged")

    if not jobs:
        raise RuntimeError("No jobs found — check your FIRECRAWL_API_KEY or search queries.")

    analyzable, leads = split_leads(jobs)
    Path("output/raw_jobs.json").write_text(json.dumps(analyzable, indent=2))

    leads_file = Path("output/leads.json")
    existing = json.loads(leads_file.read_text()) if leads_file.exists() else []
    leads_file.write_text(json.dumps(
        merge_leads(existing, leads, datetime.now().strftime("%Y-%m-%d")), indent=2))
    emit(2, "Scraping jobs", "done")

    emit(3, "Analyzing & scoring", "running")
    all_jobs = analyze_jobs()
    emit(3, "Analyzing & scoring", "done")

    emit(4, "Generating cover letters", "running")
    good_jobs = [j for j in all_jobs if j.get("score", 0) >= THRESHOLD]
    apply_jobs = [j for j in good_jobs if j.get("verdict") == "apply"]
    if apply_jobs:
        generate_cover_letters(apply_jobs)
    emit(4, "Generating cover letters", "done")

    credits_after = firecrawl_credits_remaining()
    firecrawl_credits = (credits_before - credits_after
                         if credits_before is not None and credits_after is not None else None)

    archive_run_jobs(run_id, all_jobs)
    result = {
        "run_id": run_id,
        "total": len(all_jobs),
        "above_threshold": len(good_jobs),
        "firecrawl_credits": firecrawl_credits,
        **_cost,
    }
    record_run_stats(result)
    print(f"  Cost — ${result['cost_usd']:.2f} over {result['claude_calls']} Claude call(s); "
          f"{result['input_tokens']:,} in / {result['output_tokens']:,} out tokens; "
          f"{firecrawl_credits if firecrawl_credits is not None else '?'} Firecrawl credits")
    return result

# ── main pipeline ─────────────────────────────────────────
def run():
    def print_progress(step, label, status):
        if status == "running":
            print(f"\nStep {step}: {label}...")

    try:
        result = run_pipeline(on_progress=print_progress)
        print(f"\nDone! {result['above_threshold']} of {result['total']} jobs above threshold ({THRESHOLD})")
    except RuntimeError as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    # A run takes minutes and its progress lines are the only feedback. Python
    # block-buffers stdout when it is a pipe (`agent.py | tee run.log`), which
    # hides every print until the process exits — force line buffering so the
    # log stays live whether it goes to a terminal or a pipe.
    sys.stdout.reconfigure(line_buffering=True)
    run()
