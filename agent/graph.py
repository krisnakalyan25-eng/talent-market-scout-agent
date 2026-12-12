
from langgraph.graph import StateGraph, START, END

from agent.state import AgentState

from agent.nodes import (
    intake_node,
    clarify_node,
    plan_search_node
)


def route_after_intake(state: AgentState):

    if state["hiring_request"].needs_clarification:
        return "clarify"

    return "plan_search"


def build_graph():

    builder = StateGraph(AgentState)

    builder.add_node("intake", intake_node)

    builder.add_node("clarify", clarify_node)

    builder.add_node("plan_search", plan_search_node)

    builder.add_edge(START, "intake")

    builder.add_conditional_edges(
        "intake",
        route_after_intake,
        {
            "clarify": "clarify",
            "plan_search": "plan_search"
        }
    )

    builder.add_edge("clarify", END)

    builder.add_edge("plan_search", END)

    return builder.compile()
