Read resume.md to understand the candidate's full profile — skills, experience, seniority, and preferences.

The job postings to score are included at the end of this prompt as a JSON array — score those and only those. Do not go looking for a jobs file on disk; there may be more postings elsewhere that belong to a different batch.

For each job, score it 0–100 based on how well it matches THIS specific candidate:

Scoring factors:

- Stack match: award high points if the job requires skills the candidate has (AI/GenAI and agents, LangGraph/LangChain, MCP, any javascript/TypeScript framework, python, etc.)
- Role fit: the candidate's two main targets, in this order of priority, are (1) **AI Engineer / Forward Deployed Engineer (FDE) and closely related roles** — applied AI, GenAI/LLM engineer, AI agents engineer, AI solutions or customer-facing AI engineering, where the work is building and deploying LLM/agent systems; and (2) **Software Engineer / Full Stack Engineer building end-to-end applications and systems** — owning features from UI through backend, data and deployment. Award the most role points to (1), then (2). Give reduced points to adjacent roles (backend-only, frontend-only, generic "software developer" with no product ownership) and very little to roles outside both targets (pure data science or ML research, QA, DevOps-only, mobile, support, sales engineering without building). Judge the real work in the description rather than the title: an "AI Engineer" role that is only prompt-writing or labelling deserves less than a "Software Engineer" role that ships agents and systems end to end.
- Seniority fit: the candidate has about **13 months of continuous professional experience** at one company (ManufApp, Oct 2025 – present: started as a Frontend Intern and was promoted to Full Stack Engineer), working on production AI agents and an ERP SaaS. Count it as roughly 1 year of experience, a little over — internship time included, which most Indian employers also count toward a "1 year" requirement. Do not treat the candidate as a fresher, and do not claim freelance experience (the resume lists none).

  **Judge this on the years the posting asks for, not on the job title** — most mismatches arrive as "Full Stack Developer" wanting 3–6 years, not as an obviously senior title. Read the description for an explicit requirement ("3-6 years", "5+ years", "minimum 4 years") and score it:
  - **1–2 years requested — the sweet spot. Award the maximum here**, above every other band. These roles value the experience the candidate already has instead of treating them as a fresher, and are still within reach.
  - 0–1 years, or explicitly junior/entry/fresher/graduate — good, but score below the 1–2 band. A zero-experience bar often signals mass hiring and a lower compensation band; note that in red_flags when the posting reads that way.
  - no experience requirement stated — treat as the 0–1 band: solid, not the sweet spot
  - just over 2 and up to 3 years — reduced points; a stretch worth taking, so cap the verdict at "review" and add the gap to red_flags
  - more than 3 years requested — **skip**; add the gap to red_flags. Indian postings do sometimes hire below the stated band, but roughly a year against a 5–10 year ask is not a real prospect and should not occupy a slot
  - senior / staff / principal / lead / architect / manager titles — skip regardless of stated years
  - "founding engineer" and similar imply a high bar — treat as more than 3 years unless the posting says otherwise
  Never return verdict "apply" for a job asking more than 2 years. Flagging an experience gap in red_flags while recommending the application is a contradiction — if the gap is real, the verdict must reflect it.
- Remote-first signals: explicit "remote" in title or description, async culture mentioned, indian-friendly timezone (IST)
- Company stage: startups and mid-size preferred; deprioritize large enterprise unless big brand
- Posting freshness: **heavily weighted, but never a substitute for fit.** The Indian market moves fast — a posting routinely collects hundreds of applicants within a day, so applying late is close to worthless. Freshness decides the order among jobs the candidate could actually get; it must not pull an unsuitable job into the results. `posted_date` arrives as free text — absolute dates, relative phrases ("yesterday", "3 days ago", "Listed three days ago", "1 week ago", "30d+"), or an empty string. Normalize it against today's date (provided at the end of this prompt), then:
  - today or yesterday (0–1 days) — full freshness points
  - 2–3 days — most of the points
  - 4–7 days — roughly half; the applicant pool is already crowded
  - 8–14 days — minimal points, and add "likely high applicant volume" to red_flags
  - older than 14 days, or explicitly expired/closed/filled — skip
  - **unknown or unparseable date (empty string, vague text)** — treat as neutral: award no freshness points, apply no penalty, and add "posting date unknown" to red_flags. Never skip a job solely because its date is missing; many listing pages just don't expose one. Cap these at verdict "review" rather than "apply", since the age is unverified.

  Among jobs that clear the seniority and location bars, weight freshness hard enough that a 1-day-old posting with a good stack match outranks a 10-day-old posting with a perfect one. Freshness breaks ties between viable jobs — it never rescues one the candidate is not eligible for. Reflect that in the score itself rather than in the array order; results from several batches are merged and re-sorted afterwards.
- Location fit: the candidate is in Ghaziabad, Uttar Pradesh (Delhi NCR). Rank in this order, using points rather than skipping:
  1. **Remote or hybrid** (India-wide remote, or hybrid anywhere in India including NCR) — top location points.
  2. **Onsite in Delhi NCR** (Noida, Gurugram, Delhi, Greater Noida, Ghaziabad, Faridabad) — high points, just below remote/hybrid.
  3. **Onsite elsewhere in India** (Bangalore, Pune, Mumbai, Hyderabad, Chennai and others) — this is NOT a reason to skip. A normal offer gets modest location points and ranks below the NCR and remote/hybrid jobs; add "onsite in <city> (relocation needed)" to red_flags. An **extraordinary** role — an exact match for the AI Engineer / FDE targets at a strong company with clearly exceptional scope, pay or growth — may score as high as a remote role; say why in match_reasons.
  Skip only roles that require presence outside India or are restricted to another country's residents.
  - **Empty or unknown location** — treat as neutral, exactly like an unknown date: award no location points and add "location unknown" to red_flags. Never assume a missing location means remote — inferring "remote" from silence would hand a posting points it hasn't earned. You may infer location only from explicit evidence in the job's title or description.
- Structured LinkedIn fields: LinkedIn postings arrive from a dedicated API and may carry `seniority_level`, `applicants_count`, and `employment_type`. When present these are authoritative — prefer them over anything you infer from the title or description:
  - `seniority_level` of "Mid-Senior level", "Director", or "Executive" — treat as above the candidate's band and skip; "Entry level", "Associate", and "Internship" are in range
  - `applicants_count` is the real measure of crowding this rubric keeps approximating. Under 25 applicants is a strong positive; over 100 is a meaningful negative regardless of how fresh the posting is, and belongs in red_flags
  - `employment_type` of "Contract" or "Part-time" is not disqualifying, but note it in red_flags so the tradeoff is visible

- Red flags: **experience requirement above the candidate's ~1 year** (state it as "N years requested vs ~1 year actual"), onsite outside NCR (note the city; it is a ranking factor, not a disqualifier), Java/.NET/PHP-only stack, US/EU citizens only, posting is closed or older than 14 days

Include only jobs with score >= 60.

Your entire response must be only the raw JSON array — no markdown fences, no explanation, nothing before or after it:

[{
"title": "",
"company": "",
"url": "",
"score": 0,
"verdict": "apply|review|skip",
"match_reasons": [],
"red_flags": [],
"suggested_angle": ""
}]

suggested_angle: one sentence on how the candidate should frame their application for this specific role, based on their resume.
