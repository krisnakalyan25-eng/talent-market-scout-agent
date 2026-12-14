# Talent Market Scout Agent

Turn a hiring request into a market brief backed by job advertisements. A recruiter can see which employers are advertising, what skills appear in the sample and whether the pay evidence supports a salary band. The agent asks for missing details before searching. A shortfall is reported openly so that a small or incomplete sample is easy to spot.

## Explore two genuine runs

Both runs used Adzuna and Gemini on 14 December 2026. Open the saved reports without credentials or network access.

| Measure | Clear request · Bangalore | Ambiguous request · Austin |
|---|---:|---:|
| Confirmed role | Data Analyst | Software Engineer |
| Clarification rounds | 0 | 1 |
| Raw ads | 666 | 660 |
| Duplicates removed | 413 | 366 |
| Unique ads | 253 | 294 |
| Relevant / rejected / uncertain | 69 / 120 / 64 | 72 / 60 / 162 |
| Shortfall against 100 | 31 | 28 |
| Identified employers / distinct titles | 58 / 38 | 48 / 42 |
| Ads within 7 / 30 / 60 / 90 days | 14 / 38 / 53 / 69 | 20 / 44 / 64 / 72 |
| Disclosed pay | 8 (11.59%) | 39 (54.17%) |
| Comparable ranges | 0 | 0 |
| Skills processed | 69 of 69 | 72 of 72 |
| Search errors / recorded LLM failures | 0 / 0 | 0 / 0 |
| Directional outlook | Competitive, Low | Competitive, Low |

- **Bangalore** · [Brief](samples/clear_request/brief.md) · [JSON](samples/clear_request/brief.json) · [Run notes](samples/clear_request/run_notes.md)
- **Austin** · [Brief](samples/ambiguous_request/brief.md) · [JSON](samples/ambiguous_request/brief.json) · [Actual questions and answers](samples/ambiguous_request/run_notes.md)

Both searches expanded twice. Neither reached 100 relevant postings. All disclosed ranges lacked a verified pay period. In Austin another 33 estimates were predicted. Public copies omit URL query strings and retain job IDs. The saved data are snapshots. Ads expire and repeat searches can return different results.

## Run locally

