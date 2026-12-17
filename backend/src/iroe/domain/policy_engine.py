from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from .models import (
    ApplicationSnapshotInput,
    EvaluationStatus,
    PolicyDefinition,
    PolicyMode,
    RuleOperator,
    TranscriptionStatus,
)

ENGINE_NAME = "iroe-policy-engine"
ENGINE_VERSION = "0.1.0"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CompiledPolicy:
    programme_code: str
    policy_version: str
    mode: PolicyMode
    canonical_definition: str
    content_hash: str
    published_at: str | None = None
    created_by: str | None = None
    approved_by: str | None = None
    approval_reference: str | None = None

    @property
    def definition(self) -> PolicyDefinition:
        return PolicyDefinition.model_validate_json(self.canonical_definition)


@dataclass(frozen=True, slots=True)
class CapturedApplicationSnapshot:
    tenant_id: str
    application_id: str
    canonical_payload: str
    content_hash: str

    @property
    def payload(self) -> ApplicationSnapshotInput:
        return ApplicationSnapshotInput.model_validate_json(self.canonical_payload)


@dataclass(frozen=True, slots=True)
class EligibilityEvaluation:
    programme_code: str
    policy_version: str
    policy_mode: PolicyMode
    status: EvaluationStatus
    failed_rule_ids: tuple[str, ...]
    failure_codes: tuple[str, ...]
    missing_fields: tuple[str, ...]
    invalid_rule_inputs: tuple[str, ...]
    missing_evidence: tuple[str, ...]
    evidence_issues: tuple[str, ...]
    score: float | None
    maximum_score: float | None
    score_percent: float | None
    matched_priority_criteria: tuple[str, ...]
    unmatched_priority_criteria: tuple[str, ...]
    unassessed_priority_criteria: tuple[str, ...]
    unscored_criteria: tuple[str, ...]
    policy_hash: str
    snapshot_hash: str
    input_hash: str
    result_hash: str
    engine_name: str
    engine_version: str
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["policy_mode"] = self.policy_mode.value
        value["status"] = self.status.value
        return value


def compile_preview_policy(definition: PolicyDefinition) -> CompiledPolicy:
    canonical = _canonical_json(definition.model_dump(mode="json"))
    return CompiledPolicy(
        programme_code=definition.programme_code,
        policy_version=definition.policy_version,
        mode=PolicyMode.PREVIEW,
        canonical_definition=canonical,
        content_hash=_sha256(canonical),
    )


def publish_policy(
    definition: PolicyDefinition,
    *,
    created_by: str,
    approved_by: str,
    approval_reference: str,
    published_at: datetime | None = None,
) -> CompiledPolicy:
    if definition.source.transcription_status is not TranscriptionStatus.VERIFIED:
        raise ValueError("official publication requires programme-owner source verification")
    if created_by.strip() == approved_by.strip():
        raise ValueError("policy creator and approver must be different actors")
    if not approval_reference.strip():
        raise ValueError("approval_reference is required for official publication")

    canonical = _canonical_json(definition.model_dump(mode="json"))
    publication_time = published_at or datetime.now(timezone.utc)
    if publication_time.tzinfo is None:
        raise ValueError("published_at must be timezone-aware")

    return CompiledPolicy(
        programme_code=definition.programme_code,
        policy_version=definition.policy_version,
        mode=PolicyMode.OFFICIAL,
        canonical_definition=canonical,
        content_hash=_sha256(canonical),
        published_at=publication_time.isoformat(),
        created_by=created_by.strip(),
        approved_by=approved_by.strip(),
        approval_reference=approval_reference.strip(),
    )


def capture_application_snapshot(value: ApplicationSnapshotInput) -> CapturedApplicationSnapshot:
    canonical = _canonical_json(value.model_dump(mode="json"))
    return CapturedApplicationSnapshot(
        tenant_id=value.tenant_id,
        application_id=value.application_id,
        canonical_payload=canonical,
        content_hash=_sha256(canonical),
    )


_MISSING = object()


def _resolve_field(data: dict[str, Any], path: str) -> Any:
    current: Any = data
    for segment in path.split("."):
        if not isinstance(current, dict) or segment not in current:
            return _MISSING
        current = current[segment]
    return current


def _decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InvalidOperation
    return Decimal(str(value))


def _evaluate_operator(actual: Any, operator: RuleOperator, expected: Any) -> bool:
    if operator is RuleOperator.EXISTS:
        return (actual is not _MISSING) is bool(expected)
    if actual is _MISSING:
        raise KeyError("missing field")
    if operator is RuleOperator.EQ:
        return actual == expected
    if operator is RuleOperator.NE:
        return actual != expected
    if operator is RuleOperator.IN:
        return actual in expected
    if operator is RuleOperator.NOT_IN:
        return actual not in expected
    if operator is RuleOperator.GTE:
        return _decimal(actual) >= _decimal(expected)
    if operator is RuleOperator.LTE:
        return _decimal(actual) <= _decimal(expected)
    if operator is RuleOperator.GT:
        return _decimal(actual) > _decimal(expected)
    if operator is RuleOperator.LT:
        return _decimal(actual) < _decimal(expected)
    if operator in {RuleOperator.CONTAINS_ANY, RuleOperator.CONTAINS_ALL}:
        if not isinstance(actual, (list, tuple, set, frozenset)):
            raise TypeError("contains operators require an array-like application value")
        actual_set = set(actual)
        expected_set = set(expected)
        if operator is RuleOperator.CONTAINS_ANY:
            return bool(actual_set & expected_set)
        return expected_set <= actual_set
    raise ValueError(f"unsupported operator: {operator}")


