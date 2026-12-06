"""
API Breaking-Change Checker (scripts/check_api_breaking_changes.py)
===================================================================
Compares two API schema snapshots (e.g., main branch vs current release)
and flags removed endpoints, removed response fields, or type changes (#1279).
"""

from typing import Any, Dict, List


def compare_api_schemas(
    baseline_schema: Dict[str, Dict[str, str]],
    current_schema: Dict[str, Dict[str, str]],
) -> Dict[str, Any]:
    """
    Compares endpoint -> {field_name: field_type} mappings.
    """
    breaking_changes: List[Dict[str, str]] = []

    for endpoint, baseline_fields in baseline_schema.items():
        if endpoint not in current_schema:
            breaking_changes.append({
                "type": "removed_endpoint",
                "endpoint": endpoint,
                "detail": f"Endpoint '{endpoint}' was removed.",
            })
            continue

        current_fields = current_schema[endpoint]
        for field, expected_type in baseline_fields.items():
            if field not in current_fields:
                breaking_changes.append({
                    "type": "removed_field",
                    "endpoint": endpoint,
                    "field": field,
                    "detail": f"Field '{field}' was removed from '{endpoint}'.",
                })
            elif current_fields[field] != expected_type:
                breaking_changes.append({
                    "type": "changed_field_type",
                    "endpoint": endpoint,
                    "field": field,
                    "detail": (
                        f"Field '{field}' in '{endpoint}' changed type from "
                        f"'{expected_type}' to '{current_fields[field]}'."
                    ),
                })

    return {
        "has_breaking_changes": len(breaking_changes) > 0,
        "breaking_changes": breaking_changes,
        "total_breaking": len(breaking_changes),
    }
