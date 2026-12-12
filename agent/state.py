
from typing import TypedDict, NotRequired

from agent.schemas import HiringRequest


class AgentState(TypedDict):

    user_request: str

    hiring_request: NotRequired[HiringRequest]

    status: NotRequired[str]
