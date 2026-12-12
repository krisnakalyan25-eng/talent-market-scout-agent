
from typing import TypedDict, NotRequired


class AgentState(TypedDict):

    user_request: str

    hiring_request: NotRequired[dict]

    status: NotRequired[str]

    clarification_history: NotRequired[list[dict]]

    clarification_attempts: NotRequired[int]

    assumptions: NotRequired[list[str]]

    search_plan: NotRequired[dict]

    tool_calls: NotRequired[list[dict]]

    tool_results: NotRequired[list[dict]]

    raw_jobs: NotRequired[list[dict]]

    search_errors: NotRequired[list[str]]

    search_metadata: NotRequired[list[dict]]
    
    pagination_requests: NotRequired[int]

    pagination_completed: NotRequired[bool]

    pagination_stop_reason: NotRequired[str]