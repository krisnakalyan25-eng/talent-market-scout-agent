# Talent Market Scout Agent

## Design and evidence

A recruiter asking for an “Engineer in Texas” has left two decisions open. Searching immediately would combine unrelated occupations and locations. I used a Python LangGraph workflow to resolve those decisions before spending requests on job collection. Typed state carries the request, answers, plan, posting sets and analysis between nodes. Gemini handles language interpretation through LangChain and Pydantic contracts. Python owns the collection limits, evidence checks, statistics and final validation. This separation lets the same evidence drive JSON and Markdown output.

## Human input and recovery

When role or geography is ambiguous, the graph calls `interrupt()`. The CLI collects answers and sends `Command(resume=answers)` with the same thread ID. MemorySaver restores the checkpoint. The Austin run resolved specialization and city in one round. After two unresolved rounds the graph stops. In-memory checkpoints support a running session but disappear when the process exits.

The agent validates proposed tool calls against the confirmed plan before querying Adzuna. It retries transient failures with exponential waits and stops further searches on authentication or rate-limit errors. Partial successes remain usable. Complete collection failure suppresses the brief. Failed skill batches are counted separately, and unsuccessful structured synthesis triggers a labeled deterministic fallback.

## Trade-offs observed in two runs

Both searches expanded from 30 to 60 to 90 days without changing geography. Bangalore returned 69 relevant advertisements from 58 identified employers, 31 short of the target. Austin returned 72 from 48 employers, 28 short. Of Austin’s 294 unique postings, 162 remained uncertain. Excluding them reduces unsupported matches but can also omit suitable jobs. Truncated descriptions, ambiguous titles and incomplete location data can prevent verification. The saved aggregates cannot isolate each cause.

Clear occupational and geographic matches reduce model calls. Ambiguous positive decisions require a supporting excerpt. A real excerpt can still describe a secondary duty. Caching avoids repeating successful decisions during broadening, although it can also preserve classification errors.

Bangalore had eight pay disclosures and Austin had 39. All lacked verified salary periods. Austin also had 33 predicted salaries, which were excluded from employer disclosures. Neither sample supported comparable percentiles or a recommended band. Every relevant description was processed for skills, but imperfect synonym normalization can split equivalent terms. Both outlooks were Competitive with Low confidence. Advertisements measure employer activity. Candidate supply was never measured.

## With more time

I would label a stratified sample of accepted, rejected and uncertain ads, starting with Austin, to measure errors and refine thresholds. I would also validate salary periods against provider metadata, maintain a reviewed skill vocabulary and introduce durable checkpoints with retention limits for hiring inputs.
