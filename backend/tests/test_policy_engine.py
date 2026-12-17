from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from iroe.domain.models import (
    ApplicationSnapshotInput,
    EvaluationStatus,
    PolicyDefinition,
    SnapshotEvidence,
)
from iroe.domain.policy_engine import (
    capture_application_snapshot,
    compile_preview_policy,
    evaluate_eligibility,
    publish_policy,
)


ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "src" / "iroe" / "policies"


def load_policy(name: str) -> PolicyDefinition:
    return PolicyDefinition.model_validate_json((POLICIES / name).read_text(encoding="utf-8"))


def packaging_data() -> dict:
    return {
        "registration_status": "registered",
        "location_scope": "west_bank",
        "enterprise_size": "small",
        "activity_codes": ["food_contact_packaging"],
        "operational_status": "operating",
        "food_sector_supply_capable": True,
        "cost_share_percent": 15,
        "accepts_technical_assistance": True,
        "will_prepare_investment_plan": True,
        "environmental_practices_commitment": True,
        "safety_measures_commitment": True,
        "has_food_sector_clients": True,
        "growth_or_export_opportunity": True,
        "preserves_or_creates_jobs": True,
        "women_inclusion_priority_met": True,
        "uses_local_supply_chain": True,
    }


def snapshot(data: dict, evidence_codes: tuple[str, ...]) -> ApplicationSnapshotInput:
    return ApplicationSnapshotInput(
        tenant_id="tenant-pfi-preview",
        application_id="application-001",
        captured_at=datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc),
        data=data,
        evidence=tuple(
            SnapshotEvidence(evidence_code=code, status="verified") for code in evidence_codes
        ),
    )


