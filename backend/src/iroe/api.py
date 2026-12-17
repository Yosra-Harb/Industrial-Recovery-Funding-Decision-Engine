from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from .catalog import get_policy_template, list_policy_templates
from .domain.models import ApplicationSnapshotInput, PolicyDefinition
from .domain.policy_engine import (
    capture_application_snapshot,
    compile_preview_policy,
    evaluate_eligibility,
)


class PreviewEvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy: PolicyDefinition
    snapshot: ApplicationSnapshotInput


app = FastAPI(
    title="IROE Tender Policy Core",
    version="0.1.0",
    description=(
        "Non-authoritative preview API for versioned industrial recovery "
        "programme policies and eligibility evaluation."
    ),
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "iroe-policy-core", "version": "0.1.0"}


@app.get("/v1/policy-templates")
def policy_templates() -> list[dict[str, str]]:
    return list_policy_templates()


@app.get("/v1/policy-templates/{programme_code}")
def policy_template(programme_code: str) -> dict:
    try:
        definition = get_policy_template(programme_code)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="policy template not found") from exc
    return definition.model_dump(mode="json")


@app.post("/v1/evaluations/preview")
def preview_evaluation(request: PreviewEvaluationRequest) -> dict:
    policy = compile_preview_policy(request.policy)
    snapshot = capture_application_snapshot(request.snapshot)
    return evaluate_eligibility(policy, snapshot).to_dict()

