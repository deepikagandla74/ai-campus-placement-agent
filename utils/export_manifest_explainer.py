"""
Data Export Field Explainer (utils/export_manifest_explainer.py)
================================================================
Provides clear, student-facing explanations of which fields are included and
which are excluded for each data export type before downloading (#1292).
"""

from typing import Any, Dict, List

EXPORT_MANIFESTS: Dict[str, Dict[str, Any]] = {
    "full_account_zip": {
        "title": "Full Personal Data Archive (ZIP)",
        "included_fields": [
            "Profile details (name, graduation year, branch, target role)",
            "Saved job applications and stage history",
            "Resume analysis scores and recommendations",
            "Mock interview transcripts and feedback",
        ],
        "excluded_fields": [
            "Account password hashes and security tokens",
            "Server-side rate-limit logs and internal diagnostics",
            "Other students' data or anonymized batch aggregates",
        ],
    },
    "applications_csv": {
        "title": "Job Applications Spreadsheet (CSV)",
        "included_fields": ["Company name", "Role title", "Stage", "Deadline", "Notes"],
        "excluded_fields": ["Uploaded resume files", "Mock interview audio/transcripts", "Account credentials"],
    },
    "analysis_report_md": {
        "title": "Analysis Report (Markdown)",
        "included_fields": ["ATS score", "Matched & missing skills", "Actionable recommendations"],
        "excluded_fields": ["Raw uploaded PDF/DOCX binary", "Email address and phone number"],
    },
}


def get_export_field_explanation(export_type: str) -> Dict[str, Any]:
    key = (export_type or "").strip().lower()
    manifest = EXPORT_MANIFESTS.get(key)
    if not manifest:
        return {
            "success": False,
            "error": f"Unknown export type '{export_type}'.",
            "available_types": list(EXPORT_MANIFESTS.keys()),
        }
    return {
        "success": True,
        "export_type": key,
        "title": manifest["title"],
        "included_fields": manifest["included_fields"],
        "excluded_fields": manifest["excluded_fields"],
    }
