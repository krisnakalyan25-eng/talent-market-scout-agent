
import json

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.types import interrupt

from config import GOOGLE_API_KEY, GEMINI_MODEL
from agent.state import AgentState
from agent.schemas import HiringRequest, SearchPlan
from agent.prompts import (
    INTAKE_PROMPT,
    CLARIFICATION_PROMPT,
    SEARCH_PLAN_PROMPT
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
