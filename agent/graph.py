from langgraph.types import Send
from agent.approval import approve_plan_node
from agent.report import skill_batches

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from agent.state import AgentState

from agent.nodes import (
    BROADENING_WINDOWS,
    skill_worker_node,
    intake_node,
    clarify_node,
    resolve_clarification_node,
    plan_search_node,
    unresolved_node,
    select_search_tools_node,
    execute_search_tools_node,
    paginate_jobs_node,
    deduplicate_jobs_node,
    filter_relevant_jobs_node,
    broaden_search_node,
    finalize_collection_node,
    analyze_demand_node,
    analyze_compensation_node,
    analyze_skills_node,
    generate_market_brief_node,
    MAX_BROADENING_ATTEMPTS,
    MAX_TOTAL_RAW_POSTINGS
)


MAX_CLARIFICATION_ATTEMPTS = 2


# --------------------------------
# 1. INTAKE ROUTING
# --------------------------------

def route_after_intake(state: AgentState):
    if state.get("status") in {"intake_failed", "clarification_failed"}:
        return "end"

    request = state["hiring_request"]

    if request["needs_clarification"]:

        if state.get(
            "clarification_attempts", 0
        ) >= MAX_CLARIFICATION_ATTEMPTS:

            return "unresolved"

        return "clarify"

    if not request["role"] or not request["location"]:

        return "unresolved"

    return "plan_search"


# --------------------------------
# 2. SEARCH PLANNING ROUTING
# --------------------------------

def route_after_planning(state: AgentState):

    if (
        state.get("status") == "search_plan_created"
        and state.get("search_plan")
    ):

        return "approve_plan"

    return "end"


# --------------------------------
# 3. TOOL SELECTION ROUTING
# --------------------------------

def route_after_tool_selection(state: AgentState):

    if (
        state.get("status") == "tools_selected"
        and state.get("tool_calls")
    ):

        return "execute_search_tools"

    return "end"


# --------------------------------
# 4. SEARCH EXECUTION ROUTING
# --------------------------------

def route_after_search(state: AgentState):

    if state.get("raw_jobs"):

        return "paginate_jobs"

    return "deduplicate_jobs"


# --------------------------------
# 5. RELEVANCE FILTERING ROUTING
# --------------------------------

def route_after_filtering(state: AgentState):

    if state.get("target_reached", False):

        return "finalize_collection"

    errors = state.get("search_errors", [])

    if any(
        message in error.lower()
        for error in errors
        for message in [
            "rate limit",
            "authentication",
            "access failed", "credentials"
        ]
    ):

        return "finalize_collection"

    if (
        len(state.get("raw_jobs", []))
        >= MAX_TOTAL_RAW_POSTINGS
    ):

        return "finalize_collection"

    attempts = state.get(
        "broadening_attempts", 0
    )

    initial = state.get("search_plan", {}).get("max_days_old", 30)
    if attempts >= min(MAX_BROADENING_ATTEMPTS, sum(d > initial for d in BROADENING_WINDOWS)):

        return "finalize_collection"

    return "broaden_search"


# --------------------------------
# 6. BUILD GRAPH
# --------------------------------

def dispatch_skills(state: AgentState):
    if not state.get("collection_completed"):
        return END
    return [Send("skill_worker", batch) for batch in skill_batches(state["relevant_jobs"])] or "analyze_skills"


