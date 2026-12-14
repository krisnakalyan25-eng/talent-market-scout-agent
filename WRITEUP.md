# TalentScout AI | Technical write-up

## Why the workflow pauses

"Engineer in Texas" could describe several professions and markets. A Streamlit dashboard and CLI share a typed LangGraph workflow. Gemini extracts hiring requirements through Pydantic schemas. An ambiguous request triggers clarification. The second pause lets the recruiter approve, edit search controls or cancel before Adzuna collection. Both use `interrupt()` and `Command(resume=...)` on the same MemorySaver thread. A restart loses checkpoints.

## From request to evidence

Python validates Gemini's tool selections against the approved plan, paginates Adzuna results and deduplicates by ID or detailed job content. Rules check obvious occupation and location matches. Gemini reviews ambiguous cases in batches. Positive classifications require supporting text. Caching reduces repeated work as the window expands twice, but can preserve mistakes.

Python calculates demand and salary quartiles from comparable range midpoints. LangGraph `Send` distributes groups of ten descriptions. Workers validate skill mentions against excerpts. A reducer collects results and an ordered merge counts each normalized skill once per ad. One Pydantic market brief drives JSON and Markdown. Structured operations allow at most two attempts. Valid partial rows survive, missing decisions stay uncertain and synthesis has a deterministic fallback.

## What the final Austin run showed

The [final brief](samples/final_austin/brief.md) covers Software Engineer in Austin. Over 90 days, 566 ads yielded 254 unique records. Of these, 84 were relevant across 55 employers, 25 were rejected and 145 remained uncertain. Gemini HTTP 503 errors exhausted three relevance operations. All affected skill batches recovered. Nine batches peaked at two concurrent workers. Total verification took 101.78 seconds.

All 84 ads were processed. Only 57 (67.86%) contained validated skills. Review found zero occupational titles among 100 labels covering 139 mentions. None of 46 pay disclosures had verified periods. The brief withheld a salary band. The 16-ad shortfall and uncertain matches limit confidence. Job ads measure advertised demand, leaving candidate supply unknown.

## Operation and next steps

Public live access uses server credentials. Defaults cap starts at two per session and ten per UTC day per process, with two concurrent executions. The offline suite passed 117 tests. The dashboard preserves historical Bangalore and Austin samples. I would next label uncertain ads to measure missed matches, review skill synonyms and verify salary periods at source.
