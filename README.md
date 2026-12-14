# TalentScout AI | Talent Market Scout Agent
## Live Demo

- [Launch TalentScout AI](https://talent-market-scout-agent-auqycjkcwtjj3hxwhkktxd.streamlit.app/)
- [GitHub Repository](https://github.com/krisnakalyan25-eng/talent-market-scout-agent)

The deployed application supports live talent market analysis,
human-in-the-loop clarification, search plan approval,
interactive market insights, and JSON/Markdown report downloads.

Live analysis is subject to provider availability and application
usage limits. Sample reports are available without API calls.
Turn a hiring request into a market brief backed by job advertisements. A recruiter can see which employers are advertising, what skills appear in the sample and whether the pay evidence supports a salary band. The agent asks for missing details before searching. A shortfall is reported openly so that a small or incomplete sample is easy to spot.

## Final Austin verification

[Read the final brief](samples/final_austin/brief.md) or [inspect its JSON](samples/final_austin/brief.json). This repository sample comes from the final live graph execution on 14 December 2026. The Streamlit **Sample Reports** menu retains the two historical runs below. No credentials are needed to inspect any saved report.

The request was "I want to hire an Engineer in Texas." The graph paused for clarification, resumed with Software Engineer in Austin, Texas, United States, then paused for approval of the default plan. Both resumes used the same checkpoint thread. The plan targeted 100 ads over 30 days. Two expansions reached 90 days.

| Stage | Observed result |
|---|---|
| Collection | 14 successful Adzuna requests. 566 raw ads minus 312 duplicates left 254 unique ads. |
| Relevance | 84 relevant ads from 55 employers, 25 rejected, 145 uncertain. Shortfall of 16. |
| Skills | 84/84 processed (100%). 57/84 had validated skills (67.86%). 27 returned empty lists. |
| Evidence | 144 candidates, five rejected, 139 validated skill mentions across 100 labels. Review identified zero occupational-title labels. |
| Execution | Nine LangGraph `Send` batches, peak two concurrent workers. Total verification time was 101.78 seconds, including checks. |
| Pay | 46 disclosures (54.76%) lacked a verified period. 38 predicted values were excluded. No supported salary band. |
| Confidence | Medium for demand and skills, Low for compensation. Competitive outlook with Low confidence. |

Gemini returned HTTP 503 `UNAVAILABLE`. The graph recorded ten failed attempts across relevance and skills. Three relevance operations exhausted their retries. Missing decisions remained uncertain. All three affected skills batches recovered. The brief used the relevant subset, so it may understate demand. AI (9 ads) and artificial intelligence (2) remain separate labels. The timing, peak concurrency and candidate review are observations from this run. The published reports preserve the original analytical fields and omit URL queries.

## Historical runs in the dashboard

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

The final offline suite passed all **117 regression tests**. The tests use fixtures, mocked providers and network blocking. No provider account is needed. The standalone scripts `check_adzuna.py`, `check_relevance.py` and `check_tool_calling.py` can contact live services. Keep them out of offline test runs.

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

Try “I want to hire a Data Analyst in Bangalore, India.” For the clarification path enter “I want to hire an Engineer in Texas.” Answer the specialization and location questions with “Software Engineer” and “Austin, Texas, United States” respectively. Follow the actual question order. Enter `a` at plan review to approve, `e` to edit or `c` to cancel. Successful collections write UTF-8 `brief.json` and `brief.md` under `reports/<thread_id>/`. The CLI prints the destination. Keep these raw runs private. Review URLs and user answers before sharing.

## Streamlit and search approval

From the repository root, use Python 3.12 with the dependencies above installed. In an activated environment run:

~~~powershell
python -m streamlit run app.py
~~~

Or use `.\.venv\Scripts\python.exe -m streamlit run app.py` directly on Windows. TalentScout AI opens on **New Analysis**. Draft a request or select an example. Choose **Sample Reports** from the sidebar or **Explore Sample Reports** on the landing page to load the sanitized local JSON files. Sample browsing works without accounts, credentials or model calls. Choose either city to inspect and download the brief. These historical runs predate plan approval and parallel dispatch. Their original metadata is preserved.

**Public live analysis.** Visitors can submit a request directly without registration, an evaluator code or personal API keys. On **New Analysis**, type a request or choose an example, then click **Analyze Talent Market**. The editor accepts up to 1,200 characters and requires at least one letter. The agent asks about incomplete roles or locations. If live access is unavailable, choose **Explore Sample Reports**.

### Operator controls

Configure the four provider settings above on the server in a private local `.env` or as root-level Streamlit Cloud secrets. Never put secrets in the browser, source code, sample data or repository. **Existing deployments with provider credentials will accept public live requests by default.** Set `SCOUT_LIVE_ENABLED=false` before upgrading if you want a sample-only deployment. Restart the server after changing settings.

| Server setting | Default and maximum | Meaning |
|---|---|---|
| `SCOUT_LIVE_ENABLED` | `true` | Set to `false` to stop new live starts and resumes. Saved reports and cancellation remain available. |
| `SCOUT_MAX_SESSION_RUNS` | 2 | Starts in the current Streamlit browser session |
| `SCOUT_MAX_DAILY_RUNS` | 10 | Starts across all sessions in this process per UTC calendar day |
| `SCOUT_MAX_CONCURRENT` | 2 | Simultaneous graph executions across sessions in this process |

You can lower the numeric caps. Higher values are clamped to the listed maximum. Invalid or nonpositive limits block admission. The server atomically checks capacity and counts a run on its first execution. Failed or cancelled starts still count. Clarification and approval reuse that run, even when the last daily start has been taken. Each resume must reacquire a concurrency slot. Paused runs hold no slot. If capacity is busy, select **Check availability** to retry. Saved samples and downloads use no live quota.

Counters are thread-safe and in memory. A refresh or new browser session can reset the per-session allowance but cannot reset the process-wide UTC limit. A restart resets the counters and loses session checkpoints. Multiple replicas have independent counters. These are not distributed limits or a hard spending cap. A visitor can consume the shared allowance. Set provider quotas and use a shared durable limiter before scaling across processes. One run can include several model and search calls, including parallel skill batches. The web controls do not apply to the CLI.

After intake and any clarification, the CLI and web app pause on the proposed plan. Gemini is used before approval for intake, clarification and planning. Tool selection and Adzuna requests wait for approval. Approve the original, apply edits, or cancel. The primary role stays in the title list, with at most four alternatives. Allowed numeric settings are 1–90 initial days, 1–300 target postings and 1–50 results per page. All other fields stay locked. Three invalid submissions end the run. Only widening steps above the approved initial window are eligible. A 75-day start can expand once to 90 days. A 90-day start cannot expand.

The CLI accepts a noninteractive plan approval flag for clear requests:

~~~powershell
python main.py --auto-approve --request "I want to hire a Data Analyst in Bangalore, India."
~~~

This flag skips only plan review. Ambiguity can still trigger questions. For programmatic use, resume the same graph and thread with `Command(resume={"action": "approve"})`, `{"action": "edit", "edits": {"target_count": 50}}` or `{"action": "cancel"}` as the resume value. Run notes record proposed and approved plans, effective edits, status and model failures. A cancellation or terminal intake failure returns state without generating a brief.

### Model recovery and parallel work

Each structured operation gets at most two application attempts. Retry prompts include schema or evidence guidance. Authentication and rate-limit errors stop that operation immediately. Intake, clarification and planning stop on exhaustion. Failed title selections are skipped. Valid indexed rows survive incomplete batches when available to the validator. Missing relevance decisions stay uncertain, failed skill rows count against coverage, and unsupported synthesis falls back to deterministic recommendations. Failure diagnostics omit exception contents. The model wrapper uses one underlying attempt. Adzuna retains its separate network retry policy.

After compensation, a conditional edge returns one LangGraph `Send` per group of ten nonempty descriptions. Workers receive global indices and return isolated batch results to an append reducer. The merge node sorts batches and indices before counting normalized mentions. It also runs for empty input. The graph uses `max_concurrency=2` by default. Set `build_graph(max_concurrency=1)` or 3 to adjust it. Fetching and relevance remain sequential. Concurrency bounds simultaneous work per invocation. No speedup is assumed.

### Streamlit Community Cloud

1. Publish the reviewed application branch only. Include `config.py`, `app.py`, `dashboard.py`, `dashboard.css`, `.streamlit/config.toml`, UTF-8 `requirements.txt`, the `agent/` package and sanitized `samples/`. Exclude .env, secrets.toml, raw reports, virtual environments, PDFs and local Git snapshots. Do not mirror private refs.
2. In [Community Cloud](https://share.streamlit.io/), select **Create app**, choose your GitHub repository and published branch, then set **Main file path** to `app.py`.
3. In **Advanced settings** select Python 3.12. Leave secrets empty for a sample-only deployment. To enable public analysis, enter these root-level TOML settings in **Secrets** and replace the provider placeholders privately:

~~~toml
GOOGLE_API_KEY = "<Gemini key>"
GEMINI_MODEL = "<enabled model ID>"
ADZUNA_APP_ID = "<application ID>"
ADZUNA_APP_KEY = "<application key>"
SCOUT_LIVE_ENABLED = "true"
SCOUT_MAX_SESSION_RUNS = "2"
SCOUT_MAX_DAILY_RUNS = "10"
SCOUT_MAX_CONCURRENT = "2"
~~~

4. Select **Deploy**. Check the sample reports and both downloads in a signed-out browser. With live analysis enabled, submitting a valid request consumes provider quota.
5. Evaluators can use **New Analysis** directly. Answer any clarification questions, then choose **Approve and Analyze** or cancel. Download both formats before closing the tab. **Start New Analysis** discards the previous result without resetting the session allowance.

The UI keeps each graph, MemorySaver, thread ID and result in its own browser session. Downloads are generated in memory with source queries stripped. The app consumes queued actions once and avoids writing reports to shared storage. Live use sends request details to Gemini and Adzuna. Avoid confidential inputs and protect server logs.

See [deployment instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) and [secret management](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management).

## Architecture

Python 3.12 runs a LangGraph state machine. LangChain connects Gemini to Pydantic schemas and a Python tool. Requests handles the Adzuna REST calls. Python handles statistics and formatting. pytest exercises the paths offline.

~~~mermaid
flowchart TD
    UI[Streamlit dashboard] -->|New Analysis| Start([START])
    UI -->|Sample Reports| Saved[Historical JSON to dashboard and downloads]
    CLI[Command line] --> Start
    Start --> I[intake]
    I --> R{Intake route}
    R -->|ambiguous| C[clarify / interrupt]
    C -->|Command resume| V[resolve_clarification]
    V --> R
    R -->|unresolved| U[unresolved] --> E([END])
    R -->|model failure| E
    R -->|confirmed| P[plan_search]
    P -->|failure| E
    P -->|valid plan| A1[approve_plan / interrupt unless auto-approved]
    A1 -->|approve, edit, auto| T[select_search_tools]
    A1 -->|cancel or invalid limit| E
    C -->|cancel| E
    T -->|no valid calls| E
    T --> X[execute_search_tools]
    X -->|raw jobs| G[paginate_jobs] --> D[deduplicate_jobs]
    X -->|no raw jobs| D
    D --> F[filter_relevant_jobs]
    F -->|more evidence needed and allowed| B[broaden_search] --> D
    F -->|target or stop condition| K[finalize_collection]
    K --> A[analyze_demand] --> H[analyze_compensation]
    H -->|collection failed| E
    H -->|Send per batch| W[skill_worker]
    W -->|append reducer| S[analyze_skills / merge once]
    H -->|empty input| S
    S --> M[generate_market_brief] --> E
~~~

### From request to evidence

1. **Clarify.** `AgentState` is a TypedDict with a required request and optional fields populated by nodes. Conditional edges inspect status and data. Gemini produces a Pydantic `HiringRequest`. Missing or ambiguous role or geography can trigger up to two clarification rounds. `interrupt()` pauses the graph. Both interfaces resume with `Command(resume=answers)` under the same thread ID. MemorySaver keeps checkpoints in the current process. The graph recursion limit is 40.
2. **Plan and retrieve.** A validated `SearchPlan` preserves confirmed constraints. The primary role comes first among up to five deduplicated titles. Supported markets are India, the US, the UK, Canada and Australia. LangChain `bind_tools` exposes the `@tool` search function. Python checks selected titles and reconstructs arguments from the plan. The API returns normalized postings including location hierarchy, salary metadata and source URL.
3. **Bound requests.** Fetch up to 50 ads per page. Initial pagination allows up to three pages per title, six extra requests and 300 raw ads. Timeouts, connection failures and selected server errors get up to three attempts with exponential waits. Authentication failures and rate limits stop further searches. Partial successes remain usable. If all collection calls fail, the graph marks evidence unavailable and skips brief generation.
4. **Remove duplicates.** Match source plus ID, or normalized title, company, location and description when all identifying fields are present and the description has at least 80 normalized characters.
5. **Assess relevance.** Clear occupational matches need compatible geography and no explicit seniority or work-mode constraint. The matcher checks city, known aliases and structured area data. Obvious occupational mismatches are rejected. Gemini reviews the remaining postings in groups of 20 using up to 3,000 description characters. Positive decisions require verified location and at least four consecutive normalized words from the supplied duties. This check verifies text presence, not semantic accuracy. Uncertain ads stay separate.
6. **Reuse and broaden.** A SHA-256 key covers posting and request evidence. Reuse decisions within the run, excluding failed classifications and unsupported positive excerpts. Below the approved target (default 100), widen the default time window from 30 to 60 to 90 days without changing location. Each expansion allows six requests. Reprocess the accumulated pool with a 900-raw-ad ceiling.

### From evidence to recommendations

- **Demand.** Count unique relevant ads, employers, titles and cumulative posting ages. Show missing values, coverage and the collection shortfall. Advertisements can cover multiple vacancies.
- **Compensation.** Count confirmed non-predicted disclosures, including valid one-sided pay. Require positive finite ordered bounds, a known prediction flag, market currency and a verified period for statistics. Group hourly, monthly and annual data separately. Use range midpoints, median and inclusive linearly interpolated quartiles. Two observations are required for quartiles. Recommend the middle 50% of the largest group only with at least five observations. No exchange rates or annualization are assumed.
- **Skills.** Gemini extracts verbatim mentions from up to 2,000 characters per description in batches of ten. Validate global posting indices, normalize known aliases and count each skill once per ad. Allow two attempts per batch and record failed or missing coverage.
  - Processing coverage counts valid returned rows, including empty lists. Validated skill coverage counts postings with at least one accepted skill. Both percentages use all relevant postings as the denominator.
  - In run notes, `empty_responses` counts empty skill lists, `filtered_empty` counts rows where all candidates were rejected and `truncated` counts descriptions longer than the local excerpt limit. Source descriptions may already be shortened. The model can miss skills, so absence does not establish lack of demand.
  - Check literal evidence before mapping aliases such as JS to JavaScript. Reject common occupation nouns, seniority labels and exact employer or title matches. These heuristics can miss unusual titles or exclude valid phrases containing role nouns. Counts measure posting mentions, not proficiency or mandatory requirements.
- **Synthesis.** Pydantic constrains Gemini to supported title and skill choices. Python constructs and validates the summary, insights, recommendations, hiring outlook and run notes. Two unsuccessful synthesis attempts trigger a labeled deterministic fallback. Both formats come from the same `MarketBrief`.

### Confidence and outlook

Insight confidence starts Low below 10 supporting postings, Medium at 10–49 and High at 50+. Coverage below 50% of relevant ads forces Low. Below 80% or with a collection shortfall, the maximum is Medium. Skills confidence uses postings with at least one validated skill. Older saved reports retain their original processing-based confidence.

The directional outlook defaults to Competitive with Low confidence for fewer than 30 ads, fewer than five employers or search/relevance errors. Otherwise 100+ ads from 20+ employers within 30 days give Hard to fill. Fewer than 50 ads over at least 60 days give Favourable. Remaining cases are Competitive. Confidence is at most Medium and falls to Low on shortfall. These are project heuristics. Candidate supply is unmeasured.

## Repository map

~~~text
app.py                  TalentScout AI navigation and workflow
dashboard.py            Dashboard panels, charts and downloads
dashboard.css           Responsive styles for application containers
main.py                 CLI, thread, resume and export
config.py               Environment loading
agent/
  approval.py           Plan approval and validation
  recovery.py           Model retry and partial responses
  web_session.py        Session-local browser workflow
  graph.py              Nodes, conditional edges and checkpoints
  state.py              Typed graph fields
  nodes.py              Workflow steps and collection limits
  prompts.py            Model instructions
  schemas.py            Intake, plan and relevance contracts
  tools.py              Adzuna requests and retries
  analysis.py           Matching, deduplication and statistics
  report.py             Skills, synthesis, validation and rendering
tests/                  Offline regression suite
samples/                Final Austin verification and two historical reports
requirements.txt        Pinned dependencies
.env.example            Configuration template
~~~

## Limitations and next steps

Provider coverage, duplicate heuristics and truncated descriptions affect counts. The final Austin run had 145 uncertain ads. The historical Austin run had 162. Skill synonyms remain imperfect. A process restart loses in-memory checkpoints. Future work should evaluate classification on manually labeled examples, verify salary periods with authoritative metadata, expand skill aliases and use durable checkpoints for restart recovery.

See the [technical write-up](WRITEUP.md) and [interview guide](INTERVIEW_GUIDE.md).
