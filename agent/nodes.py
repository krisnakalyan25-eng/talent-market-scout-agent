from agent.recovery import recover, indexed_rows
from agent.schemas import JobRelevanceDecision
from agent.state import SkillWorker
from agent.analysis import create_relevance_cache_key, analyze_demand, analyze_compensation
from agent.analysis import (
    clear_location_match,
    deduplicate_jobs,
    occupational_match, supported_duty
)
import json
from agent.tools import search_jobs
from pydantic import ValidationError
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.types import interrupt

from config import GOOGLE_API_KEY, GEMINI_MODEL
from agent.state import AgentState
from agent.schemas import (
    HiringRequest,
    SearchPlan,
    JobRelevanceBatch
)
from agent.prompts import (
    INTAKE_PROMPT,
    CLARIFICATION_PROMPT,
    SEARCH_PLAN_PROMPT,
    TOOL_SELECTION_PROMPT,
    RELEVANCE_PROMPT
)


llm = structured_llm = planning_llm = search_llm = relevance_llm = None
if GOOGLE_API_KEY and GEMINI_MODEL:
    llm = ChatGoogleGenerativeAI(model=GEMINI_MODEL, google_api_key=GOOGLE_API_KEY, max_retries=1)
    structured_llm = llm.with_structured_output(HiringRequest)
    planning_llm = llm.with_structured_output(SearchPlan)
    search_llm = llm.bind_tools([search_jobs])
    relevance_llm = llm.with_structured_output(JobRelevanceBatch)


MAX_PAGES_PER_TITLE = 3

MAX_PAGINATION_REQUESTS = 6

MAX_RAW_POSTINGS = 300

MAX_BROADENING_ATTEMPTS = 2

BROADENING_WINDOWS = [60, 90]

MAX_BROADENING_REQUESTS = 6

MAX_TOTAL_RAW_POSTINGS = 900

def extract_request(messages, label, errors):
    def invoke(prompt):
        result = HiringRequest.model_validate(structured_llm.invoke(prompt), strict=True)
        if result.needs_clarification:
            if not result.questions or not all(q.strip() for q in result.questions):
                raise ValueError("Missing questions")
        elif not all((value or "").strip() for value in (result.role, result.location)):
            raise ValueError("Missing role or location")
        return result.model_dump(mode="json")

    return recover(label, messages, invoke, errors,
                   "Supply role and location or ask 1-3 questions with needs_clarification true.")


def intake_node(state: AgentState):

    print("\n[NODE] Intake")

    messages = [
        SystemMessage(content=INTAKE_PROMPT),
        HumanMessage(content=state["user_request"])
    ]

    errors = list(state.get("model_errors", []))
    request = extract_request(messages, "intake", errors)
    if request is None:
        return {"status": "intake_failed", "model_errors": errors,
                "search_errors": ["Gemini could not process intake."]}

    return {
        "hiring_request": request, "model_errors": errors,
        "status": "intake_completed",
        "clarification_history": [],
        "clarification_attempts": 0,
        "assumptions": []
    }


def clarify_node(state: AgentState):

    hiring_request = state["hiring_request"]

    questions = hiring_request["questions"]

    answers = interrupt({
        "type": "clarification",
        "questions": questions
    })

    if answers == {"action": "cancel"}:
        return {"status": "cancelled"}

    history = state.get(
        "clarification_history", []
    )

    return {
        "clarification_history": history + [
            {
                "questions": questions,
                "answers": answers
            }
        ],
        "clarification_attempts":
            state.get("clarification_attempts", 0) + 1,
        "status": "clarification_received"
    }


def resolve_clarification_node(state: AgentState):

    print("\n[NODE] Resolve Clarification")

    payload = {
        "original_request": state["user_request"],
        "current_hiring_details":
            state["hiring_request"],
        "clarification_history":
            state["clarification_history"]
    }

    messages = [
        SystemMessage(
            content=CLARIFICATION_PROMPT
        ),
        HumanMessage(
            content=json.dumps(payload)
        )
    ]

    errors = list(state.get("model_errors", []))
    request = extract_request(messages, "clarification", errors)
    if request is None:
        return {"status": "clarification_failed", "model_errors": errors,
                "search_errors": ["Gemini could not process clarification."]}

    return {
        "hiring_request": request, "model_errors": errors,
        "status": "clarification_processed"
    }