class PolicyEngineTests(unittest.TestCase):
    def test_packaging_case_is_eligible_without_inventing_unpublished_weights(self) -> None:
        definition = load_policy("pfi_erp_food_packaging_v1.json")
        policy = compile_preview_policy(definition)
        captured = capture_application_snapshot(
            snapshot(
                packaging_data(),
                ("legal_registration", "operating_evidence", "cost_share_commitment"),
            )
        )

        result = evaluate_eligibility(policy, captured)

        self.assertEqual(EvaluationStatus.ELIGIBLE, result.status)
        self.assertIsNone(result.score)
        self.assertIsNone(result.score_percent)
        self.assertEqual(
            ("food_clients", "growth_or_export", "jobs", "local_inputs", "women_inclusion"),
            result.matched_priority_criteria,
        )
        self.assertEqual(("NON_AUTHORITATIVE_PREVIEW",), result.warnings)

    def test_known_geographic_failure_is_ineligible(self) -> None:
        definition = load_policy("pfi_erp_food_packaging_v1.json")
        data = packaging_data()
        data["location_scope"] = "gaza"
        captured = capture_application_snapshot(
            snapshot(
                data,
                ("legal_registration", "operating_evidence", "cost_share_commitment"),
            )
        )

        result = evaluate_eligibility(compile_preview_policy(definition), captured)

        self.assertEqual(EvaluationStatus.INELIGIBLE, result.status)
        self.assertIn("OUTSIDE_PROGRAMME_GEOGRAPHY", result.failure_codes)

    def test_missing_evidence_is_incomplete_not_ineligible(self) -> None:
        definition = load_policy("pfi_erp_food_packaging_v1.json")
        captured = capture_application_snapshot(snapshot(packaging_data(), ("legal_registration",)))

        result = evaluate_eligibility(compile_preview_policy(definition), captured)

        self.assertEqual(EvaluationStatus.INCOMPLETE, result.status)
        self.assertEqual(
            ("cost_share_commitment", "operating_evidence"),
            result.missing_evidence,
        )

    def test_missing_application_value_is_incomplete(self) -> None:
        definition = load_policy("pfi_erp_food_packaging_v1.json")
        data = packaging_data()
        del data["cost_share_percent"]
        captured = capture_application_snapshot(
            snapshot(
                data,
                ("legal_registration", "operating_evidence", "cost_share_commitment"),
            )
        )

        result = evaluate_eligibility(compile_preview_policy(definition), captured)

        self.assertEqual(EvaluationStatus.INCOMPLETE, result.status)
        self.assertEqual(("cost_share_percent",), result.missing_fields)

    def test_export_challenge_does_not_invent_a_score(self) -> None:
        definition = load_policy("pfi_tasdeer_export_challenge_v1.json")
        data = {
            "registration_type": "industrial_enterprise",
            "exporting_years": 3,
            "baseline_export_data_available": True,
            "audited_financials_available": True,
            "tax_status": "compliant",
            "financially_solvent": True,
            "accepts_results_based_funding": True,
            "due_diligence_passed": True,
            "has_conflicting_tasdeer_grant": False,
            "sector_code": "food_processing",
        }
        evidence = (
            "completed_application",
            "industrial_registration_or_license",
            "audited_financials_2023_2024",
            "tax_clearance",
            "export_baseline_documents",
        )

        result = evaluate_eligibility(
            compile_preview_policy(definition),
            capture_application_snapshot(snapshot(data, evidence)),
        )

        self.assertEqual(EvaluationStatus.ELIGIBLE, result.status)
        self.assertIsNone(result.score)
        self.assertIsNone(result.score_percent)

    def test_export_challenge_rejects_an_explicitly_excluded_sector(self) -> None:
        definition = load_policy("pfi_tasdeer_export_challenge_v1.json")
        data = {
            "registration_type": "industrial_enterprise",
            "exporting_years": 4,
            "baseline_export_data_available": True,
            "audited_financials_available": True,
            "tax_status": "compliant",
            "financially_solvent": True,
            "accepts_results_based_funding": True,
            "due_diligence_passed": True,
            "has_conflicting_tasdeer_grant": False,
            "sector_code": "tobacco",
        }
        evidence = (
            "completed_application",
            "industrial_registration_or_license",
            "audited_financials_2023_2024",
            "tax_clearance",
            "export_baseline_documents",
        )

        result = evaluate_eligibility(
            compile_preview_policy(definition),
            capture_application_snapshot(snapshot(data, evidence)),
        )

        self.assertEqual(EvaluationStatus.INELIGIBLE, result.status)
        self.assertIn("EXCLUDED_SECTOR", result.failure_codes)

    def test_hashes_and_result_are_reproducible(self) -> None:
        definition = load_policy("pfi_erp_food_packaging_v1.json")
        raw = definition.model_dump(mode="json")
        reordered = json.loads(json.dumps(raw, ensure_ascii=False, sort_keys=False))
        policy_a = compile_preview_policy(definition)
        policy_b = compile_preview_policy(PolicyDefinition.model_validate(reordered))
        captured = capture_application_snapshot(
            snapshot(
                packaging_data(),
                ("legal_registration", "operating_evidence", "cost_share_commitment"),
            )
        )

        result_a = evaluate_eligibility(policy_a, captured)
        result_b = evaluate_eligibility(policy_b, captured)

        self.assertEqual(policy_a.content_hash, policy_b.content_hash)
        self.assertEqual(result_a.input_hash, result_b.input_hash)
        self.assertEqual(result_a.result_hash, result_b.result_hash)

    def test_unverified_public_notice_cannot_be_officially_published(self) -> None:
        definition = load_policy("pfi_erp_food_packaging_v1.json")

        with self.assertRaisesRegex(ValueError, "programme-owner source verification"):
            publish_policy(
                definition,
                created_by="analyst-1",
                approved_by="programme-owner-1",
                approval_reference="approval-001",
            )

    def test_policy_schema_rejects_unknown_operator(self) -> None:
        raw = load_policy("pfi_erp_food_packaging_v1.json").model_dump(mode="json")
        raw["eligibility_rules"][0]["operator"] = "python_eval"

        with self.assertRaises(ValidationError):
            PolicyDefinition.model_validate(raw)


if __name__ == "__main__":
    unittest.main()

