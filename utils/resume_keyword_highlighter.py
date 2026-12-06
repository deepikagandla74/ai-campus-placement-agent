"""
Resume Keyword Highlighter & Job Match Optimization Service (#430)

Extracts top keywords from the job description (reusing JobMatchAgent output),
escapes extracted resume text to prevent XSS, highlights matched keywords
using whole-word, case-insensitive boundary matching, and provides a separate
structured breakdown of missing keywords mapped to suggested resume sections
(skills, projects, experience).
"""

import os
import re
import html
import logging
from typing import Dict, List, Tuple, Any, Optional, Iterable

import config

try:
    from utils.ats_score_service import ACTION_VERBS, COMMON_TECH_SKILLS
except Exception:
    ACTION_VERBS = {
        "accelerated", "accomplished", "achieved", "analyzed", "architected", "automated",
        "built", "collaborated", "constructed", "created", "debugged", "decreased",
        "delivered", "deployed", "designed", "developed", "engineered", "enhanced",
        "established", "executed", "expanded", "founded", "generated", "implemented",
        "improved", "increased", "initiated", "integrated", "launched", "led",
        "maintained", "managed", "mentored", "migrated", "optimized", "orchestrated",
        "performed", "pioneered", "planned", "produced", "programmed", "reduced",
        "refactored", "redesigned", "resolved", "scaled", "spearheaded", "streamlined",
        "tested", "trained", "transformed", "upgraded", "utilized",
    }
    COMMON_TECH_SKILLS = {
        "python", "java", "c++", "c#", "javascript", "typescript", "go", "rust", "sql",
        "html", "css", "react", "angular", "vue", "node.js", "express", "django",
        "flask", "fastapi", "spring", "docker", "kubernetes", "aws", "gcp", "azure",
        "git", "linux", "postgresql", "mysql", "mongodb", "redis", "graphql", "ci/cd",
    }

logger = logging.getLogger(__name__)

# Section mapping taxonomy for missing keywords (#430)
EXPERIENCE_KEYWORDS = {
    "agile", "scrum", "kanban", "sprint", "jira", "leadership", "cross-functional",
    "collaboration", "collaborative", "mentoring", "stakeholder", "stakeholders",
    "communication", "client", "clients", "production", "on-call", "oncall",
    "site reliability", "code review", "code reviews", "ci/cd", "cicd", "devops",
    "incident", "incidents", "testing", "unit testing", "qa", "quality assurance",
    "sdlc", "waterfall", "team management", "project management", "release management"
}

PROJECTS_KEYWORDS = {
    "system design", "distributed systems", "distributed", "microservices", "microservice",
    "rest api", "rest apis", "restful", "restful api", "graphql", "websocket", "websockets",
    "full stack", "full-stack", "pipeline", "pipelines", "etl", "machine learning",
    "deep learning", "nlp", "computer vision", "cloud architecture", "event-driven",
    "message queue", "message broker", "kafka", "rabbitmq", "redis", "docker",
    "kubernetes", "aws", "gcp", "azure", "oauth", "jwt", "serverless", "mvc",
    "backend architecture", "frontend architecture", "scalable", "scalability",
    "database design", "nosql", "sharding", "caching", "data streaming"
}


def suggest_section_for_keyword(keyword: str) -> str:
    """
    Suggests the optimal resume section (skills, projects, experience)
    where a missing keyword or skill should be incorporated.

    Returns one of: 'skills', 'projects', 'experience'.
    """
    if not keyword or not isinstance(keyword, str):
        return "skills"

    clean_kw = keyword.strip().lower()

    # Check exact match or substring in experience keywords
    for exp_kw in EXPERIENCE_KEYWORDS:
        if clean_kw == exp_kw or exp_kw in clean_kw:
            return "experience"

    # Check exact match or substring in project keywords
    for proj_kw in PROJECTS_KEYWORDS:
        if clean_kw == proj_kw or proj_kw in clean_kw:
            return "projects"

    # Default to technical skills section for languages, tools, databases, frameworks
    return "skills"


