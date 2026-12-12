
from typing import TypedDict, NotRequired


class AgentState(TypedDict):

    user_request: str

    hiring_request: NotRequired[dict]

    status: NotRequired[str]

    clarification_history: NotRequired[list[dict]]

    clarification_attempts: NotRequired[int]

    assumptions: NotRequired[list[str]]

    search_plan: NotRequired[dict]
