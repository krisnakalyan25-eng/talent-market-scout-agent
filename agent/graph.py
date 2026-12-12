
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from agent.state import AgentState

from agent.nodes import (
    intake_node,
    clarify_node,
    resolve_clarification_node,
    plan_search_node,
    unresolved_node
)


MAX_CLARIFICATION_ATTEMPTS = 2


def route_after_intake(state: AgentState):

    request = state["hiring_request"]

    if request["needs_clarification"]:

        if state.get("clarification_attempts", 0) >= \
                MAX_CLARIFICATION_ATTEMPTS:

            return "unresolved"

        return "clarify"

    if not request["role"] or not request["location"]:

        return "unresolved"

    return "plan_search"


def build_graph():

    builder = StateGraph(AgentState)

    builder.add_node("intake", intake_node)

    builder.add_node("clarify", clarify_node)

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

    builder.add_edge(START, "intake")

    routes = {
        "clarify": "clarify",
        "plan_search": "plan_search",
        "unresolved": "unresolved"
    }

    builder.add_conditional_edges(
        "intake",
        route_after_intake,
        routes
    )

    builder.add_edge(
        "clarify",
        "resolve_clarification"
    )

    builder.add_conditional_edges(
        "resolve_clarification",
        route_after_intake,
        routes
    )

    builder.add_edge("plan_search", END)

    builder.add_edge("unresolved", END)

    memory = MemorySaver()

    return builder.compile(
        checkpointer=memory
    )