def get_section_metadata(section: str) -> Dict[str, str]:
    """Returns user-facing label, badge styling, and actionable recommendation for a section."""
    section_normalized = (section or "skills").strip().lower()
    if section_normalized == "projects":
        return {
            "section": "projects",
            "label": "Projects",
            "badge_class": "bg-info-subtle text-info border border-info-subtle",
            "icon": "fa-diagram-project",
            "tip": "Demonstrate this keyword in a portfolio project bullet with quantifiable impact."
        }
    elif section_normalized == "experience":
        return {
            "section": "experience",
            "label": "Experience",
            "badge_class": "bg-success-subtle text-success border border-success-subtle",
            "icon": "fa-briefcase",
            "tip": "Incorporate into internship or work experience bullet points describing team workflows."
        }
    else:
        return {
            "section": "skills",
            "label": "Skills",
            "badge_class": "bg-primary-subtle text-primary border border-primary-subtle",
            "icon": "fa-code",
            "tip": "List directly in your Technical Skills section under Languages, Tools, or Frameworks."
        }


def extract_keywords_from_analysis(analysis_record: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """
    Extracts matched and missing keywords from JobMatchAgent output
    within the placement analysis record.

    Returns:
        Tuple of (matched_keywords, missing_keywords).
    """
    if not analysis_record or not isinstance(analysis_record, dict):
        return [], []

    results = analysis_record.get("results") or {}
    job_match = results.get("job_match") or results.get("job_compatibility") or {}

    raw_matched = job_match.get("matched_skills") or job_match.get("matching_skills") or []
    if isinstance(raw_matched, str):
        raw_matched = [s.strip() for s in raw_matched.split(",") if s.strip()]
    elif not isinstance(raw_matched, list):
        raw_matched = []

    raw_missing = job_match.get("missing_skills") or []
    if not raw_missing and results.get("skill_gap"):
        for gap in results["skill_gap"]:
            if isinstance(gap, dict):
                skill_name = gap.get("missing_skill") or gap.get("skill")
                if skill_name:
                    raw_missing.append(skill_name)
            elif isinstance(gap, str) and gap.strip():
                raw_missing.append(gap.strip())

    if isinstance(raw_missing, str):
        raw_missing = [s.strip() for s in raw_missing.split(",") if s.strip()]
    elif not isinstance(raw_missing, list):
        raw_missing = []

    # Clean and deduplicate case-insensitively
    clean_matched: List[str] = []
    seen_matched = set()
    for item in raw_matched:
        s = str(item).strip()
        if s and s.lower() not in seen_matched:
            clean_matched.append(s)
            seen_matched.add(s.lower())

    clean_missing: List[str] = []
    seen_missing = set()
    for item in raw_missing:
        s = str(item).strip()
        if s and s.lower() not in seen_missing and s.lower() not in seen_matched:
            clean_missing.append(s)
            seen_missing.add(s.lower())

    return clean_matched, clean_missing


def highlight_resume_keywords(
    resume_text: str,
    matched_keywords: Optional[List[str]]
) -> str:
    """
    Escapes resume text to neutralize HTML / script injection,
    and highlights matched keywords using case-insensitive, whole-word matching.

    Partial matches (e.g., 'Java' inside 'JavaScript') are NOT highlighted.
    Empty keyword cases safely return the escaped text.

    Args:
        resume_text: Raw extracted resume text string.
        matched_keywords: List of keywords to highlight.

    Returns:
        HTML string with safe text and <mark class="resume-keyword-matched"> tags.
    """
    if not resume_text:
        return ""

    escaped_text = html.escape(resume_text)

    if not matched_keywords:
        return escaped_text

    # Filter out empty or whitespace-only keywords
    clean_kws = [str(k).strip() for k in matched_keywords if k and str(k).strip()]
    if not clean_kws:
        return escaped_text

    # Deduplicate case-insensitively and sort descending by length to match longer phrases first
    seen = set()
    unique_kws: List[str] = []
    for k in sorted(clean_kws, key=lambda x: len(x), reverse=True):
        if k.lower() not in seen:
            seen.add(k.lower())
            unique_kws.append(k)

    patterns = []
    for k in unique_kws:
        # Escape the keyword for both HTML (to match escaped text) and regex
        esc_k = re.escape(html.escape(k))
        # Support flexible whitespace within multi-word keywords (e.g. 'REST   API')
        esc_k = re.sub(r"\\\s+", r"\\s+", esc_k)

        # Whole-word boundaries that work for words and symbol-ending tokens (e.g. 'C++', 'Node.js')
        lead = r"(?<![a-zA-Z0-9_])"
        trail = r"(?![a-zA-Z0-9_])"
        patterns.append(f"{lead}{esc_k}{trail}")

    if not patterns:
        return escaped_text

    combined_regex = re.compile("|".join(patterns), re.IGNORECASE)

    def _replace_match(match: re.Match) -> str:
        matched_content = match.group(0)
        return f'<mark class="resume-keyword-matched">{matched_content}</mark>'

    return combined_regex.sub(_replace_match, escaped_text)


_NUMBER_METRIC_PATTERN = re.compile(
    r"(?<![a-zA-Z0-9_])"
    r"(?:[$₹€£]\s*\d+(?:[.,]\d+)*(?:[kmbKMB]\+?)?|"
    r"\d+(?:[.,]\d+)*(?:\s*%|\+|x\b|[kmbKMB]\b|ms\b|s\b|hrs?\b|yrs?\b)?)"
    r"(?![a-zA-Z0-9_])"
)


def _compile_word_list_regex(words: Iterable[str]) -> Optional[re.Pattern]:
    """Compile a case-insensitive whole-token regex sorted longest-first."""
    seen = set()
    unique: List[str] = []
    for raw in words:
        w = str(raw).strip()
        if w and w.lower() not in seen:
            seen.add(w.lower())
            unique.append(w)
    if not unique:
        return None
    unique.sort(key=len, reverse=True)
    patterns = []
    for w in unique:
        esc = re.sub(r"\\\s+", r"\\s+", re.escape(w))
        patterns.append(rf"(?<![a-zA-Z0-9_]){esc}(?![a-zA-Z0-9_])")
    return re.compile("|".join(patterns), re.IGNORECASE)


_ACTION_VERB_PATTERN = _compile_word_list_regex(ACTION_VERBS)


def highlight_resume_annotated(
    resume_text: str,
    matched_skills: Optional[List[str]] = None,
    extra_skills: Optional[Iterable[str]] = None,
    action_verbs: Optional[Iterable[str]] = None,
) -> Tuple[str, Dict[str, int]]:
    """
    Escapes resume text and highlights detected skills, numbers/metrics,
    and action verbs in a single non-overlapping pass without altering text.

    Returns:
        Tuple of (escaped HTML with <mark> highlights, category counts dict).
    """
    counts = {"skill": 0, "number": 0, "verb": 0}
    if not resume_text:
        return "", counts

    # Candidate spans: (priority, -(end-start), start, end, category)
    candidates: List[Tuple[int, int, int, int, str]] = []

    skill_terms: List[str] = []
    if matched_skills:
        skill_terms.extend(str(s).strip() for s in matched_skills if s and str(s).strip())
    if extra_skills:
        skill_terms.extend(str(s).strip() for s in extra_skills if s and str(s).strip())

    skill_regex = _compile_word_list_regex(skill_terms)
    if skill_regex is not None:
        for m in skill_regex.finditer(resume_text):
            s, e = m.span()
            if s < e:
                candidates.append((0, -(e - s), s, e, "skill"))

    for m in _NUMBER_METRIC_PATTERN.finditer(resume_text):
        s, e = m.span()
        if s < e:
            candidates.append((1, -(e - s), s, e, "number"))

    verb_regex = (
        _compile_word_list_regex(action_verbs)
        if action_verbs is not None
        else _ACTION_VERB_PATTERN
    )
    if verb_regex is not None:
        for m in verb_regex.finditer(resume_text):
            s, e = m.span()
            if s < e:
                candidates.append((2, -(e - s), s, e, "verb"))

    if not candidates:
        return html.escape(resume_text), counts

    # Greedily select non-overlapping spans by (priority, longest length, earliest start)
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    accepted: List[Tuple[int, int, str]] = []
    occupied: List[Tuple[int, int]] = []

    for _, _, s, e, cat in candidates:
        overlaps = any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied)
        if not overlaps:
            occupied.append((s, e))
            accepted.append((s, e, cat))
            counts[cat] += 1

    accepted.sort(key=lambda item: item[0])

    parts: List[str] = []
    cursor = 0
    for s, e, cat in accepted:
        if s > cursor:
            parts.append(html.escape(resume_text[cursor:s]))
        segment = html.escape(resume_text[s:e])
        if cat == "skill":
            parts.append(f'<mark class="resume-keyword-matched">{segment}</mark>')
        elif cat == "number":
            parts.append(
                f'<mark class="resume-highlight-number" data-highlight-type="number">{segment}</mark>'
            )
        else:
            parts.append(
                f'<mark class="resume-highlight-verb" data-highlight-type="verb">{segment}</mark>'
            )
        cursor = e

    if cursor < len(resume_text):
        parts.append(html.escape(resume_text[cursor:]))

    return "".join(parts), counts


