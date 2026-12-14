
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from agent.state import AgentState

from agent.nodes import (
    intake_node,
    clarify_node,
    resolve_clarification_node,
    plan_search_node,
    unresolved_node,
    select_search_tools_node,
    execute_search_tools_node,
    paginate_jobs_node,
    deduplicate_jobs_node,
    filter_relevant_jobs_node
)


MAX_CLARIFICATION_ATTEMPTS = 2


# --------------------------------
# 1. INTAKE ROUTING
# --------------------------------

def route_after_intake(state: AgentState):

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
        return "select_search_tools"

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

    return "end"


# --------------------------------
# 5. BUILD GRAPH
# --------------------------------

def build_graph():

    builder = StateGraph(AgentState)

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
        "clarify": "clarify",
        "plan_search": "plan_search",
        "unresolved": "unresolved"
    }

    builder.add_conditional_edges(
        "intake",
        route_after_intake,
        intake_routes
    )

    builder.add_edge(
        "clarify",
        "resolve_clarification"
    )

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
            "select_search_tools": "select_search_tools",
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
            "end": END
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
    # ENDING POINTS
    # --------------------------------

    builder.add_edge(
        "filter_relevant_jobs",
        END
    )

    builder.add_edge(
        "unresolved",
        END
    )

    # --------------------------------
    # CHECKPOINTER
    # --------------------------------

    memory = MemorySaver()

    return builder.compile(
        checkpointer=memory
    )
