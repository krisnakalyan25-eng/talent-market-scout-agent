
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
    execute_search_tools_node
)


MAX_CLARIFICATION_ATTEMPTS = 2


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


def route_after_planning(state: AgentState):

    if (
        state.get("status") == "search_plan_created"
        and state.get("search_plan")
    ):

        return "select_search_tools"

    return "end"


def route_after_tool_selection(state: AgentState):

    if (
        state.get("status") == "tools_selected"
        and state.get("tool_calls")
    ):

        return "execute_search_tools"

    return "end"


def build_graph():

    builder = StateGraph(AgentState)

    # Register nodes.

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

    # Initial edge.

    builder.add_edge(
        START,
        "intake"
    )

    # Intake and clarification routing.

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

    # Search planning routing.

    builder.add_conditional_edges(
        "plan_search",
        route_after_planning,
        {
            "select_search_tools":
                "select_search_tools",
            "end": END
        }
    )

    # Tool selection routing.

    builder.add_conditional_edges(
        "select_search_tools",
        route_after_tool_selection,
        {
            "execute_search_tools":
                "execute_search_tools",
            "end": END
        }
    )

    # Temporary ending points.

    builder.add_edge(
        "execute_search_tools",
        END
    )

    builder.add_edge(
        "unresolved",
        END
    )

    memory = MemorySaver()

    return builder.compile(
        checkpointer=memory
    )
