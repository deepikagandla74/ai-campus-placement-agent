"""
Insufficient Information Indicator (utils/insufficient_info_guard.py)
=====================================================================
Checks whether resume or job description inputs contain enough detail to
support each analysis section, flagging sections that need more information
instead of filling them with generic advice (#1310).
"""

from typing import Any, Dict, List


def evaluate_section_sufficiency(
    resume_text: str,
    job_description: str,
    min_resume_words: int = 30,
    min_jd_words: int = 20,
) -> Dict[str, Any]:
    resume_words = len((resume_text or "").split())
    jd_words = len((job_description or "").split())

    sections: List[Dict[str, Any]] = []

    if resume_words < min_resume_words:
        sections.append({
            "section": "resume_strengths",
            "status": "needs_more_info",
            "message": "Not enough resume detail was provided to evaluate strengths accurately. Please upload a fuller resume.",
        })
    else:
        sections.append({
            "section": "resume_strengths",
            "status": "supported",
            "message": "Supported by uploaded resume content.",
        })

    if jd_words < min_jd_words or resume_words < min_resume_words:
        sections.append({
            "section": "skill_gap_match",
            "status": "needs_more_info",
            "message": "More job description or resume detail is needed to compute an accurate skill-gap match.",
        })
    else:
        sections.append({
            "section": "skill_gap_match",
            "status": "supported",
            "message": "Supported by resume and job description comparison.",
        })

    return {
        "success": True,
        "sections": sections,
        "has_insufficient_sections": any(s["status"] == "needs_more_info" for s in sections),
    }
