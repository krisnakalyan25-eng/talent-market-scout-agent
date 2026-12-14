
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
from agent.schemas import HiringRequest, SearchPlan
from agent.prompts import (
    INTAKE_PROMPT,
    CLARIFICATION_PROMPT,
    SEARCH_PLAN_PROMPT,
    TOOL_SELECTION_PROMPT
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

    initial_searches = list(metadata)

    if any(
        "rate limit" in error.lower()
        for error in errors
    ):
        return {
            "pagination_requests": 0,
            "pagination_completed": False,
            "pagination_stop_reason":
                "API rate limit reached."
        }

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
            2, MAX_PAGES_PER_TITLE + 1
        ):

            if len(raw_jobs) >= raw_target:
                break

            if (
                pagination_requests
                >= MAX_PAGINATION_REQUESTS
            ):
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

            try:

                result = search_jobs.invoke(
                    arguments
                )

            except Exception:

                errors.append(
                    f"{role}, page {page}: "
                    "Tool execution failed."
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
                    f"{role}, page {page}: {error}"
                )

                print("Error:", error)

                break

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
                "retained_count":
                    len(accepted_jobs)
            })

            print("Retrieved jobs:", len(jobs))

            print(
                "Total raw postings:",
                len(raw_jobs)
            )

            if len(jobs) < page_size:
                break

        if any(
            "rate limit" in error.lower()
            for error in errors
        ):
            stop_reason = "API rate limit reached."
            break

        if len(raw_jobs) >= raw_target:
            stop_reason = "Raw collection target reached."
            break

        if (
            pagination_requests
            >= MAX_PAGINATION_REQUESTS
        ):
            stop_reason = "Pagination request limit reached."
            break

    if len(raw_jobs) >= raw_target:
        stop_reason = "Raw collection target reached."

    print("\n--- PAGINATION SUMMARY ---")

    print(
        "Additional page requests:",
        pagination_requests
    )

    print(
        "Total raw postings:",
        len(raw_jobs)
    )

    print("Stop reason:", stop_reason)

    print("Errors:", len(errors))

    return {
        "raw_jobs": raw_jobs,
        "search_metadata": metadata,
        "tool_results": tool_results,
        "search_errors": errors,
        "pagination_requests":
            pagination_requests,
        "pagination_completed": True,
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

def filter_relevant_jobs_node(state: AgentState):

    print("\n[NODE] Filter Relevant Jobs")

    unique_jobs = state.get("unique_jobs", [])

    plan = state["search_plan"]

    title_variants = plan["title_variants"]

    relevant_jobs, rejected_jobs = (
        filter_relevant_jobs(
            unique_jobs,
            title_variants
        )
    )

    relevant_count = len(relevant_jobs)

    irrelevant_count = len(rejected_jobs)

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
        "irrelevant_count": irrelevant_count,
        "relevant_count": relevant_count,
        "target_count": target_count,
        "target_reached": target_reached
    }

    print("\n--- DATA PROCESSING SUMMARY ---")

    print(
        "Raw postings:",
        processing_summary["raw_count"]
    )

    print(
        "Duplicates removed:",
        processing_summary["duplicate_count"]
    )

    print("Unique postings:", len(unique_jobs))

    print("Irrelevant postings:", irrelevant_count)

    print("Relevant postings:", relevant_count)

    print("Target postings:", target_count)

    print("Target reached:", target_reached)

    return {
        "relevant_jobs": relevant_jobs,
        "rejected_jobs": rejected_jobs,
        "irrelevant_count": irrelevant_count,
        "relevant_count": relevant_count,
        "target_reached": target_reached,
        "processing_summary": processing_summary,
        "status": (
            "target_reached"
            if target_reached
            else "insufficient_relevant_jobs"
        )
    }