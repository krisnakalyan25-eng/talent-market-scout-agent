
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from config import GOOGLE_API_KEY, GEMINI_MODEL
from agent.state import AgentState
from agent.schemas import HiringRequest
from agent.prompts import INTAKE_PROMPT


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
        "hiring_request": result,
        "status": "intake_completed"
    }


def clarify_node(state: AgentState):

    print("\n[NODE] Clarification")

    hiring_request = state["hiring_request"]

    for index, question in enumerate(
        hiring_request.questions, start=1
    ):
        print(f"{index}. {question}")

    return {
        "status": "clarification_required"
    }


def plan_search_node(state: AgentState):

    print("\n[NODE] Search Planning")

    hiring_request = state["hiring_request"]

    print("Role:", hiring_request.role)
    print("Location:", hiring_request.location)

    return {
        "status": "ready_for_search"
    }