def plan_search_node(state: AgentState):

    print("\n[NODE] Search Planning")

    hiring_request = state["hiring_request"]

    messages = [
        SystemMessage(
            content=SEARCH_PLAN_PROMPT
        ),
        HumanMessage(
            content=json.dumps(
                hiring_request,
                ensure_ascii=False
            )
        )
    ]

    errors = list(state.get("model_errors", []))

    def prepare(prompt):
        result = SearchPlan.model_validate(planning_llm.invoke(prompt), strict=True)
        if not all(t.strip() for t in result.title_variants) or not result.currency.strip():
            raise ValueError("Empty fields")

        plan = result.model_dump(mode="json")

        # Preserve confirmed hiring information.
        plan["primary_role"] = hiring_request["role"]
        plan["location"] = hiring_request["location"]
        plan["seniority"] = hiring_request.get("seniority")
        plan["work_mode"] = hiring_request.get("work_mode")

        # Ensure the original title is searched first.
        variants = [
            hiring_request["role"],
            *plan["title_variants"]
        ]

        unique_variants = []
        seen = set()

        for title in variants:

            title = title.strip()
            key = title.casefold()

            if title and key not in seen:

                seen.add(key)
                unique_variants.append(title)

        plan["title_variants"] = unique_variants[:5]

        currencies = {
            "in": "INR",
            "us": "USD",
            "gb": "GBP",
            "ca": "CAD",
            "au": "AUD"
        }

        plan["currency"] = currencies[plan["country"]]

        # Enforce our initial search policy.
        plan["max_days_old"] = 30
        plan["target_count"] = 100
        plan["results_per_page"] = 50

        assumptions = list(plan.get("assumptions", [])) + [
            "Initial search window is 30 days.",
            "Target is 100 unique relevant postings.",
            "Retrieve up to 50 results per page."
        ]

        plan["assumptions"] = assumptions

        requested_currency = hiring_request.get("currency")

        if requested_currency and (
            requested_currency.upper() != plan["currency"]
        ):

            assumptions.append(
                "Requested currency differs from the "
                "local market currency. Currency conversion "
                "has not been applied."
            )

        plan = SearchPlan.model_validate(
            plan
        ).model_dump(mode="json")

        print("\n--- GENERATED SEARCH PLAN ---")

        print(
            json.dumps(
                plan,
                indent=2,
                ensure_ascii=False
            )
        )

        return {
            "search_plan": plan, "proposed_plan": plan, "approval_status": "pending",
            "model_errors": errors,
            "assumptions": (
                state.get("assumptions", [])
                + assumptions
            ),
            "status": "search_plan_created"
        }

    return recover("Planning", messages, prepare, errors,
                   "Return a valid SearchPlan with supported country, currency and nonempty titles.") or {
        "status": "search_planning_failed", "model_errors": errors,
        "search_errors": ["Unable to generate a valid search plan."]}


def unresolved_node(state: AgentState):

    print("\n[NODE] Unresolved Request")

    return {
        "status": "insufficient_information",
        "assumptions": [
            "Essential hiring information remains "
            "unclear. Search was not performed."
        ]
    }


