"""Multi-job-description skill extraction, alias merging, and frequency ranking."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union


MIN_JD_CHARS = 40
MIN_JD_WORDS = 8
MIN_POSTINGS = 2
MAX_POSTINGS = 10

CANONICAL_ALIAS_MAP: Dict[str, Tuple[str, ...]] = {
    "JavaScript": ("JavaScript", "JS", "ECMAScript"),
    "TypeScript": ("TypeScript", "TS"),
    "Python": ("Python", "Py"),
    "Java": ("Java",),
    "C++": ("C++",),
    "C#": ("C#",),
    "Go": ("Go", "Golang"),
    "Node.js": ("Node.js", "NodeJS", "Node js"),
    "React": ("React", "React.js", "ReactJS"),
    "Next.js": ("Next.js", "NextJS", "Next js"),
    "Angular": ("Angular", "AngularJS"),
    "Vue.js": ("Vue.js", "Vue", "VueJS"),
    "Flask": ("Flask",),
    "Django": ("Django",),
    "FastAPI": ("FastAPI",),
    "Spring Boot": ("Spring Boot",),
    "SQL": ("SQL",),
    "PostgreSQL": ("PostgreSQL", "Postgres", "psql"),
    "MySQL": ("MySQL",),
    "MongoDB": ("MongoDB", "Mongo"),
    "Redis": ("Redis",),
    "Docker": ("Docker",),
    "Kubernetes": ("Kubernetes", "K8s"),
    "AWS": ("AWS", "Amazon Web Services"),
    "GCP": ("GCP", "Google Cloud", "Google Cloud Platform"),
    "Azure": ("Azure",),
    "Git": ("Git",),
    "GitHub": ("GitHub",),
    "CI/CD": ("CI/CD", "CICD", "Continuous Integration"),
    "Linux": ("Linux",),
    "REST APIs": ("REST APIs", "REST API", "RESTful API", "RESTful APIs"),
    "GraphQL": ("GraphQL",),
    "System Design": ("System Design",),
    "Data Structures": ("Data Structures", "DSA"),
    "Algorithms": ("Algorithms",),
    "Machine Learning": ("Machine Learning", "ML"),
    "PyTorch": ("PyTorch",),
    "TensorFlow": ("TensorFlow",),
    "Tailwind CSS": ("Tailwind CSS", "TailwindCSS"),
}


def _build_alias_lookup() -> Dict[str, Tuple[str, ...]]:
    """Merge local canonical aliases with data/skill_aliases.json when available."""
    merged: Dict[str, List[str]] = {k: list(v) for k, v in CANONICAL_ALIAS_MAP.items()}
    try:
        from utils.skill_alias_service import _load_aliases_data

        raw = _load_aliases_data()
        aliases_dict = raw.get("aliases") or {}
        for canonical, alias_list in aliases_dict.items():
            if not isinstance(alias_list, list):
                continue
            target = merged.setdefault(canonical, [canonical])
            seen = {t.lower() for t in target}
            if canonical.lower() not in seen:
                target.append(canonical)
                seen.add(canonical.lower())
            for al in alias_list:
                s = str(al).strip()
                if s and s.lower() not in seen:
                    target.append(s)
                    seen.add(s.lower())
    except Exception:
        pass
    return {k: tuple(v) for k, v in merged.items()}


def _compile_skill_regex(aliases: Tuple[str, ...]) -> re.Pattern[str]:
    parts: List[str] = []
    for alias in aliases:
        low = alias.lower()
        if low == "c++":
            parts.append(r"(?:^|[\s,;/()\[\]])C\+\+(?:$|[\s,;/()\[\].])")
        elif low == "c#":
            parts.append(r"(?:^|[\s,;/()\[\]])C\#(?:$|[\s,;/()\[\].])")
        else:
            parts.append(r"\b" + re.escape(alias) + r"\b")
    return re.compile("(?:" + "|".join(parts) + ")", re.IGNORECASE)


def extract_canonical_requirements(text: str) -> Set[str]:
    """Extract canonical skill/requirement names from ``text``, merging aliases."""
    if not text or not text.strip():
        return set()
    lookup = _compile_all_patterns()
    found: Set[str] = set()
    for canonical, rx in lookup:
        if rx.search(text):
            found.add(canonical)
    return found


_COMPILED_PATTERNS: Optional[List[Tuple[str, re.Pattern[str]]]] = None


def _compile_all_patterns() -> List[Tuple[str, re.Pattern[str]]]:
    global _COMPILED_PATTERNS
    if _COMPILED_PATTERNS is None:
        alias_map = _build_alias_lookup()
        _COMPILED_PATTERNS = [
            (canonical, _compile_skill_regex(aliases))
            for canonical, aliases in alias_map.items()
        ]
    return _COMPILED_PATTERNS


def analyze_multiple_job_descriptions(
    job_descriptions: Sequence[Union[str, Dict[str, Any]]],
    resume_text: str = "",
) -> Dict[str, Any]:
    """
    Analyze 2 to 10 job descriptions, merge skill aliases (e.g. JS & JavaScript),
    rank requirements by posting frequency, detect short/duplicate descriptions,
    and highlight frequent requirements missing from ``resume_text``.
    """
    if not isinstance(job_descriptions, (list, tuple)):
        return {"success": False, "error": "job_descriptions must be a list."}

    total = len(job_descriptions)
    if total < MIN_POSTINGS:
        return {
            "success": False,
            "error": f"Please provide at least {MIN_POSTINGS} job descriptions to compare.",
        }
    if total > MAX_POSTINGS:
        return {
            "success": False,
            "error": f"Please provide at most {MAX_POSTINGS} job descriptions at once.",
        }

    normalized_postings: List[Dict[str, str]] = []
    short_postings: List[Dict[str, Any]] = []
    duplicate_postings: List[Dict[str, Any]] = []
    warnings: List[str] = []
    seen_texts: Dict[str, str] = {}

    for idx, raw_item in enumerate(job_descriptions, start=1):
        if isinstance(raw_item, dict):
            label = str(raw_item.get("label") or "").strip() or f"Posting {idx}"
            text = str(raw_item.get("text") or "").strip()
        else:
            label = f"Posting {idx}"
            text = str(raw_item or "").strip()

        words = [w for w in re.split(r"\s+", text) if w]
        if len(text) < MIN_JD_CHARS or len(words) < MIN_JD_WORDS:
            short_postings.append({"index": idx, "label": label, "char_count": len(text), "word_count": len(words)})
            warnings.append(f"{label} is very short ({len(words)} words) and may yield incomplete requirements.")

        norm_key = re.sub(r"\s+", " ", text.lower())
        if norm_key and norm_key in seen_texts:
            first_label = seen_texts[norm_key]
            duplicate_postings.append({"index": idx, "label": label, "duplicate_of": first_label})
            warnings.append(f"{label} appears to be a duplicate of {first_label}.")
        elif norm_key:
            seen_texts[norm_key] = label

        normalized_postings.append({"label": label, "text": text})

    resume_skills = extract_canonical_requirements(resume_text)
    skill_postings: Dict[str, List[str]] = {}

    for posting in normalized_postings:
        extracted = extract_canonical_requirements(posting["text"])
        for skill in extracted:
            skill_postings.setdefault(skill, []).append(posting["label"])

    frequent_threshold = max(2, (total + 1) // 2)
    ranked_requirements: List[Dict[str, Any]] = []
    frequent_missing: List[Dict[str, Any]] = []

    for skill, labels in skill_postings.items():
        count = len(labels)
        covered = skill in resume_skills
        is_freq_gap = (not covered) and (count >= frequent_threshold)
        entry = {
            "skill": skill,
            "mention_count": count,
            "total_postings": total,
            "mention_percentage": round((count / total) * 100, 1),
            "postings": labels,
            "covered_in_resume": covered,
            "is_frequent_gap": is_freq_gap,
        }
        ranked_requirements.append(entry)
        if is_freq_gap:
            frequent_missing.append(entry)

    ranked_requirements.sort(key=lambda r: (-r["mention_count"], r["skill"].lower()))
    frequent_missing.sort(key=lambda r: (-r["mention_count"], r["skill"].lower()))

    return {
        "success": True,
        "total_postings": total,
        "ranked_requirements": ranked_requirements,
        "frequent_missing": frequent_missing,
        "resume_skills": sorted(resume_skills),
        "short_postings": short_postings,
        "duplicate_postings": duplicate_postings,
        "warnings": warnings,
    }
