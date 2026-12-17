from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class StrictFrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TranscriptionStatus(StrEnum):
    DRAFT = "draft_transcription_requires_owner_verification"
    VERIFIED = "verified_by_programme_owner"


class PolicyMode(StrEnum):
    PREVIEW = "preview"
    OFFICIAL = "official"


class EvaluationStatus(StrEnum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    INCOMPLETE = "incomplete"
    NEEDS_REVIEW = "needs_review"


class EvidenceStatus(StrEnum):
    PRESENT = "present"
    VERIFIED = "verified"
    REJECTED = "rejected"
    EXPIRED = "expired"


class RuleOperator(StrEnum):
    EQ = "eq"
    NE = "ne"
    IN = "in"
    NOT_IN = "not_in"
    GTE = "gte"
    LTE = "lte"
    GT = "gt"
    LT = "lt"
    EXISTS = "exists"
    CONTAINS_ANY = "contains_any"
    CONTAINS_ALL = "contains_all"


class SourceReference(StrictFrozenModel):
    authority: str = Field(min_length=1)
    title: str = Field(min_length=1)
    url: HttpUrl
    accessed_on: date
    transcription_status: TranscriptionStatus
    notes: str | None = None


class FundingLimits(StrictFrozenModel):
    currency: str = Field(min_length=3, max_length=3)
    indicative_amount_per_factory: float | None = Field(default=None, ge=0)
    maximum_amount_per_factory: float | None = Field(default=None, ge=0)
    minimum_cost_share_percent: float | None = Field(default=None, ge=0, le=100)
    total_budget: float | None = Field(default=None, ge=0)


class EligibilityRule(StrictFrozenModel):
    rule_id: str = Field(pattern=r"^[a-z0-9_]+$")
    field: str = Field(min_length=1)
    operator: RuleOperator
    expected: Any
    failure_code: str = Field(pattern=r"^[A-Z0-9_]+$")
    description_ar: str = Field(min_length=1)
    description_en: str = Field(min_length=1)


class EvidenceRequirement(StrictFrozenModel):
    evidence_code: str = Field(pattern=r"^[a-z0-9_]+$")
    accepted_statuses: tuple[EvidenceStatus, ...] = (
        EvidenceStatus.PRESENT,
        EvidenceStatus.VERIFIED,
    )
    description_ar: str = Field(min_length=1)
    description_en: str = Field(min_length=1)

    @field_validator("accepted_statuses")
    @classmethod
    def require_accepted_status(cls, value: tuple[EvidenceStatus, ...]) -> tuple[EvidenceStatus, ...]:
        if not value:
            raise ValueError("accepted_statuses cannot be empty")
        return value


class ScoringCriterion(StrictFrozenModel):
    criterion_id: str = Field(pattern=r"^[a-z0-9_]+$")
    field: str = Field(min_length=1)
    operator: RuleOperator
    expected: Any
    points: float = Field(gt=0)
    description_ar: str = Field(min_length=1)
    description_en: str = Field(min_length=1)


class PriorityCriterion(StrictFrozenModel):
    criterion_id: str = Field(pattern=r"^[a-z0-9_]+$")
    field: str = Field(min_length=1)
    operator: RuleOperator
    expected: Any
    description_ar: str = Field(min_length=1)
    description_en: str = Field(min_length=1)


class PolicyDefinition(StrictFrozenModel):
    schema_version: str = "1.0"
    programme_code: str = Field(pattern=r"^[a-z0-9_]+$")
    programme_name_ar: str = Field(min_length=1)
    programme_name_en: str = Field(min_length=1)
    policy_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    selection_mode: str = Field(min_length=1)
    source: SourceReference
    funding_limits: FundingLimits
    eligibility_rules: tuple[EligibilityRule, ...]
    evidence_requirements: tuple[EvidenceRequirement, ...] = ()
    priority_criteria: tuple[PriorityCriterion, ...] = ()
    scoring_criteria: tuple[ScoringCriterion, ...] = ()

    @field_validator("eligibility_rules")
    @classmethod
    def require_rules(cls, value: tuple[EligibilityRule, ...]) -> tuple[EligibilityRule, ...]:
        if not value:
            raise ValueError("at least one eligibility rule is required")
        ids = [rule.rule_id for rule in value]
        if len(ids) != len(set(ids)):
            raise ValueError("eligibility rule ids must be unique")
        return value


class SnapshotEvidence(StrictFrozenModel):
    evidence_code: str = Field(pattern=r"^[a-z0-9_]+$")
    status: EvidenceStatus
    content_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    source_reference: str | None = None


class ApplicationSnapshotInput(StrictFrozenModel):
    tenant_id: str = Field(min_length=1)
    application_id: str = Field(min_length=1)
    captured_at: datetime
    data: dict[str, Any]
    evidence: tuple[SnapshotEvidence, ...] = ()

