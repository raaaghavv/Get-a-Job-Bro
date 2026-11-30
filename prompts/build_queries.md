Read the file resume.md and extract a job search configuration for the candidate.

Output ONLY a valid JSON object — no markdown fences, no explanation, no extra text — in this exact shape:

{
"target_roles": [],
"key_skills": [],
"search_queries": []
}

Rules:

- target_roles: 4–6 job title variants. The candidate's main targets are (1) AI Engineer / Forward Deployed Engineer and related applied-AI, GenAI and agent roles, and (2) Software Engineer / Full Stack Engineer building end-to-end applications and systems. List them first and in that order — only the first four titles are used to search LinkedIn — then add secondary variants such as "Backend Developer". Example order: "AI Engineer", "Forward Deployed Engineer", "Full Stack Engineer", "Software Engineer", "GenAI Engineer", "Backend Developer"
- key_skills: the top 6–8 technologies the candidate is strongest in, extracted from their skills section and work experience (prioritize what appears in both)
- search_queries: 8–10 Firecrawl-ready search strings combining role titles and skills with site: prefixes. Use OR operators for breadth. Cover at minimum: indeed.com, naukri.com, wellfound.com, instahyre.com, cutshort.io, glassdoor.co.in. Do not emit LinkedIn or Reddit queries — LinkedIn is scraped separately through a dedicated API, so a search query for it would only duplicate that work. Weight the remaining slots toward naukri.com, cutshort.io, and instahyre.com — those produce the most usable postings.

Geography — the candidate is based in Ghaziabad, Uttar Pradesh (Delhi NCR). Every query must be anchored to a market that can actually hire them (all of India is in scope; remote/hybrid and NCR are simply weighted most):

- Roughly half the queries target remote/hybrid roles open to India — include `remote India` or `remote` together with `India`.
- Roughly a third target onsite/hybrid roles in Delhi NCR — include `(Noida OR Gurugram OR Gurgaon OR Delhi OR "Delhi NCR")`.
- One or two queries cover hybrid/onsite roles in other Indian tech hubs — include `(Bangalore OR Bengaluru OR Pune OR Hyderabad OR Mumbai)`. These rank lower than remote and NCR unless exceptional, so keep them to the strongest role/skill combinations (AI Engineer / Forward Deployed Engineer first).
- At least a few queries should use the AI-focused titles ("AI Engineer", "Forward Deployed Engineer", "GenAI Engineer", "LLM", "agents") rather than only generic full-stack titles.
- Never emit queries scoped to job boards that serve other countries exclusively (jobstreet.com, onlinejobs.ph, seek.com.au, and similar). A worldwide-remote board is fine; a Philippines- or Indonesia-only board is not.

Example formats for the remaining boards — one remote-India, one NCR-onsite:
"site:wellfound.com (Next.js OR React) (\"Full Stack\" OR \"AI Engineer\") remote India"
"site:naukri.com (\"Full Stack Developer\" OR \"Backend Developer\") (Node.js OR Python) (Noida OR Gurugram OR Delhi)"

Your entire response must be only the raw JSON object — nothing before or after it.
