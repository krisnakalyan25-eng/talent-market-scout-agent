from pydantic import field_validator, model_validator
from agent.recovery import valid_batch_rows
from typing import Literal
from pydantic import BaseModel, Field


class HiringRequest(BaseModel):

    role: str | None = Field(
        default=None,
        description="The job role requested by the user"
    )

    location: str | None = Field(
        default=None,
        description="The requested hiring location"
    )

    seniority: str | None = Field(
        default=None,
        description="Experience or seniority level"
    )

    work_mode: str | None = Field(
        default=None,
        description="Remote, hybrid or onsite"
    )

    currency: str | None = Field(
        default=None,
        description="Preferred salary currency"
    )

    needs_clarification: bool = Field(
        description="Whether the role or location is unclear"
    )

    questions: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="Targeted clarification questions"
    )

class SearchPlan(BaseModel):

    primary_role: str = Field(
        min_length=1,
        description="The original requested job role"
    )

    title_variants: list[str] = Field(
        min_length=1,
        max_length=5,
        description="Relevant alternative job titles"
    )

    location: str = Field(
        min_length=1,
        description="The confirmed hiring location"
    )

    country: Literal["in", "us", "gb", "ca", "au"]

    max_days_old: int = Field(
        default=30,
        ge=1,
        le=90
    )

    target_count: int = Field(
        default=100,
        ge=1,
        le=300
    )

    results_per_page: int = Field(
        default=50,
        ge=1,
        le=50
    )

    seniority: str | None = None

    work_mode: str | None = None

    currency: str = Field(
        description="Currency of the job market"
    )

    assumptions: list[str] = Field(
        default_factory=list
    )
class JobRelevanceDecision(BaseModel):
    # Ask for the field in the provider schema but contain omissions to one row.
    @model_validator(mode="before")
    @classmethod
    def handle_missing_duty(cls, data):
        if isinstance(data, dict) and "primary_duty" not in data:
            return {**data, "primary_duty": None}
        return data

    primary_duty: str | None = Field(
        description="Copy 4+ consecutive words describing a primary duty for relevant decisions. Otherwise null."
    )

    posting_index: int = Field(
        strict=True, ge=0,
        description="Index of the job posting in the batch"
    )

    relevance: Literal[
        "relevant",
        "irrelevant",
        "uncertain"
    ]

    reason: str = Field(
        min_length=1,
        description="Short evidence-based explanation"
    )


class JobRelevanceBatch(BaseModel):

    decisions: list[JobRelevanceDecision]

    @field_validator("decisions", mode="before")
    @classmethod
    def keep_valid(cls, rows):
        return valid_batch_rows(rows, JobRelevanceDecision)