def select_search_tools_node(state: AgentState):

    print("\n[NODE] LLM Tool Selection")

    plan = state["search_plan"]

    tool_calls = []
    errors = []
    failures = list(state.get("model_errors", []))

    for title in plan["title_variants"][:5]:

        print("\nSelecting tool for:", title)

        payload = {
            "required_title": title,
            "location": plan["location"],
            "country": plan["country"],
            "max_days_old": plan["max_days_old"],
            "results_per_page": plan["results_per_page"],
            "page": 1
        }

        messages = [
            SystemMessage(
                content=TOOL_SELECTION_PROMPT
            ),
            HumanMessage(
                content=json.dumps(
                    payload,
                    ensure_ascii=False
                )
            )
        ]

        def select(prompt):
            response = search_llm.invoke(prompt)
            calls = response.tool_calls
            if (not isinstance(calls, list) or len(calls) != 1
                    or calls[0].get("name") != "search_jobs"
                    or isinstance(getattr(response, "invalid_tool_calls", None), list)
                    and response.invalid_tool_calls):
                raise ValueError("Invalid tool")
            call = calls[0]
            args = call["args"]
            expected = {k: v for k, v in payload.items() if k != "required_title"}
            expected["role"] = title
            if (not isinstance(args, dict) or args.get("role") != title or
                    any(k not in expected or type(v) is not type(expected[k]) or v != expected[k] for k, v in args.items())):
                raise ValueError("Tool arguments conflict with the approved plan")
            return {"name": "search_jobs", "args": expected, "id": call.get("id")}

        call = recover("Tool selection", messages, select, failures,
                       "Call search_jobs once. Pass required_title as role and preserve the other arguments.")
        if call:
            tool_calls.append(call)
        else:
            errors.append(f"Tool selection failed for {title}.")
            if "provider access" in failures[-1]:
                break

    print(
        "\nTotal selected tool calls:",
        len(tool_calls)
    )

    return {
        "tool_calls": tool_calls, "model_errors": failures,
        "search_errors": errors,
        "status": (
            "tools_selected"
            if tool_calls
            else "tool_selection_failed"
        )
    }


def execute_search_tools_node(state: AgentState):

    print("\n[NODE] Execute Search Tools")

    plan = state["search_plan"]

    tool_calls = state.get("tool_calls", [])

    raw_jobs = []

    tool_results = []

    search_metadata = []

    errors = list(
        state.get("search_errors", [])
    )

    allowed_titles = {
        title.casefold(): title
        for title in plan["title_variants"]
    }

    executed_titles = set()

    successful_searches = 0

    for call in tool_calls:

        tool_name = call.get("name")

        arguments = call.get("args", {})

        if tool_name != "search_jobs":

            errors.append(
                "Unknown search tool requested."
            )

            continue

        role = arguments.get("role", "")

        if not isinstance(role, str):

            errors.append("Invalid search role.")

            continue

        role_key = role.strip().casefold()

        # Only allow approved search keywords.
        if role_key not in allowed_titles:

            errors.append(
                f"Unapproved search title: {role}"
            )

            continue

        # Prevent duplicate searches.
        if role_key in executed_titles:

            continue

        executed_titles.add(role_key)

        # Enforce the validated search plan.
        safe_arguments = {
            "role": allowed_titles[role_key],
            "location": plan["location"],
            "country": plan["country"],
            "page": 1,
            "results_per_page":
                plan["results_per_page"],
            "max_days_old":
                plan["max_days_old"]
        }

        print(
            "\nSearching:",
            safe_arguments["role"]
        )

        try:

            result = search_jobs.invoke(
                safe_arguments
            )

        except (ValidationError, ValueError):

            errors.append(
                f"Invalid tool arguments for {role}."
            )

            continue

        except Exception:

            errors.append(
                f"Tool execution failed for {role}."
            )

            continue

        tool_results.append({
            "tool_call_id": call.get("id"),
            "tool_name": tool_name,
            "arguments": safe_arguments,
            "result": result
        })

        if not result.get("success"):

            error_message = result.get(
                "error",
                "Unknown API error."
            )

            errors.append(
                f"{role}: {error_message}"
            )

            print("Error:", error_message)
            if any(term in error_message.lower() for term in
                   ("authentication", "access failed", "rate limit", "credentials")):
                break

            continue

        successful_searches += 1

        jobs = result.get("jobs", [])

        raw_jobs.extend(jobs)

        search_metadata.append({
            "role": safe_arguments["role"],
            "location": plan["location"],
            "country": plan["country"],
            "page": 1,
            "total_available":
                result.get("total_available"),
            "retrieved_count": len(jobs)
        })

        print(
            "API-reported matches:",
            result.get("total_available")
        )

        print("Retrieved jobs:", len(jobs))

    print("\n--- SEARCH COLLECTION SUMMARY ---")

    print("Successful searches:", successful_searches)

    print("Total raw postings:", len(raw_jobs))

    print("Errors:", len(errors))

    if successful_searches == 0:

        status = "search_failed"

    elif not raw_jobs:

        status = "no_jobs_found"

    elif errors:

        status = "search_partially_completed"

    else:

        status = "search_completed"

    return {
        "raw_jobs": raw_jobs,
        "tool_results": tool_results,
        "search_metadata": search_metadata,
        "search_errors": errors,
        "status": status
    }