def get_analysis_resume_text(analysis_record: Dict[str, Any]) -> str:
    """
    Retrieves the extracted resume text for an analysis record.
    Checks:
    1. analysis_record.get('resume_text')
    2. analysis_record['results'].get('extracted_resume_text')
    3. Stored resume files in config.UPLOAD_FOLDER
    4. Synthetic sample resume text for demo analyses
    5. Fallback reconstruction from analysis summary and strengths
    """
    if not analysis_record or not isinstance(analysis_record, dict):
        return ""

    # 1. Direct record property
    direct_text = analysis_record.get("resume_text")
    if direct_text and isinstance(direct_text, str) and direct_text.strip():
        return direct_text.strip()

    # 2. Inside results dictionary
    results = analysis_record.get("results") or {}
    if isinstance(results, dict):
        extracted_in_res = results.get("extracted_resume_text") or results.get("resume_text")
        if extracted_in_res and isinstance(extracted_in_res, str) and extracted_in_res.strip():
            return extracted_in_res.strip()

    analysis_id = analysis_record.get("id") or analysis_record.get("analysis_id") or ""

    # 3. Demo mode detection
    is_demo = bool(
        analysis_record.get("is_demo")
        or analysis_id in ("demo-sample-analysis", "demo_sample_analysis", "demo")
        or analysis_record.get("student_id") == "demo_visitor"
    )
    if is_demo:
        try:
            from utils.demo_mode import SYNTHETIC_SAMPLE_RESUME_TEXT
            return SYNTHETIC_SAMPLE_RESUME_TEXT.strip()
        except ImportError:
            pass

    # 4. Check upload folder on disk
    if analysis_id and os.path.exists(config.UPLOAD_FOLDER):
        for candidate_ext in ("_resume.txt", ".txt", ".pdf", ".docx"):
            candidate_path = os.path.join(config.UPLOAD_FOLDER, f"{analysis_id}{candidate_ext}")
            if os.path.exists(candidate_path):
                try:
                    from utils.pdf_reader import extract_text_from_file
                    text = extract_text_from_file(candidate_path)
                    if text and text.strip():
                        return text.strip()
                except Exception as e:
                    logger.warning(f"Could not read upload file {candidate_path}: {e}")

        # Check for files starting with analysis_id
        try:
            for fname in os.listdir(config.UPLOAD_FOLDER):
                if fname.startswith(f"{analysis_id}_") or fname.startswith(f"{analysis_id}."):
                    candidate_path = os.path.join(config.UPLOAD_FOLDER, fname)
                    try:
                        from utils.pdf_reader import extract_text_from_file
                        text = extract_text_from_file(candidate_path)
                        if text and text.strip():
                            return text.strip()
                    except Exception as e:
                        logger.warning(f"Could not read file {candidate_path}: {e}")
        except Exception as dir_err:
            logger.warning(f"Error scanning upload directory: {dir_err}")

    # 5. Check resume_filename in upload folder
    filename = analysis_record.get("resume_filename", "")
    if filename and os.path.exists(config.UPLOAD_FOLDER):
        direct_file_path = os.path.join(config.UPLOAD_FOLDER, filename)
        if os.path.exists(direct_file_path):
            try:
                from utils.pdf_reader import extract_text_from_file
                text = extract_text_from_file(direct_file_path)
                if text and text.strip():
                    return text.strip()
            except Exception as e:
                logger.warning(f"Could not read resume file {direct_file_path}: {e}")

    # 6. Fallback: Reconstruct resume text representation from analysis results
    resume_analysis = results.get("resume_analysis") or {}
    strengths = resume_analysis.get("strengths") or []
    summary = resume_analysis.get("summary") or ""
    company_name = analysis_record.get("company_name", "Target Company")
    if summary or strengths:
        return f"Professional Summary: {summary}\n\nKey Strengths & Competencies:\n- " + "\n- ".join(strengths)
    else:
        return f"Candidate placement profile evaluated for {company_name}."


