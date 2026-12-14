import operator
from typing import Annotated, Literal

from typing import TypedDict, NotRequired


class SkillsAnalysis(TypedDict):
    counts: dict[str, int]
    analyzed: int
    analyzed_indices: list[int]
    failed: int
    failed_indices: list[int]
    missing: int
    errors: list[str]
    coverage_pct: float
    with_skills: int
    skill_coverage_pct: float
    empty_responses: int
    filtered_empty: int
    truncated: int


class SkillWorker(TypedDict):
    batch_id: int
    rows: list[tuple[int, str]]
    excluded: NotRequired[dict[int, list[str]]]


class SkillResult(TypedDict):
    batch_id: int
    mentions: dict[int, list[str]]
    empty_indices: list[int]
    failed: list[int]
    errors: list[str]


class AgentState(TypedDict):
    auto_approve: NotRequired[bool]
    proposed_plan: NotRequired[dict]
    approved_plan: NotRequired[dict]
    plan_edits: NotRequired[dict]
    approval_status: NotRequired[Literal["pending", "approved", "edited", "auto_approved", "cancelled", "invalid"]]
    model_errors: NotRequired[list[str]]
    skill_results: Annotated[NotRequired[list[SkillResult]], operator.add]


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
    unique_jobs: NotRequired[list[dict]]

    relevant_jobs: NotRequired[list[dict]]

    rejected_jobs: NotRequired[list[dict]]

    duplicate_count: NotRequired[int]

    irrelevant_count: NotRequired[int]

    relevant_count: NotRequired[int]

    target_reached: NotRequired[bool]

    processing_summary: NotRequired[dict]

    uncertain_jobs: NotRequired[list[dict]]

    uncertain_count: NotRequired[int]

    relevance_errors: NotRequired[list[str]]

    relevance_batch_count: NotRequired[int]

    relevance_decisions: NotRequired[list[dict]]
    broadening_attempts: NotRequired[int]

    broadening_history: NotRequired[list[dict]]

    active_search_days: NotRequired[int]

    collection_stop_reason: NotRequired[str]

    collection_completed: NotRequired[bool]
    relevance_cache: NotRequired[dict]

    relevance_cache_hits: NotRequired[int]

    relevance_cache_misses: NotRequired[int]
    demand_analysis: NotRequired[dict]
    compensation_analysis: NotRequired[dict]

    skills_analysis: NotRequired[SkillsAnalysis]
    market_brief: NotRequired[dict[str, object]]