def paginate_jobs_node(state: AgentState):

    print("\n[NODE] Pagination")

    plan = state["search_plan"]

    raw_jobs = list(state.get("raw_jobs", []))
    metadata = list(state.get("search_metadata", []))
    tool_results = list(state.get("tool_results", []))
    errors = list(state.get("search_errors", []))

    page_size = plan["results_per_page"]

    raw_target = min(
        MAX_RAW_POSTINGS,
        int(plan["target_count"] * 1.5)
    )

    pagination_requests = 0

    stop_reason = "Available pages exhausted."

    initial_searches = list(metadata)

    def fatal_error():

        return any(
            message in error.lower()
            for error in errors
            for message in [
                "rate limit",
                "authentication",
                "access failed"
            ]
        )

    for search in initial_searches:

        if fatal_error():

            stop_reason = "API access or rate limit failure."
            break

        role = search["role"]

        total_available = search.get(
            "total_available"
        )

        if not isinstance(total_available, int):
            continue

        if total_available <= page_size:
            continue

        for page in range(
            2,
            MAX_PAGES_PER_TITLE + 1
        ):

            if len(raw_jobs) >= raw_target:

                stop_reason = "Raw collection target reached."
                break

            if pagination_requests >= MAX_PAGINATION_REQUESTS:

                stop_reason = "Pagination request limit reached."
                break

            if (page - 1) * page_size >= total_available:
                break

            arguments = {
                "role": role,
                "location": plan["location"],
                "country": plan["country"],
                "page": page,
                "results_per_page": page_size,
                "max_days_old": plan["max_days_old"]
            }

            print(f"\nSearching: {role}")
            print("Page:", page)

            pagination_requests += 1

            try:

                result = search_jobs.invoke(arguments)

            except Exception as error:

                errors.append(
                    f"{role}, page {page}: "
                    f"{type(error).__name__}"
                )

                stop_reason = "Pagination tool execution failed."

                break

            tool_results.append({
                "tool_name": "search_jobs",
                "arguments": arguments,
                "result": result
            })

            if not result.get("success"):

                error = result.get(
                    "error",
                    "Unknown API error."
                )

                errors.append(
                    f"{role}, page {page}: {error}"
                )

                print("Error:", error)

                stop_reason = "Pagination interrupted by API errors."

                break

            # IMPORTANT:
            # Successful response processing must
            # be outside the failure block.

            jobs = result.get("jobs", [])

            remaining_capacity = (
                MAX_RAW_POSTINGS - len(raw_jobs)
            )

            accepted_jobs = jobs[:max(
                0,
                remaining_capacity
            )]

            raw_jobs.extend(accepted_jobs)

            metadata.append({
                "role": role,
                "location": plan["location"],
                "country": plan["country"],
                "page": page,
                "max_days_old": plan["max_days_old"],
                "total_available": result.get(
                    "total_available"
                ),
                "retrieved_count": len(jobs),
                "retained_count": len(accepted_jobs)
            })

            print("Retrieved jobs:", len(jobs))

            print(
                "Retained jobs:",
                len(accepted_jobs)
            )

            print(
                "Total raw postings:",
                len(raw_jobs)
            )

            if len(jobs) < page_size:
                break

            if (
                page == MAX_PAGES_PER_TITLE
                and page * page_size < total_available
            ):

                stop_reason = "Per-title page limit reached."

        if fatal_error():

            stop_reason = "API access or rate limit failure."
            break

        if len(raw_jobs) >= raw_target:

            stop_reason = "Raw collection target reached."
            break

        if pagination_requests >= MAX_PAGINATION_REQUESTS:

            stop_reason = "Pagination request limit reached."
            break

    print("\n--- PAGINATION SUMMARY ---")

    print(
        "Additional page requests:",
        pagination_requests
    )

    print("Total raw postings:", len(raw_jobs))

    print("Stop reason:", stop_reason)

    print("Errors:", len(errors))

    return {
        "raw_jobs": raw_jobs,
        "search_metadata": metadata,
        "tool_results": tool_results,
        "search_errors": errors,
        "pagination_requests": pagination_requests,
        "pagination_completed": not bool(errors),
        "pagination_stop_reason": stop_reason,
        "status": (
            "search_partially_completed"
            if errors
            else "search_completed"
        )
    }



