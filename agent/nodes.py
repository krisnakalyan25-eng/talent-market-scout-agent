
from agent.analysis import (
    deduplicate_jobs,
    filter_relevant_jobs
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


llm = ChatGoogleGenerativeAI(
    model=GEMINI_MODEL,
    google_api_key=GOOGLE_API_KEY
)

llm = ChatGoogleGenerativeAI(
    model=GEMINI_MODEL,
    google_api_key=GOOGLE_API_KEY
)

# Used for intake and clarification
structured_llm = llm.with_structured_output(
    HiringRequest
)

# Used for search planning
planning_llm = llm.with_structured_output(
    SearchPlan
)

search_llm = llm.bind_tools(
    [search_jobs]
)

relevance_llm = llm.with_structured_output(
    JobRelevanceBatch
)

MAX_PAGES_PER_TITLE = 3

MAX_PAGINATION_REQUESTS = 6

MAX_RAW_POSTINGS = 300

def intake_node(state: AgentState):

    print("\n[NODE] Intake")

    messages = [
        SystemMessage(content=INTAKE_PROMPT),
        HumanMessage(content=state["user_request"])
    ]

    result = structured_llm.invoke(messages)

    return {
        "hiring_request": result.model_dump(mode="json"),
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

    result = structured_llm.invoke(messages)

    return {
        "hiring_request": result.model_dump(mode="json"),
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

    try:

        result = planning_llm.invoke(messages)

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

        assumptions = [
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
            "search_plan": plan,
            "assumptions": (
                state.get("assumptions", [])
                + assumptions
            ),
            "status": "search_plan_created"
        }

    except Exception as error:

        print(
            "Search planning failed:",
            type(error).__name__
        )

        return {
            "status": "search_planning_failed",
            "assumptions": (
                state.get("assumptions", [])
                + [
                    "Unable to generate a valid search plan."
                ]
            )
        }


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

        try:

            response = search_llm.invoke(messages)

            valid_calls = []

            for call in response.tool_calls or []:

                arguments = call.get("args", {})

                role = arguments.get("role", "")

                if (
                    call.get("name") == "search_jobs"
                    and isinstance(role, str)
                    and role.strip().casefold()
                    == title.strip().casefold()
                ):

                    valid_calls.append(call)

            if valid_calls:

                selected_call = valid_calls[0]

                tool_calls.append(selected_call)

                print(
                    json.dumps(
                        selected_call,
                        indent=2,
                        ensure_ascii=False
                    )
                )

            else:

                errors.append(
                    f"No valid tool call for {title}."
                )

        except Exception as error:

            print(
                "Tool selection error:",
                type(error).__name__
            )

            errors.append(
                f"Tool selection failed for {title}."
            )

    print(
        "\nTotal selected tool calls:",
        len(tool_calls)
    )

    return {
        "tool_calls": tool_calls,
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

    page_size = plan["results_per_page"]

    raw_target = min(
        MAX_RAW_POSTINGS,
        int(plan["target_count"] * 1.5)
    )

    pagination_requests = 0

    stop_reason = "Available pages exhausted."

    pagination_completed = True

    initial_searches = list(metadata)

    # --------------------------------
    # CHECK EXISTING RATE LIMIT ERRORS
    # --------------------------------

    if any(
        "rate limit" in error.lower()
        for error in errors
    ):

        return {
            "pagination_requests": 0,
            "pagination_completed": False,
            "pagination_stop_reason":
                "API rate limit reached.",
            "status": "search_partially_completed"
        }

    # --------------------------------
    # PAGINATE EACH SEARCH TITLE
    # --------------------------------

    for search in initial_searches:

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

                stop_reason = (
                    "Raw collection target reached."
                )

                break

            if (
                pagination_requests
                >= MAX_PAGINATION_REQUESTS
            ):

                stop_reason = (
                    "Pagination request limit reached."
                )

                break

            if (
                (page - 1) * page_size
                >= total_available
            ):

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
            print(f"Page: {page}")

            pagination_requests += 1

            # --------------------------------
            # EXECUTE PAGINATION REQUEST
            # --------------------------------

            try:

                result = search_jobs.invoke(
                    arguments
                )

            except Exception as error:

                message = (
                    f"{role}, page {page}: "
                    f"Tool execution failed "
                    f"({type(error).__name__})."
                )

                errors.append(message)

                print(message)

                stop_reason = (
                    "Pagination interrupted by tool errors."
                )

                pagination_completed = False

                break

            tool_results.append({
                "tool_name": "search_jobs",
                "arguments": arguments,
                "result": result
            })

            # --------------------------------
            # HANDLE API ERRORS
            # --------------------------------

            if not result.get("success"):

                error_message = result.get(
                    "error",
                    "Unknown API error."
                )

                errors.append(
                    f"{role}: {error_message}"
                )

                print("Error:", error_message)

                if "rate limit" in error_message.lower():

                    print(
                        "Stopping searches because "
                        "the API rate limit was reached."
                    )

                break

            continue

            # --------------------------------
            # PROCESS SUCCESSFUL RESPONSE
            # --------------------------------

            jobs = result.get("jobs", [])

            remaining_capacity = (
                MAX_RAW_POSTINGS - len(raw_jobs)
            )

            accepted_jobs = jobs[
                :remaining_capacity
            ]

            raw_jobs.extend(accepted_jobs)

            metadata.append({
                "role": role,
                "location": plan["location"],
                "country": plan["country"],
                "page": page,
                "total_available":
                    result.get("total_available"),
                "retrieved_count": len(jobs),
                "retained_count": len(accepted_jobs)
            })

            print(
                "Retrieved jobs:",
                len(jobs)
            )

            print(
                "Total raw postings:",
                len(raw_jobs)
            )

            # --------------------------------
            # STOP IF NO MORE RESULTS
            # --------------------------------

            if len(jobs) < page_size:

                stop_reason = (
                    "No additional full page available."
                )

                break

        # --------------------------------
        # GLOBAL STOP CONDITIONS
        # --------------------------------

        if not pagination_completed:
            break

        if len(raw_jobs) >= raw_target:

            stop_reason = (
                "Raw collection target reached."
            )

            break

        if (
            pagination_requests
            >= MAX_PAGINATION_REQUESTS
        ):

            stop_reason = (
                "Pagination request limit reached."
            )

            break

    # --------------------------------
    # PAGINATION SUMMARY
    # --------------------------------

    if len(raw_jobs) >= raw_target:

        stop_reason = (
            "Raw collection target reached."
        )

    print("\n--- PAGINATION SUMMARY ---")

    print(
        "Additional page requests:",
        pagination_requests
    )

    print(
        "Total raw postings:",
        len(raw_jobs)
    )

    print(
        "Pagination completed:",
        pagination_completed
    )

    print(
        "Stop reason:",
        stop_reason
    )

    print(
        "Errors:",
        len(errors)
    )

    return {
        "raw_jobs": raw_jobs,
        "search_metadata": metadata,
        "tool_results": tool_results,
        "search_errors": errors,
        "pagination_requests":
            pagination_requests,
        "pagination_completed": not bool(errors),
        "pagination_stop_reason":
            stop_reason,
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

    title_variants = plan["title_variants"]

    # --------------------------------
    # 1. DETERMINISTIC FILTERING
    # --------------------------------

    clear_matches, remaining_jobs = (
        filter_relevant_jobs(
            unique_jobs,
            title_variants
        )
    )

    # Explicit constraints require further review

    if plan.get("seniority") or plan.get("work_mode"):

        clear_matches = []

        remaining_jobs = list(unique_jobs)

    relevant_jobs = list(clear_matches)

    rejected_jobs = []

    uncertain_jobs = []

    relevance_errors = []

    relevance_decisions = []

    batch_count = 0

    print("Unique postings:", len(unique_jobs))

    print("Clear title matches:", len(clear_matches))

    print("Postings requiring review:", len(remaining_jobs))

    for job in clear_matches:

        relevance_decisions.append({
            "job_id": job.get("id"),
            "title": job.get("title"),
            "relevance": "relevant",
            "reason": "Approved title match",
            "method": "title_matching"
        })

    # --------------------------------
    # 2. LLM BATCH CLASSIFICATION
    # --------------------------------

    for start in range(
        0,
        len(remaining_jobs),
        RELEVANCE_BATCH_SIZE
    ):

        batch = remaining_jobs[
            start:start + RELEVANCE_BATCH_SIZE
        ]

        batch_count += 1

        print(
            f"\nProcessing relevance batch "
            f"{batch_count}"
        )

        print("Batch size:", len(batch))

        try:

            decisions = classify_relevance_batch(
                batch,
                plan
            )

        except Exception as error:

            message = (
                f"Relevance batch {batch_count} "
                f"failed: {type(error).__name__}"
            )

            relevance_errors.append(message)

            print(message)

            uncertain_jobs.extend(batch)

            for job in batch:

                relevance_decisions.append({
                    "job_id": job.get("id"),
                    "title": job.get("title"),
                    "relevance": "uncertain",
                    "reason": "Classification failed",
                    "method": "fallback"
                })

            continue

        # --------------------------------
        # 3. DISTRIBUTE CLASSIFIED JOBS
        # --------------------------------

        for index, job in enumerate(batch):

            decision = decisions[index]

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
                "method": "llm"
            })

    # --------------------------------
    # 4. CALCULATE FINAL COUNTS
    # --------------------------------

    relevant_count = len(relevant_jobs)

    irrelevant_count = len(rejected_jobs)

    uncertain_count = len(uncertain_jobs)

    target_count = plan["target_count"]

    target_reached = relevant_count >= target_count

    processing_summary = {
        "raw_count": len(
            state.get("raw_jobs", [])
        ),
        "duplicate_count": state.get(
            "duplicate_count", 0
        ),
        "unique_count": len(unique_jobs),
        "title_match_count": len(clear_matches),
        "llm_review_count": len(remaining_jobs),
        "irrelevant_count": irrelevant_count,
        "uncertain_count": uncertain_count,
        "relevant_count": relevant_count,
        "relevance_batch_count": batch_count,
        "relevance_error_count": len(relevance_errors),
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
    # 5. UPDATE LANGGRAPH STATE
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
    plan: dict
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
                "title": job.get("title"),
                "location": job.get("location"),
                "description": (
                    job.get("description") or ""
                )[:1500]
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

    result = relevance_llm.invoke(messages)

    decisions = {}

    for decision in result.decisions:

        index = decision.posting_index

        if not 0 <= index < len(jobs):
            raise ValueError(
                "Invalid posting index."
            )

        if index in decisions:
            raise ValueError(
                "Duplicate posting decision."
            )

        decisions[index] = {
            "relevance": decision.relevance,
            "reason": decision.reason
        }

    if len(decisions) != len(jobs):
        raise ValueError(
            "Missing posting decisions."
        )

    return decisions