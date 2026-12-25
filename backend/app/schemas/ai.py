"""Schemas every AI response must satisfy before it is stored or shown."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

UNKNOWN = "Unknown"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
Level = Literal["high", "medium", "low"]


class Fact(BaseModel):
    statement: Line
    source: Line = Field(description="Exact source URL, or 'workspace' for CRM data")
    evidence: Level


class DetectedSignal(BaseModel):
    signal_type: Literal["funding", "expansion", "hiring", "leadership_change", "product_launch"]
    description: Line
    source: Line
    confidence: Level


class Source(BaseModel):
    title: Line
    url: Line


class ResearchData(BaseModel):
    company_overview: Text
    industry_analysis: Text
    products_and_services: list[Line] = Field(max_length=12)
    target_customers: list[Line] = Field(max_length=12)
    employee_count: Line = UNKNOWN
    annual_revenue: Line = UNKNOWN
    recent_funding: Line = UNKNOWN
    verified_facts: list[Fact] = Field(max_length=20)
    business_challenges: list[Line] = Field(max_length=10, description="Hypotheses, not facts")
    pain_points: list[Line] = Field(max_length=10, description="Hypotheses, not facts")
    buying_signals: list[DetectedSignal] = Field(max_length=10)
    decision_maker_roles: list[Line] = Field(max_length=10)
    product_fit_rating: Level
    product_fit_analysis: Text
    recommended_approach: Text
    outreach_suggestions: list[Line] = Field(max_length=8)
    discovery_questions: list[Line] = Field(max_length=12)


class OutreachVariation(BaseModel):
    subject: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    introduction: Line
    pain_point: Line
    value_proposition: Line
    call_to_action: Line
    body: Text


class OutreachData(BaseModel):
    variations: list[OutreachVariation] = Field(min_length=1, max_length=3)


class ScoreExplanation(BaseModel):
    summary: Text
    increased_by: list[Line] = Field(max_length=7)
    held_back_by: list[Line] = Field(max_length=7)
    next_action: Line


class NextStep(BaseModel):
    next_action: Line
    rationale: Line