def deduplicate_jobs_node(state: AgentState):

    print("\n[NODE] Deduplicate Jobs")

    raw_jobs = state.get("raw_jobs", [])

    unique_jobs, duplicate_count = (
        deduplicate_jobs(raw_jobs)
    )

    print("Raw postings:", len(raw_jobs))

    print("Duplicates removed:", duplicate_count)

    print("Unique postings:", len(unique_jobs))

    return {
        "unique_jobs": unique_jobs,
        "duplicate_count": duplicate_count,
        "status": "deduplication_completed"
    }

RELEVANCE_BATCH_SIZE = 20


def filter_relevant_jobs_node(state: AgentState):

    print("\n[NODE] Intelligent Relevance Filtering")

    unique_jobs = state.get("unique_jobs", [])
    plan = state["search_plan"]

    cache = dict(
        state.get("relevance_cache", {})
    )

    clear_matches, remaining_jobs, mismatches = [], [], []
    constrained = bool(plan.get("seniority") or plan.get("work_mode"))
    for job in unique_jobs:
        match = occupational_match(job.get("title"), plan["primary_role"])
        if match == "mismatch":
            mismatches.append(job)
        elif match == "clear" and not constrained and clear_location_match(
                plan["location"], job.get("location"), job.get("location_area")):
            clear_matches.append(job)
        else:
            remaining_jobs.append(job)

    relevant_jobs = []
    rejected_jobs = []
    uncertain_jobs = []
    relevance_decisions = []

    relevance_errors = list(
        state.get("relevance_errors", [])
    )

    pending_jobs = []

    cache_hits = 0
    cache_misses = 0
    batch_count = 0

    # --------------------------------
    # 1. REUSABLE CLASSIFICATION HANDLER
    # --------------------------------

    def record_decision(job, decision, method):

        relevance = decision["relevance"]

        if relevance == "relevant":

            relevant_jobs.append(job)

        elif relevance == "irrelevant":

            rejected_jobs.append(job)

        else:

            uncertain_jobs.append(job)

        relevance_decisions.append({
            "job_id": job.get("id"),
            "title": job.get("title"),
            "relevance": relevance,
            "reason": decision["reason"],
            "method": method
        })

    # --------------------------------
    # 2. DETERMINISTIC TITLE MATCHES
    # --------------------------------

    for job in mismatches:
        record_decision(job, {"relevance": "irrelevant",
                              "reason": "Different primary occupation"}, "title_matching")

    for job in clear_matches:

        record_decision(
            job,
            {
                "relevance": "relevant",
                "reason": "Approved title match"
            },
            "title_matching"
        )

    # --------------------------------
    # 3. CHECK EXISTING CACHE
    # --------------------------------

    for job in remaining_jobs:

        key = create_relevance_cache_key(
            job,
            plan
        )

        if key in cache:

            cache_hits += 1

            record_decision(
                job,
                cache[key],
                "cache"
            )

        else:

            cache_misses += 1

            pending_jobs.append(job)

    print("Unique postings:", len(unique_jobs))
    print("Clear title matches:", len(clear_matches))
    print("Cache hits:", cache_hits)
    print("Cache misses:", cache_misses)
    print("New jobs requiring review:", len(pending_jobs))

    # --------------------------------
    # 4. CLASSIFY ONLY NEW JOBS
    # --------------------------------

    for start in range(
        0,
        len(pending_jobs),
        RELEVANCE_BATCH_SIZE
    ):

        batch = pending_jobs[
            start:start + RELEVANCE_BATCH_SIZE
        ]

        batch_count += 1

        print(
            f"\nProcessing relevance batch "
            f"{batch_count}"
        )

        print("Batch size:", len(batch))

        if any("provider access or quota" in error for error in relevance_errors):
            for job in batch:
                record_decision(job, {"relevance": "uncertain",
                                      "reason": "Model unavailable"}, "fallback")
            continue
        try:

            decisions = classify_relevance_batch(
                batch,
                plan, relevance_errors
            )

        except Exception as error:

            message = (
                f"Relevance batch {batch_count} "
                f"failed: {type(error).__name__}"
            )

            relevance_errors.append(message)

            print(message)

            for job in batch:

                record_decision(
                    job,
                    {
                        "relevance": "uncertain",
                        "reason": "Classification failed"
                    },
                    "fallback"
                )

            continue

        # --------------------------------
        # 5. CACHE SUCCESSFUL DECISIONS
        # --------------------------------

        for index, job in enumerate(batch):

            decision = decisions[index]

            key = create_relevance_cache_key(
                job,
                plan
            )

            # Don't persist invalid positive evidence across broadening passes.
            if decision["reason"] not in ("Classification failed", "Missing primary duty evidence",
                                          "Unverified primary duty evidence"):
                cache[key] = decision

            record_decision(
                job,
                decision,
                "llm"
            )

    # --------------------------------
    # 6. CALCULATE FINAL COUNTS
    # --------------------------------

    relevant_count = len(relevant_jobs)
    irrelevant_count = len(rejected_jobs)
    uncertain_count = len(uncertain_jobs)

    target_count = plan["target_count"]

    target_reached = (
        relevant_count >= target_count
    )

    processing_summary = {
        "raw_count": len(
            state.get("raw_jobs", [])
        ),
        "duplicate_count": state.get(
            "duplicate_count", 0
        ),
        "unique_count": len(unique_jobs),
        "title_match_count": len(clear_matches),
        "llm_review_count": len(pending_jobs),
        "irrelevant_count": irrelevant_count,
        "uncertain_count": uncertain_count,
        "relevant_count": relevant_count,
        "relevance_batch_count": batch_count,
        "relevance_error_count": len(relevance_errors),
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "cache_size": len(cache),
        "target_count": target_count,
        "target_reached": target_reached
    }

    print("\n--- INTELLIGENT FILTERING SUMMARY ---")

    print(
        json.dumps(
            processing_summary,
            indent=2,
            ensure_ascii=False
        )
    )

    # --------------------------------
    # 7. UPDATE LANGGRAPH STATE
    # --------------------------------

    return {
        "relevant_jobs": relevant_jobs,
        "rejected_jobs": rejected_jobs,
        "uncertain_jobs": uncertain_jobs,
        "irrelevant_count": irrelevant_count,
        "uncertain_count": uncertain_count,
        "relevant_count": relevant_count,
        "relevance_errors": relevance_errors,
        "relevance_batch_count": batch_count,
        "relevance_decisions": relevance_decisions,
        "relevance_cache": cache,
        "relevance_cache_hits": cache_hits,
        "relevance_cache_misses": cache_misses,
        "target_reached": target_reached,
        "processing_summary": processing_summary,
        "status": (
            "target_reached"
            if target_reached
            else "insufficient_relevant_jobs"
        )
    }