def build_graph(max_concurrency: int = 2):
    if max_concurrency not in (1, 2, 3):
        raise ValueError("Choose 1 to 3 workers")

    builder = StateGraph(AgentState)
    builder.add_node("approve_plan", approve_plan_node)
    builder.add_conditional_edges("approve_plan", lambda s:
        "select_search_tools" if s["status"] == "plan_approved" else END,
        ["select_search_tools", END])

    # --------------------------------
    # REGISTER ALL NODES
    # --------------------------------

    builder.add_node(
        "intake",
        intake_node
    )

    builder.add_node(
        "clarify",
        clarify_node
    )

    builder.add_node(
        "resolve_clarification",
        resolve_clarification_node
    )

    builder.add_node(
        "plan_search",
        plan_search_node
    )

    builder.add_node(
        "unresolved",
        unresolved_node
    )

    builder.add_node(
        "select_search_tools",
        select_search_tools_node
    )

    builder.add_node(
        "execute_search_tools",
        execute_search_tools_node
    )

    builder.add_node(
        "paginate_jobs",
        paginate_jobs_node
    )

    builder.add_node(
        "deduplicate_jobs",
        deduplicate_jobs_node
    )

    builder.add_node(
        "filter_relevant_jobs",
        filter_relevant_jobs_node
    )

    builder.add_node(
        "broaden_search",
        broaden_search_node
    )

    builder.add_node(
        "finalize_collection",
        finalize_collection_node
    )

    # --------------------------------
    # INITIAL EDGE
    # --------------------------------

    builder.add_edge(
        START,
        "intake"
    )

    # --------------------------------
    # INTAKE AND CLARIFICATION ROUTING
    # --------------------------------

    intake_routes = {
        "end": END,
        "clarify": "clarify",
        "plan_search": "plan_search",
        "unresolved": "unresolved"
    }

    builder.add_conditional_edges(
        "intake",
        route_after_intake,
        intake_routes
    )

    builder.add_conditional_edges("clarify", lambda s:
        END if s["status"] == "cancelled" else "resolve_clarification",
        ["resolve_clarification", END])

    builder.add_conditional_edges(
        "resolve_clarification",
        route_after_intake,
        intake_routes
    )

    # --------------------------------
    # SEARCH PLANNING ROUTING
    # --------------------------------

    builder.add_conditional_edges(
        "plan_search",
        route_after_planning,
        {
            "approve_plan": "approve_plan",
            "end": END
        }
    )

    # --------------------------------
    # TOOL SELECTION ROUTING
    # --------------------------------

    builder.add_conditional_edges(
        "select_search_tools",
        route_after_tool_selection,
        {
            "execute_search_tools": "execute_search_tools",
            "end": END
        }
    )

    # --------------------------------
    # SEARCH EXECUTION ROUTING
    # --------------------------------

    builder.add_conditional_edges(
        "execute_search_tools",
        route_after_search,
        {
            "paginate_jobs": "paginate_jobs",
            "deduplicate_jobs": "deduplicate_jobs"
        }
    )

    # --------------------------------
    # DATA PROCESSING EDGES
    # --------------------------------

    builder.add_edge(
        "paginate_jobs",
        "deduplicate_jobs"
    )

    builder.add_edge(
        "deduplicate_jobs",
        "filter_relevant_jobs"
    )

    # --------------------------------
    # BROADENING CONDITIONAL ROUTING
    # --------------------------------

    builder.add_conditional_edges(
        "filter_relevant_jobs",
        route_after_filtering,
        {
            "broaden_search": "broaden_search",
            "finalize_collection": "finalize_collection"
        }
    )

    builder.add_edge(
        "broaden_search",
        "deduplicate_jobs"
    )

    # --------------------------------
    # ENDING POINTS
    # --------------------------------

    builder.add_node("analyze_demand", analyze_demand_node)
    builder.add_node("analyze_compensation", analyze_compensation_node)
    builder.add_edge("finalize_collection", "analyze_demand")
    builder.add_edge("analyze_demand", "analyze_compensation")
    builder.add_node("analyze_skills", analyze_skills_node)
    builder.add_node("generate_market_brief", generate_market_brief_node)
    builder.add_node("skill_worker", skill_worker_node)
    builder.add_conditional_edges("analyze_compensation", dispatch_skills,
                                  ["skill_worker", "analyze_skills", END])
    builder.add_edge("skill_worker", "analyze_skills")
    builder.add_edge("analyze_skills", "generate_market_brief")
    builder.add_edge("generate_market_brief", END)

    builder.add_edge(
        "unresolved",
        END
    )

    # --------------------------------
    # CHECKPOINTER
    # --------------------------------

    memory = MemorySaver()

    return builder.compile(checkpointer=memory).with_config(recursion_limit=40, max_concurrency=max_concurrency)