def prepare_keyword_highlight_data(analysis_record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Prepares complete keyword matching and highlighting payload for the dashboard.
    Extracts resume text, highlights matched keywords safely, and maps missing
    keywords to their recommended resume sections.
    """
    raw_text = get_analysis_resume_text(analysis_record)
    matched_kws, missing_kws = extract_keywords_from_analysis(analysis_record)

    results = (analysis_record or {}).get("results") or {}
    resume_analysis = results.get("resume_analysis") or {}
    detected_resume_skills = resume_analysis.get("skills") or []
    if isinstance(detected_resume_skills, str):
        detected_resume_skills = [s.strip() for s in detected_resume_skills.split(",") if s.strip()]
    elif not isinstance(detected_resume_skills, list):
        detected_resume_skills = []

    extra_skills = list(COMMON_TECH_SKILLS) + [str(s).strip() for s in detected_resume_skills if s]
    highlighted_html, highlight_counts = highlight_resume_annotated(
        raw_text,
        matched_skills=matched_kws,
        extra_skills=extra_skills,
    )
    plain_escaped_html = html.escape(raw_text)

    missing_with_sections = []
    for kw in missing_kws:
        suggested_sec = suggest_section_for_keyword(kw)
        sec_meta = get_section_metadata(suggested_sec)
        missing_with_sections.append({
            "keyword": kw,
            "suggested_section": suggested_sec,
            "section_label": sec_meta["label"],
            "badge_class": sec_meta["badge_class"],
            "icon": sec_meta["icon"],
            "tip": sec_meta["tip"],
        })

    # Group missing keywords by suggested section for structured tabs or display
    grouped_missing: Dict[str, List[Dict[str, Any]]] = {
        "skills": [],
        "projects": [],
        "experience": []
    }
    for item in missing_with_sections:
        sec = item["suggested_section"]
        if sec in grouped_missing:
            grouped_missing[sec].append(item)
        else:
            grouped_missing["skills"].append(item)

    return {
        "has_resume_text": bool(raw_text.strip()),
        "raw_resume_text": raw_text,
        "highlighted_resume_html": highlighted_html,
        "plain_escaped_resume_html": plain_escaped_html,
        "matched_keywords": matched_kws,
        "missing_keywords": missing_kws,
        "missing_keywords_with_sections": missing_with_sections,
        "grouped_missing": grouped_missing,
        "matched_count": len(matched_kws),
        "missing_count": len(missing_kws),
        "total_keywords": len(matched_kws) + len(missing_kws),
        "highlight_counts": highlight_counts,
    }