def classify_relevance_batch(
    jobs: list[dict],
    plan: dict, errors=None
) -> dict:

    if not jobs:
        return {}

    payload = {
        "hiring_request": {
            "role": plan["primary_role"],
            "location": plan["location"],
            "seniority": plan.get("seniority"),
            "work_mode": plan.get("work_mode"),
            "title_variants": plan["title_variants"]
        },
        "postings": [
            {
                "posting_index": index,
                "location_area": job.get("location_area", []),
                "location_verified": clear_location_match(
                    plan["location"], job.get("location"), job.get("location_area")),
                "title": job.get("title"),
                "location": job.get("location"),
                "description": (
                    job.get("description") or ""
                )[:3000]
            }
            for index, job in enumerate(jobs)
        ]
    }

    messages = [
        SystemMessage(
            content=RELEVANCE_PROMPT
        ),
        HumanMessage(
            content=json.dumps(
                payload,
                ensure_ascii=False
            )
        )
    ]

    rows = indexed_rows("Relevance", messages, relevance_llm.invoke, JobRelevanceDecision,
                        "decisions", "posting_index", range(len(jobs)),
                        errors if errors is not None else [])
    decisions = {}
    for index in range(len(jobs)):
        decision = rows.get(index)
        if decision is None:
            decisions[index] = {"relevance": "uncertain", "reason": "Classification failed"}
            continue
        if decision.relevance == "relevant":
            posting = payload["postings"][index]
            problem = None
            if not posting["location_verified"]:
                problem = "Location not verified against requested geography"
            elif not decision.primary_duty:
                problem = "Missing primary duty evidence"
            elif not supported_duty(decision.primary_duty, posting["description"]):
                problem = "Unverified primary duty evidence"
            if problem:
                decisions[index] = {"relevance": "uncertain", "reason": problem}
                continue
        decisions[index] = {
            "relevance": decision.relevance,
            "reason": decision.reason
        }

    print("Relevance batch: model positives",
          sum(item.relevance == "relevant" for item in rows.values()),
          "validated positives",
          sum(item["relevance"] == "relevant" for item in decisions.values()))
    return decisions

