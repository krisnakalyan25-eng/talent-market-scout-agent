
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