Use standard 64-bit Python 3.12 and a terminal in the repository root. The commands below use Windows PowerShell and the Python launcher. Install Python 3.12 from [Python.org](https://www.python.org/downloads/) if needed. No activation is required.

~~~powershell
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
~~~

On macOS or Linux use `python3.12 -m venv .venv` and replace the Windows interpreter path with `.venv/bin/python`.

### Offline verification

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
~~~

The 63 regression tests use fixtures, mocked providers and network blocking. No provider account is needed. The standalone scripts `check_adzuna.py`, `check_relevance.py` and `check_tool_calling.py` can contact live services. Keep them out of offline test runs.

### Live execution

Obtain Gemini access and Adzuna application credentials. Choose a Gemini model available to your account that supports structured output and tool calling. Copy the template only if the local file is absent.

~~~powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
~~~

| Variable | Local value to supply |
|---|---|
| `GOOGLE_API_KEY` | Gemini API key |
| `GEMINI_MODEL` | Enabled Gemini model name |
| `ADZUNA_APP_ID` | Adzuna application ID |
| `ADZUNA_APP_KEY` | Adzuna application key |

Save the file privately. Live calls can consume quota and incur charges. Hiring inputs and posting excerpts are sent to model services. Avoid personal or confidential information.

~~~powershell
.\.venv\Scripts\python.exe main.py
~~~

Try “I want to hire a Data Analyst in Bangalore, India.” For the clarification path enter “I want to hire an Engineer in Texas.” Answer the specialization and location questions with “Software Engineer” and “Austin, Texas, United States” respectively. Follow the actual question order. Successful collections write UTF-8 `brief.json` and `brief.md` under `reports/<thread_id>/`. The CLI prints the destination. Keep these raw runs private. Review URLs and user answers before sharing.

## Architecture

Python 3.12 runs a LangGraph state machine. LangChain connects Gemini to Pydantic schemas and a Python tool. Requests handles the Adzuna REST calls. Python handles statistics and formatting. pytest exercises the paths offline.

~~~mermaid
flowchart TD
    Start([START]) --> I[intake]
    I --> R{Intake route}
    R -->|ambiguous| C[clarify / interrupt]
    C -->|Command resume| V[resolve_clarification]
    V --> R
    R -->|unresolved| U[unresolved] --> E([END])
    R -->|model failure| E
    R -->|confirmed| P[plan_search]
    P -->|failure| E
    P -->|valid plan| T[select_search_tools]
    T -->|no valid calls| E
    T --> X[execute_search_tools]
    X -->|raw jobs| G[paginate_jobs] --> D[deduplicate_jobs]
    X -->|no raw jobs| D
    D --> F[filter_relevant_jobs]
    F -->|more evidence needed and allowed| B[broaden_search] --> D
    F -->|target or stop condition| K[finalize_collection]
    K --> A[analyze_demand] --> H[analyze_compensation]
    H -->|collection failed| E
    H -->|collection completed| S[analyze_skills]
    S --> M[generate_market_brief] --> E
~~~

### From request to evidence

1. **Clarify.** `AgentState` is a TypedDict with a required request and optional fields populated by nodes. Conditional edges inspect status and data. Gemini produces a Pydantic `HiringRequest`. Missing or ambiguous role or geography can trigger up to two clarification rounds. `interrupt()` pauses the graph. The CLI resumes with `Command(resume=answers)` under the same thread ID. MemorySaver keeps checkpoints in the current process. The graph recursion limit is 40.
2. **Plan and retrieve.** A validated `SearchPlan` preserves confirmed constraints. The primary role comes first among up to five deduplicated titles. Supported markets are India, the US, the UK, Canada and Australia. LangChain `bind_tools` exposes the `@tool` search function. Python checks selected titles and reconstructs arguments from the plan. The API returns normalized postings including location hierarchy, salary metadata and source URL.
3. **Bound requests.** Fetch up to 50 ads per page. Initial pagination allows up to three pages per title, six extra requests and 300 raw ads. Timeouts, connection failures and selected server errors get up to three attempts with exponential waits. Authentication failures and rate limits stop further searches. Partial successes remain usable. If all collection calls fail, the graph marks evidence unavailable and skips brief generation.
4. **Remove duplicates.** Match source plus ID, or normalized title, company, location and description when all identifying fields are present and the description has at least 80 normalized characters.
5. **Assess relevance.** Clear occupational matches need compatible geography and no explicit seniority or work-mode constraint. The matcher checks city, known aliases and structured area data. Obvious occupational mismatches are rejected. Gemini reviews the remaining postings in groups of 20 using up to 3,000 description characters. Positive decisions require verified location and at least four consecutive normalized words from the supplied duties. This check verifies text presence, not semantic accuracy. Uncertain ads stay separate.
6. **Reuse and broaden.** A SHA-256 key covers posting and request evidence. Reuse decisions within the run, excluding failed classifications and unsupported positive excerpts. Below 100 relevant ads, widen the time window from 30 to 60 to 90 days without changing location. Each expansion allows six requests. Reprocess the accumulated pool with a 900-raw-ad ceiling.

### From evidence to recommendations

- **Demand.** Count unique relevant ads, employers, titles and cumulative posting ages. Show missing values, coverage and the collection shortfall. Advertisements can cover multiple vacancies.
- **Compensation.** Count confirmed non-predicted disclosures, including valid one-sided pay. Require positive finite ordered bounds, a known prediction flag, market currency and a verified period for statistics. Group hourly, monthly and annual data separately. Use range midpoints, median and inclusive linearly interpolated quartiles. Two observations are required for quartiles. Recommend the middle 50% of the largest group only with at least five observations. No exchange rates or annualization are assumed.
- **Skills.** Gemini extracts verbatim mentions from up to 2,000 characters per description in batches of ten. Validate global posting indices, normalize known aliases and count each skill once per ad. Allow two attempts per batch and record failed or missing coverage.
- **Synthesis.** Pydantic constrains Gemini to supported title and skill choices. Python constructs and validates the summary, insights, recommendations, hiring outlook and run notes. Two unsuccessful synthesis attempts trigger a labeled deterministic fallback. Both formats come from the same `MarketBrief`.

### Confidence and outlook

Insight confidence starts Low below 10 supporting postings, Medium at 10–49 and High at 50+. Coverage below 50% of relevant ads forces Low. Below 80% or with a collection shortfall, the maximum is Medium. Skills confidence uses analyzed descriptions, not the frequency of each skill.

The directional outlook defaults to Competitive with Low confidence for fewer than 30 ads, fewer than five employers or search/relevance errors. Otherwise 100+ ads from 20+ employers within 30 days give Hard to fill. Fewer than 50 ads over at least 60 days give Favourable. Remaining cases are Competitive. Confidence is at most Medium and falls to Low on shortfall. These are project heuristics. Candidate supply is unmeasured.

## Repository map

~~~text
main.py                 CLI, thread, resume and export
config.py               Environment loading
agent/
  graph.py              Nodes, conditional edges and checkpoints
  state.py              Typed graph fields
  nodes.py              Workflow steps and collection limits
  prompts.py            Model instructions
  schemas.py            Intake, plan and relevance contracts
  tools.py              Adzuna requests and retries
  analysis.py           Matching, deduplication and statistics
  report.py             Skills, synthesis, validation and rendering
tests/                  Offline regression suite
samples/                Two sanitized runs and notes
requirements.txt        Pinned dependencies
.env.example            Configuration template
~~~

## Limitations and next steps

Provider coverage, duplicate heuristics and truncated descriptions affect counts. The Austin sample has 162 uncertain ads. Skill synonyms remain imperfect. A process restart loses in-memory checkpoints. Future work should evaluate classification on manually labeled examples, verify salary periods with authoritative metadata, expand skill aliases and use durable checkpoints for restart recovery.

See the [technical write-up](WRITEUP.md) and [interview guide](INTERVIEW_GUIDE.md).