def broaden_search_node(state: AgentState):

    print("\n[NODE] Broaden Search")

    plan = state["search_plan"]

    attempts = state.get(
        "broadening_attempts", 0
    )

    windows = [day for day in BROADENING_WINDOWS if day > plan["max_days_old"]]
    if attempts >= min(len(windows), MAX_BROADENING_ATTEMPTS):

        return {
            "status": "broadening_limit_reached"
        }

    previous_days = state.get(
        "active_search_days",
        plan["max_days_old"]
    )

    new_days = windows[attempts]

    attempt_number = attempts + 1

    raw_jobs = list(
        state.get("raw_jobs", [])
    )

    metadata = list(
        state.get("search_metadata", [])
    )

    tool_results = list(
        state.get("tool_results", [])
    )

    errors = list(
        state.get("search_errors", [])
    )

    history = list(
        state.get("broadening_history", [])
    )

    previous_raw_count = len(raw_jobs)

    request_count = 0

    stop_search = False

    print("Broadening attempt:", attempt_number)

    print("Previous search window:", previous_days)

    print("New search window:", new_days)

    print("Preserved location:", plan["location"])

    print("Existing raw postings:", previous_raw_count)

    # Search the approved titles using
    # the expanded date window.

    for title in plan["title_variants"]:

        if stop_search:
            break

        for page in range(1, 3):

            if request_count >= MAX_BROADENING_REQUESTS:
                stop_search = True
                break

            if len(raw_jobs) >= MAX_TOTAL_RAW_POSTINGS:
                stop_search = True
                break

            arguments = {
                "role": title,
                "location": plan["location"],
                "country": plan["country"],
                "page": page,
                "results_per_page": plan["results_per_page"],
                "max_days_old": new_days
            }

            print(f"\nSearching: {title}")
            print("Page:", page)
            print("Search window:", new_days)

            request_count += 1

            try:

                result = search_jobs.invoke(arguments)

            except Exception as error:

                errors.append(
                    f"Broadening attempt {attempt_number}, "
                    f"{title}, page {page}: "
                    f"{type(error).__name__}"
                )

                break

            tool_results.append({
                "tool_name": "search_jobs",
                "arguments": arguments,
                "result": result
            })

            if not result.get("success"):

                error = result.get(
                    "error",
                    "Unknown API error."
                )

                errors.append(
                    f"Broadening attempt {attempt_number}, "
                    f"{title}, page {page}: {error}"
                )

                print("Error:", error)

                if any(
                    message in error.lower()
                    for message in [
                        "rate limit",
                        "authentication",
                        "access failed"
                    ]
                ):
                    stop_search = True

                break

            jobs = result.get("jobs", [])

            remaining_capacity = (
                MAX_TOTAL_RAW_POSTINGS - len(raw_jobs)
            )

            accepted_jobs = jobs[:remaining_capacity]

            raw_jobs.extend(accepted_jobs)

            metadata.append({
                "role": title,
                "location": plan["location"],
                "country": plan["country"],
                "page": page,
                "max_days_old": new_days,
                "broadening_attempt": attempt_number,
                "total_available": result.get(
                    "total_available"
                ),
                "retrieved_count": len(jobs),
                "retained_count": len(accepted_jobs)
            })

            print("Retrieved jobs:", len(jobs))

            if len(jobs) < plan["results_per_page"]:
                break

            total_available = result.get(
                "total_available"
            )

            if (
                isinstance(total_available, int)
                and page * plan["results_per_page"]
                >= total_available
            ):
                break

    added_raw_count = (
        len(raw_jobs) - previous_raw_count
    )

    history.append({
        "attempt": attempt_number,
        "previous_days": previous_days,
        "new_days": new_days,
        "location": plan["location"],
        "previous_raw_count": previous_raw_count,
        "added_raw_count": added_raw_count,
        "total_raw_count": len(raw_jobs),
        "api_requests": request_count
    })

    print("\n--- BROADENING SUMMARY ---")

    print("Attempt:", attempt_number)

    print("New raw postings:", added_raw_count)

    print("Total raw postings:", len(raw_jobs))

    print("API requests:", request_count)

    return {
        "raw_jobs": raw_jobs,
        "search_metadata": metadata,
        "tool_results": tool_results,
        "search_errors": errors,
        "broadening_attempts": attempt_number,
        "broadening_history": history,
        "active_search_days": (new_days if any(
            row.get("broadening_attempt") == attempt_number for row in metadata
        ) else previous_days),
        "status": "search_broadened"
    }
