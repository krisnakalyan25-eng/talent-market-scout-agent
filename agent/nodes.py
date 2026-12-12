
import json

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.types import interrupt

from config import GOOGLE_API_KEY, GEMINI_MODEL
from agent.state import AgentState
from agent.schemas import HiringRequest
from agent.prompts import (
    INTAKE_PROMPT,
    CLARIFICATION_PROMPT
)


llm = ChatGoogleGenerativeAI(
    model=GEMINI_MODEL,
    google_api_key=GOOGLE_API_KEY
)

structured_llm = llm.with_structured_output(
    HiringRequest
)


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

    print("Role:", hiring_request["role"])
    print("Location:", hiring_request["location"])

    return {
        "status": "ready_for_search"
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
