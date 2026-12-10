import json
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings


@lru_cache
def definition():
    return json.loads((Path(get_settings().knowledge_root) / "frameworks" /
                       "legacy_definition_pspf_2026.json").read_text(encoding="utf-8"))


def classify(values, conflicts=(), evidence=None):
    evidence = evidence or {}
    groups = definition()["categories"]
    criteria = {
        key: {
            "value": {True: "true", False: "false", None: "unknown"}[values.get(key)],
            "description": description,
            "evidence_ids": evidence.get(key, []),
            "conflict": key in conflicts,
        }
        for group in groups.values()
        for key, description in group.items()
    }
    missing = [key for key, item in criteria.items() if item["value"] == "unknown"]
    category_results = []
    for group in groups.values():
        observed = [values.get(key) for key in group]
        category_results.append(True if True in observed else None if None in observed else False)
    if conflicts:
        state = "conflicting_evidence"
    elif False in category_results:
        state = "not_legacy"
    elif all(category_results):
        state = "confirmed_legacy"
    elif True in category_results:
        state = "potential_legacy"
    else:
        state = "insufficient_information"
    return state, criteria, missing