def evaluate_eligibility(
    policy: CompiledPolicy,
    snapshot: CapturedApplicationSnapshot,
) -> EligibilityEvaluation:
    definition = policy.definition
    payload = snapshot.payload
    failed_rule_ids: list[str] = []
    failure_codes: list[str] = []
    missing_fields: list[str] = []
    invalid_rule_inputs: list[str] = []

    for rule in definition.eligibility_rules:
        actual = _resolve_field(payload.data, rule.field)
        if actual is _MISSING and rule.operator is not RuleOperator.EXISTS:
            missing_fields.append(rule.field)
            continue
        try:
            passed = _evaluate_operator(actual, rule.operator, rule.expected)
        except (InvalidOperation, TypeError, ValueError):
            invalid_rule_inputs.append(rule.rule_id)
            continue
        if not passed:
            failed_rule_ids.append(rule.rule_id)
            failure_codes.append(rule.failure_code)

    evidence_by_code = {item.evidence_code: item for item in payload.evidence}
    missing_evidence: list[str] = []
    evidence_issues: list[str] = []
    for requirement in definition.evidence_requirements:
        item = evidence_by_code.get(requirement.evidence_code)
        if item is None:
            missing_evidence.append(requirement.evidence_code)
        elif item.status not in requirement.accepted_statuses:
            evidence_issues.append(requirement.evidence_code)

    matched_priority_criteria: list[str] = []
    unmatched_priority_criteria: list[str] = []
    unassessed_priority_criteria: list[str] = []
    for criterion in definition.priority_criteria:
        actual = _resolve_field(payload.data, criterion.field)
        if actual is _MISSING:
            unassessed_priority_criteria.append(criterion.criterion_id)
            continue
        try:
            matched = _evaluate_operator(actual, criterion.operator, criterion.expected)
        except (InvalidOperation, TypeError, ValueError):
            unassessed_priority_criteria.append(criterion.criterion_id)
            continue
        if matched:
            matched_priority_criteria.append(criterion.criterion_id)
        else:
            unmatched_priority_criteria.append(criterion.criterion_id)

    score = 0.0
    maximum_score = sum(item.points for item in definition.scoring_criteria)
    unscored_criteria: list[str] = []
    for criterion in definition.scoring_criteria:
        actual = _resolve_field(payload.data, criterion.field)
        if actual is _MISSING:
            unscored_criteria.append(criterion.criterion_id)
            continue
        try:
            matched = _evaluate_operator(actual, criterion.operator, criterion.expected)
        except (InvalidOperation, TypeError, ValueError):
            unscored_criteria.append(criterion.criterion_id)
            continue
        if matched:
            score += criterion.points

    if failed_rule_ids:
        status = EvaluationStatus.INELIGIBLE
    elif missing_fields or missing_evidence or evidence_issues:
        status = EvaluationStatus.INCOMPLETE
    elif invalid_rule_inputs or unassessed_priority_criteria or unscored_criteria:
        status = EvaluationStatus.NEEDS_REVIEW
    else:
        status = EvaluationStatus.ELIGIBLE

    if maximum_score:
        score_value: float | None = score
        maximum_score_value: float | None = maximum_score
        score_percent: float | None = round((score / maximum_score) * 100, 4)
    else:
        score_value = None
        maximum_score_value = None
        score_percent = None

    input_payload = {
        "policy_hash": policy.content_hash,
        "snapshot_hash": snapshot.content_hash,
        "engine_name": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
    }
    input_hash = _sha256(_canonical_json(input_payload))
    result_payload = {
        "status": status.value,
        "failed_rule_ids": sorted(failed_rule_ids),
        "failure_codes": sorted(failure_codes),
        "missing_fields": sorted(set(missing_fields)),
        "invalid_rule_inputs": sorted(invalid_rule_inputs),
        "missing_evidence": sorted(missing_evidence),
        "evidence_issues": sorted(evidence_issues),
        "score": score_value,
        "maximum_score": maximum_score_value,
        "score_percent": score_percent,
        "matched_priority_criteria": sorted(matched_priority_criteria),
        "unmatched_priority_criteria": sorted(unmatched_priority_criteria),
        "unassessed_priority_criteria": sorted(unassessed_priority_criteria),
        "unscored_criteria": sorted(unscored_criteria),
        "input_hash": input_hash,
    }
    warnings = ("NON_AUTHORITATIVE_PREVIEW",) if policy.mode is PolicyMode.PREVIEW else ()

    return EligibilityEvaluation(
        programme_code=policy.programme_code,
        policy_version=policy.policy_version,
        policy_mode=policy.mode,
        status=status,
        failed_rule_ids=tuple(sorted(failed_rule_ids)),
        failure_codes=tuple(sorted(failure_codes)),
        missing_fields=tuple(sorted(set(missing_fields))),
        invalid_rule_inputs=tuple(sorted(invalid_rule_inputs)),
        missing_evidence=tuple(sorted(missing_evidence)),
        evidence_issues=tuple(sorted(evidence_issues)),
        score=score_value,
        maximum_score=maximum_score_value,
        score_percent=score_percent,
        matched_priority_criteria=tuple(sorted(matched_priority_criteria)),
        unmatched_priority_criteria=tuple(sorted(unmatched_priority_criteria)),
        unassessed_priority_criteria=tuple(sorted(unassessed_priority_criteria)),
        unscored_criteria=tuple(sorted(unscored_criteria)),
        policy_hash=policy.content_hash,
        snapshot_hash=snapshot.content_hash,
        input_hash=input_hash,
        result_hash=_sha256(_canonical_json(result_payload)),
        engine_name=ENGINE_NAME,
        engine_version=ENGINE_VERSION,
        warnings=warnings,
    )

