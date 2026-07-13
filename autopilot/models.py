"""Structured outputs the browser agent must produce."""

from pydantic import BaseModel, Field


class HackathonListing(BaseModel):
    url: str = Field(description="Canonical devpost URL of the hackathon, e.g. https://something.devpost.com")
    title: str
    deadline_utc: str = Field(description="Submission deadline in ISO 8601 UTC if visible, else empty string")


class ScoutListings(BaseModel):
    hackathons: list[HackathonListing]


class HackathonBrief(BaseModel):
    """Everything the rules filter and the builder need, read from the hackathon pages."""

    url: str
    title: str
    deadline_utc: str = Field(description="ISO 8601 UTC deadline, empty if not found")
    theme_summary: str = Field(description="2-4 sentences: what the hackathon wants built")
    requirements: list[str] = Field(description="Concrete submission requirements as listed")
    judging_criteria: list[str] = Field(default_factory=list)
    prizes_summary: str = ""
    requires_video: bool = Field(description="True if a demo/pitch video is required")
    requires_team: bool = Field(description="True if solo entries are NOT allowed")
    requires_live_or_inperson: bool = Field(description="True if live judging, pitching, or in-person attendance is required")
    prohibits_ai_assistance: bool = Field(
        description="True if the rules prohibit AI-generated or AI-assisted work"
    )
    eligibility_notes: str = Field(default="", description="Region/age/other eligibility restrictions worth knowing")
    submission_fields: list[str] = Field(
        default_factory=list,
        description="Fields the Devpost submission form asks for (from the rules/submit page)",
    )
