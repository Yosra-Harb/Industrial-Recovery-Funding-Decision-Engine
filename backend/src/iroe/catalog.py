from __future__ import annotations

import json
from importlib.resources import files

from .domain.models import PolicyDefinition


def _policy_directory():
    return files("iroe").joinpath("policies")


def list_policy_templates() -> list[dict[str, str]]:
    templates: list[dict[str, str]] = []
    for resource in sorted(_policy_directory().iterdir(), key=lambda item: item.name):
        if not resource.name.endswith(".json"):
            continue
        definition = PolicyDefinition.model_validate_json(resource.read_text(encoding="utf-8"))
        templates.append(
            {
                "programme_code": definition.programme_code,
                "policy_version": definition.policy_version,
                "programme_name_ar": definition.programme_name_ar,
                "programme_name_en": definition.programme_name_en,
                "transcription_status": definition.source.transcription_status.value,
            }
        )
    return templates


def get_policy_template(programme_code: str) -> PolicyDefinition:
    for resource in _policy_directory().iterdir():
        if not resource.name.endswith(".json"):
            continue
        raw = json.loads(resource.read_text(encoding="utf-8"))
        if raw.get("programme_code") == programme_code:
            return PolicyDefinition.model_validate(raw)
    raise KeyError(programme_code)