def finalize_collection_node(state: AgentState):

    print("\n[NODE] Finalize Collection")

    relevant_count = state.get(
        "relevant_count", 0
    )

    target_count = state["search_plan"][
        "target_count"
    ]

    attempts = state.get(
        "broadening_attempts", 0
    )

    errors = state.get(
        "search_errors", []
    )

    assumptions = list(
        state.get("assumptions", [])
    )

    if errors and not state.get("search_metadata") and not state.get("raw_jobs"):
        return {
            "collection_completed": False,
            "collection_stop_reason": "No search request succeeded.",
            "status": "collection_failed"
        }

    if relevant_count >= target_count:

        reason = "Relevant posting target reached."

    elif any(
        "rate limit" in error.lower()
        for error in errors
    ):

        reason = "Collection stopped due to API rate limit."

    elif any(
        "authentication" in error.lower()
        or "access failed" in error.lower()
        for error in errors
    ):

        reason = "Collection stopped due to API access failure."

    elif len(state.get("raw_jobs", [])) >= MAX_TOTAL_RAW_POSTINGS:

        reason = "Raw posting collection limit reached."

    elif attempts >= MAX_BROADENING_ATTEMPTS:

        reason = "Maximum broadening attempts reached."

    else:

        reason = "Collection ended with insufficient evidence."

    if relevant_count < target_count:

        assumptions.append(
            f"Only {relevant_count} relevant postings "
            f"were collected against a target of "
            f"{target_count}."
        )

    print("Relevant postings:", relevant_count)

    print("Target postings:", target_count)

    print("Broadening attempts:", attempts)

    print("Stop reason:", reason)

    return {
        "collection_completed": True,
        "collection_stop_reason": reason,
        "assumptions": assumptions,
        "status": (
            "collection_completed"
            if relevant_count >= target_count
            else "collection_completed_with_shortfall"
        )
    }

def analyze_demand_node(state: AgentState):
    if state["status"] == "collection_failed":
        return {"demand_analysis": {"available": False,
                                    "limitations": [state["collection_stop_reason"]]}}
    plan = state["search_plan"]
    days = max((row.get("max_days_old", plan["max_days_old"])
                for row in state.get("search_metadata", [])),
               default=state.get("active_search_days", plan["max_days_old"]))
    result = analyze_demand(state["relevant_jobs"], plan["target_count"], days)
    if state.get("search_errors") or state.get("relevance_errors"):
        result["limitations"].append("Search or relevance errors limited coverage.")
    return {"demand_analysis": result}


def analyze_compensation_node(state: AgentState):
    if state["status"] == "collection_failed":
        return {"compensation_analysis": {"available": False,
                                          "limitations": [state["collection_stop_reason"]]}}
    return {"compensation_analysis": analyze_compensation(
        state["relevant_jobs"], state["search_plan"]["currency"])}


def skill_worker_node(state: SkillWorker):
    from agent.report import extract_batch
    return {"skill_results": [extract_batch(state, llm)]}


def analyze_skills_node(state: AgentState):
    from agent.report import merge_skills
    return {"skills_analysis": merge_skills(state["relevant_jobs"], state.get("skill_results", []))}


def generate_market_brief_node(state: AgentState):
    from agent.report import build_brief
    return {"market_brief": build_brief(state, llm).model_dump(mode="json")}
