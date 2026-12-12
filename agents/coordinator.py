import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable

import prompts
import config
from utils.analysis_cache import get_cached_analysis, set_cached_analysis
from utils.gemini import generate_structured_json
from utils.logger import bind_log_context, get_logger
from utils.logger_config import get_current_request_id, register_sensitive_text
from utils.gemini import (
    generate_json_response,
    stream_json_response_sections,
    create_safe_fallback_analysis_payload,
    AIResponseFormatError,
    scrub_api_key,
)
from agents.coordinator_schema import (
    validate_coordinator_payload,
    validate_coordinator_payload_with_errors,
)
from utils.prompt_security import (
    sanitize_untrusted_text,
    encapsulate_untrusted_input,
    detect_prompt_injection,
    strip_prompt_injection,
    build_secure_system_instruction,
    validate_ai_response_safety,
    validate_output_against_schema,
)

# Import specialized agents
from agents.resume_agent import ResumeAgent
from agents.job_match_agent import JobMatchAgent
from agents.skill_gap_agent import SkillGapAgent
from agents.roadmap_agent import RoadmapAgent
from agents.interview_agent import InterviewAgent
from analyzers.pipeline import AnalyzerPipeline
from analyzers.registry import AnalyzerRegistry
from utils.pdf_reader import standardize_resume_sections, format_standardized_resume
from utils.skill_evidence_mapper import map_skill_evidence

logger = logging.getLogger(__name__)

# Fallback or placeholder skill values to exclude from conflict validation
GENERIC_FALLBACK_SKILLS = frozenset({
    "general technical concepts"
})

class CoordinatorAgent:
    """
    Orchestrates the single-call multi-agent placement analysis pipeline with
    context-bound structured logging and zero resume-text logging.
    """
    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or getattr(Config, "GEMINI_MODEL", "gemini-2.5-flash")

    def _build_coordinator_prompt(
        self,
        resume_text: str,
        selected_options: Dict[str, Any],
    ) -> str:
        company_name = selected_options.get("company_name") or "General Tech Company"
        target_role = selected_options.get("target_role") or "Software Development Engineer"
        job_description = selected_options.get("job_description") or "Not provided"
        prompt_version = getattr(Config, "PROMPT_VERSION", "2026.12.1")

        return f"""
[PromptVersion: {prompt_version}]
You are the CoordinatorAgent for the AI Campus Placement Agent.
Analyze the candidate's resume against the target role and company, and return a single structured JSON response.

Target Company: {company_name}
Target Role: {target_role}
Job Description:
{job_description[:4000]}

Candidate Resume Text:
{resume_text[:8000]}
""".strip()
    def run(
        self,
        user_id: str,
        resume_text: str,
        selected_options: Optional[Dict[str, Any]] = None,
        bypass_cache: bool = False,
        analysis_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Executes the multi-agent evaluation:
        1. Checks user-isolated cache unless `bypass_cache=True`.
        2. On cache miss or regeneration, invokes Gemini and stores the fresh result
           tagged with the active `Config.PROMPT_VERSION` and TTL expiry.
        """
        options = dict(selected_options or {})
        register_sensitive_text(resume_text)
        register_sensitive_text(options.get("job_description"))
        bind_log_context(
            request_id=get_current_request_id(),
            session_id=str(user_id or "-"),
            analysis_id=str(analysis_id or "-"),
        )

        if not bypass_cache:
            cached_result = get_cached_analysis(
                user_id=user_id,
                extracted_text=resume_text,
                selected_options=options,
            )
            if cached_result is not None:
                logger.info("Analysis cache HIT for user_id=%s", user_id)
                return cached_result

        logger.info(
            "Analysis cache %s for user_id=%s — executing Gemini request",
            "BYPASSED (Regenerate)" if bypass_cache else "MISS",
            user_id,
        )

        prompt = self._build_coordinator_prompt(resume_text=resume_text, selected_options=options)
        raw_result = generate_structured_json(prompt=prompt, model=self.model_name)

        if not isinstance(raw_result, dict):
            raise ValueError("CoordinatorAgent received non-dictionary response from Gemini.")

        stored_result = set_cached_analysis(
            user_id=user_id,
            extracted_text=resume_text,
            selected_options=options,
            result_payload=raw_result,
        )
        return stored_result        

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or getattr(Config, "GEMINI_MODEL", "gemini-2.5-flash")

    def _build_coordinator_prompt(
        self,
        resume_text: str,
        job_description: str = "",
        company_name: str = "General",
        on_progress: Optional[Any] = None,
        response_language: str = "en",
    ) -> Dict[str, Any]:
        """
        Runs the placement preparation analysis workflow using a single Gemini model call.
        Optionally emits progress milestones via on_progress callback if supplied.
        """
        register_sensitive_text(resume_text)
        register_sensitive_text(job_description)
        bind_log_context(request_id=get_current_request_id())
        logger.info(f"CoordinatorAgent: Starting analysis cycle for company target: '{company_name}'")
        if on_progress:
            on_progress("step2", "ResumeAgent", "Evaluating resume formatting, bullet points, and ATS compatibility...", 30)

        # Redact personal contact details from resume and JD before constructing AI model prompt (#295, #500)
        if getattr(config, "ENABLE_PII_REDACTION", True):
            from utils.pii_redactor import redact_pii
            redacted_resume = redact_pii(resume_text)
            redacted_jd = redact_pii(job_description)
            logger.info("CoordinatorAgent: Personal contact details redacted from inputs before prompt building.")
        else:
            redacted_resume = resume_text
            redacted_jd = job_description

        # 0. Check for prompt injection, instruction overrides, and hidden text on original inputs
        resume_threat = detect_prompt_injection(resume_text or redacted_resume)
        jd_threat = detect_prompt_injection(job_description or redacted_jd)

        # Treat uploaded resume and pasted job descriptions as untrusted inputs
        sanitized_resume = sanitize_untrusted_text(redacted_resume, max_length=25000)
        sanitized_jd = sanitize_untrusted_text(redacted_jd, max_length=15000)

        # If sanitized text revealed further threats (e.g. decoded entities)
        if not resume_threat["is_suspicious"]:
            resume_threat = detect_prompt_injection(sanitized_resume)
        if not jd_threat["is_suspicious"]:
            jd_threat = detect_prompt_injection(sanitized_jd)

        if resume_threat["is_suspicious"]:
            logger.warning(
                f"CoordinatorAgent: Suspicious prompt injection patterns detected in resume: {resume_threat['matched_categories']}"
            )
        if jd_threat["is_suspicious"]:
            logger.warning(
                f"CoordinatorAgent: Suspicious prompt injection patterns detected in job description: {jd_threat['matched_categories']}"
            )

        # 1. Load static company metadata to supply relevant hiring details
        company_profile = self._load_company_data(company_name)
        company_profile_str = json.dumps(company_profile, indent=2) if company_profile else "Generic technical engineering placement guidelines."

        # 2. Standardize resume sections for cleaner agent consumption
        parsed_sections = standardize_resume_sections(sanitized_resume)
        formatted_resume = format_standardized_resume(parsed_sections) if parsed_sections else sanitized_resume

        # 3. Encapsulate untrusted inputs within rigid boundary tags
        encapsulated_resume = encapsulate_untrusted_input(formatted_resume, document_type="candidate_resume")
        job_desc_str = sanitized_jd if sanitized_jd.strip() else "None provided. Assume General Software Development Engineer Role."
        encapsulated_jd = encapsulate_untrusted_input(job_desc_str, document_type="job_description")

        # 4. Format the user prompt combining all parameters and hardened system instruction
        rendered_prompt = prompts.render_prompt(
            "analysis",
            company_name=company_name,
            company_details=company_profile_str,
            job_description=encapsulated_jd,
            resume_text=encapsulated_resume,
        )
        user_prompt = rendered_prompt.user_prompt
        prompt_version = rendered_prompt.version
        prompt_template_name = rendered_prompt.name
        secure_system_instruction = build_secure_system_instruction(rendered_prompt.system_instruction)
        try:
            from utils.i18n import get_ai_language_instruction
            lang_directive = get_ai_language_instruction(response_language)
            if lang_directive:
                secure_system_instruction = secure_system_instruction + "\n" + lang_directive
        except Exception:
            pass

        # 5. Call the Gemini API with structured JSON configs, with one-time retry for format failures
        logger.info("CoordinatorAgent: Issuing request to Gemini model.")
        raw_json_response = None
        try:
            raw_json_response = generate_json_response(
                system_instruction=secure_system_instruction,
                prompt=user_prompt,
                feature="analysis"
            )
        except AIResponseFormatError as fmt_err:
            logger.warning(
                f"CoordinatorAgent: Primary AI JSON generation failed ({fmt_err}). "
                "Retrying once with strict JSON schema reminder prompt."
            )
            retry_rendered = prompts.render_prompt("analysis_json_retry", original_prompt=user_prompt)
            try:
                raw_json_response = generate_json_response(
                    system_instruction=secure_system_instruction,
                    prompt=retry_rendered.user_prompt,
                    feature="analysis"
                )
            except AIResponseFormatError:
                logger.error("CoordinatorAgent: Retry also produced malformed/invalid JSON. Re-raising format error.")
                raise
        except Exception as api_err:
            clean_err = scrub_api_key(str(api_err))
            logger.error(f"CoordinatorAgent: AI call failed ({clean_err}). Re-raising for user handling.")
            raise

        if not isinstance(raw_json_response, dict):
            logger.warning(
                f"CoordinatorAgent: Unexpected non-dict root JSON response ({type(raw_json_response)}). "
                "Applying resilient defaults."
            )
            raw_json_response = {}

        # 6. Validate AI response for safety, secret leakage, persona breaches, and score tampering
        is_safe, sanitized_response, security_flags = validate_ai_response_safety(
            raw_json_response,
            original_resume=sanitized_resume,
            original_jd=sanitized_jd
        )
        if not is_safe:
            logger.warning(f"CoordinatorAgent: AI response flagged by safety validator: {security_flags}")
        raw_json_response = sanitized_response

        # 7. Validate response blocks with Pydantic schema before delegation
        logger.info("CoordinatorAgent: Validating JSON blocks against Pydantic/JSON schema.")
        validated_blocks, section_status, section_errors = validate_coordinator_payload_with_errors(
            raw_json_response
        )

        # 6. Execute selected analyzers through the fault-isolated pipeline
        logger.info("CoordinatorAgent: Running analyzer pipeline.")
        overall_summary_block = validated_blocks["overall_recommendation_summary"]
        analyzers_to_run = selected_analyzers if selected_analyzers is not None else self.DEFAULT_ANALYZERS
        pipeline_context = {
            "validated_blocks": validated_blocks,
            "section_status": section_status,
            "company_name": company_name,
            "resume_text": resume_text,
            "sanitized_resume": sanitized_resume,
            "on_progress": on_progress,
            "resume_agent": self.resume_agent,
            "job_match_agent": self.job_match_agent,
            "skill_gap_agent": self.skill_gap_agent,
            "roadmap_agent": self.roadmap_agent,
            "interview_agent": self.interview_agent,
        }
        pipeline_result = self.analyzer_pipeline.run(pipeline_context, selected=analyzers_to_run)

        processed_resume = pipeline_result.sections.get("resume_analysis") or {}
        processed_job_match = pipeline_result.sections.get("job_match") or {}
        processed_skill_gap = pipeline_result.sections.get("skill_gap") or []
        processed_roadmap = pipeline_result.sections.get("learning_roadmap") or []
        processed_interview = pipeline_result.sections.get("interview_questions") or {}
        evidence_mapping = pipeline_result.sections.get("skill_evidence_mapping") or {
            "total_skills": 0,
            "supported_skills_count": 0,
            "unsupported_skills_count": 0,
            "partial_skills_count": 0,
            "evidence_score": 100,
            "summary": "Skill evidence mapping could not be evaluated.",
            "skills": []
        }
        ats_breakdown = pipeline_result.sections.get("ats_breakdown")

        processed_resume = self.resume_agent.process(resume_block)
        processed_resume["status"] = section_status["resume_analysis"]
        processed_resume["prompt_version"] = prompt_version

        if on_progress:
            on_progress("step3", "JobMatchAgent", f"Benchmarking technical capabilities against {company_name} hiring criteria...", 50)
        processed_job_match = self.job_match_agent.process(
            job_match_block,
            company_name=company_name,
            ats_score=processed_resume.get("ats_score", 70)
        )
        processed_job_match["status"] = section_status["job_match"]

        if on_progress:
            on_progress("step4", "SkillGapAgent", "Detecting critical skill deficiencies and recommending portfolio projects...", 65)
        processed_skill_gap = self.skill_gap_agent.process(skill_gap_block)

        if on_progress:
            on_progress("step5", "RoadmapAgent", "Constructing tailored 6-week progressive placement preparation roadmap...", 80)
        processed_roadmap = self.roadmap_agent.process(roadmap_block)

        if on_progress:
            on_progress("step6", "InterviewAgent", f"Synthesizing customized Technical, HR, and Behavioral questions for {company_name}...", 90)
        processed_interview = self.interview_agent.process(interview_block)
        processed_interview["status"] = section_status["interview_questions"]

        # 7. Detect cross-section conflicts deterministically without extra API calls
        conflicts = self._detect_conflicts(
            job_match=processed_job_match,
            skill_gap=processed_skill_gap,
            resume_analysis=processed_resume
        )

        if conflicts:
            conflict_types = [f"{c['conflict_type']}:{c['skill']}" for c in conflicts]
            logger.warning(
                f"CoordinatorAgent: Detected {len(conflicts)} cross-section conflict(s): {', '.join(conflict_types)}"
            )
        else:
            logger.info("CoordinatorAgent: No cross-section conflicts detected.")

        # 8. Map detected skill evidence across resume sections (#250)
        try:
            matched_skills_list = processed_job_match.get("matched_skills") or []
            evidence_mapping = map_skill_evidence(
                resume_text=resume_text,
                target_skills=matched_skills_list or None
            )
        except Exception as map_err:
            logger.warning(f"CoordinatorAgent: Skill evidence mapping failed ({map_err}). Falling back to empty mapping.")
            evidence_mapping = {
                "total_skills": 0,
                "supported_skills_count": 0,
                "unsupported_skills_count": 0,
                "partial_skills_count": 0,
                "evidence_score": 100,
                "summary": "Skill evidence mapping could not be evaluated.",
                "skills": []
            }

        # 9. Compute deterministic ATS score & section breakdown (#494, #762)
        # Ensure scores come strictly from deterministic checks that model output cannot override.
        # Defang/strip injection attempts so prompt injections cannot alter the score.
        scoring_resume_text = strip_prompt_injection(resume_text or sanitized_resume)
        try:
            from utils.ats_score_service import evaluate_resume_ats_score
            ats_breakdown = evaluate_resume_ats_score(scoring_resume_text or resume_text or sanitized_resume)
            processed_resume["ats_score"] = ats_breakdown["total_score"]
            processed_resume["ats_breakdown"] = ats_breakdown
        except Exception as ats_err:
            logger.warning(f"CoordinatorAgent: Error computing deterministic ATS score: {ats_err}")
            ats_breakdown = None

        # Guard job match against prompt injection override
        if resume_threat["is_suspicious"] or jd_threat["is_suspicious"]:
            matched = processed_job_match.get("matched_skills") or []
            missing = processed_job_match.get("missing_skills") or []
            total_skills = len(matched) + len(missing)
            if total_skills > 0:
                skill_ratio_pct = int(round((len(matched) / total_skills) * 100))
                if processed_job_match.get("match_percentage", 0) > skill_ratio_pct:
                    processed_job_match["match_percentage"] = skill_ratio_pct
            elif len(matched) == 0:
                processed_job_match["match_percentage"] = min(processed_job_match.get("match_percentage", 0), 20)

        # 10. Run resume timeline consistency and gap analysis (#840)
        try:
            from utils.resume_timeline_service import analyze_resume_timeline
            timeline_analysis = analyze_resume_timeline(resume_text or sanitized_resume)
        except Exception as timeline_err:
            logger.warning(f"CoordinatorAgent: Error analyzing resume timeline: {timeline_err}")
            timeline_analysis = {
                "status": "error",
                "has_flags": False,
                "has_active_flags": False,
                "total_flags": 0,
                "active_flags_count": 0,
                "dismissed_flags_count": 0,
                "gap_threshold_months": 6,
                "summary": {"gaps_count": 0, "overlaps_count": 0, "inverted_count": 0, "future_count": 0},
                "flags": [],
                "timeline_items": []
            }

        # 10b. Run deterministic grounding check on summary outputs (#982)
        overall_summary_block, grounding_audit = self._apply_summary_grounding(
            processed_resume=processed_resume,
            overall_summary=overall_summary_block,
            resume_text=resume_text or sanitized_resume,
            job_description=job_description or sanitized_jd,
            company_name=company_name,
        )

        # 11. Combine validated data into a final coordinated results payload
        security_warning = resume_threat.get("warning") or jd_threat.get("warning") or ""
        injection_detected = bool(resume_threat["is_suspicious"] or jd_threat["is_suspicious"])
        combined_payload = {
            "resume_analysis": processed_resume,
            "ats_breakdown": ats_breakdown,
            "timeline_analysis": timeline_analysis,
            "job_match": processed_job_match,
            "skill_gap": processed_skill_gap,
            "learning_roadmap": processed_roadmap,
            "interview_questions": processed_interview,
            "overall_recommendation_summary": overall_summary_block,
            "grounding_audit": grounding_audit,
            "conflicts": conflicts,
            "section_status": section_status,
            "section_errors": section_errors,
            "skill_evidence_mapping": evidence_mapping,
            "extracted_resume_text": resume_text,
            "prompt_version": prompt_version,
            "prompt_template": prompt_template_name,
            "prompt_versions": {prompt_template_name: prompt_version},
            "security_warning": security_warning,
            "warning": security_warning,
            "security_audit": {
                "prompt_injection_detected": injection_detected,
                "has_hidden_text": bool(resume_threat.get("has_hidden_text") or jd_threat.get("has_hidden_text")),
                "has_instruction_phrases": bool(resume_threat.get("has_instruction_phrases") or jd_threat.get("has_instruction_phrases")),
                "warning": security_warning,
                "warning_message": security_warning,
                "resume_threat": resume_threat,
                "job_description_threat": jd_threat,
                "safety_flags": security_flags
            }
        }
        if pipeline_result.section_errors:
            combined_payload["section_errors"] = dict(pipeline_result.section_errors)

        logger.info("CoordinatorAgent: Multi-agent processing complete.")
        return combined_payload

    def analyze_stream(
        self,
        user_id: str,
        resume_text: str,
        selected_options: Optional[Dict[str, Any]] = None,
        bypass_cache: bool = False,
        analysis_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Runs placement analysis using streaming Gemini AI responses (#764).
        Invokes on_section(section_name, section_data, progress) as each section
        completes, rendering results before the entire response finishes.

        Features:
        - The first section appears before the whole response finishes.
        - Cancelling stops the underlying stream request immediately.
        - Mid-stream errors preserve all already generated sections.
        - Seamless non-streaming fallback when streaming cannot start.
        """
        logger.info(f"CoordinatorAgent: Starting streaming analysis cycle for company target: '{company_name}'")

        if getattr(config, "ENABLE_PII_REDACTION", True):
            from utils.pii_redactor import redact_pii
            redacted_resume = redact_pii(resume_text)
            redacted_jd = redact_pii(job_description)
        else:
            redacted_resume = resume_text
            redacted_jd = job_description

        sanitized_resume = sanitize_untrusted_text(redacted_resume, max_length=25000)
        sanitized_jd = sanitize_untrusted_text(redacted_jd, max_length=15000)

        resume_threat = detect_prompt_injection(sanitized_resume)
        jd_threat = detect_prompt_injection(sanitized_jd)

        company_profile = self._load_company_data(company_name)
        company_profile_str = json.dumps(company_profile, indent=2) if company_profile else "Generic technical engineering placement guidelines."

        parsed_sections = standardize_resume_sections(sanitized_resume)
        formatted_resume = format_standardized_resume(parsed_sections) if parsed_sections else sanitized_resume

        encapsulated_resume = encapsulate_untrusted_input(formatted_resume, document_type="candidate_resume")
        job_desc_str = sanitized_jd if sanitized_jd.strip() else "None provided. Assume General Software Development Engineer Role."
        encapsulated_jd = encapsulate_untrusted_input(job_desc_str, document_type="job_description")

        rendered_prompt = prompts.render_prompt(
            "analysis",
            company_name=company_name,
            company_details=company_profile_str,
            job_description=encapsulated_jd,
            resume_text=encapsulated_resume,
        )
        user_prompt = rendered_prompt.user_prompt
        prompt_version = rendered_prompt.version
        prompt_template_name = rendered_prompt.name
        secure_system_instruction = build_secure_system_instruction(rendered_prompt.system_instruction)

        completed_sections: Dict[str, Any] = {}
        section_status: Dict[str, str] = {
            "resume_analysis": "unavailable",
            "job_match": "unavailable",
            "skill_gap": "unavailable",
            "learning_roadmap": "unavailable",
            "interview_questions": "unavailable",
            "overall_recommendation_summary": "unavailable",
        }

        # Progress weights for each section
        progress_map = {
            "resume_analysis": 35,
            "job_match": 50,
            "skill_gap": 65,
            "learning_roadmap": 80,
            "interview_questions": 92,
            "overall_recommendation_summary": 100,
        }

        fallback_payload = create_safe_fallback_analysis_payload(company_name=company_name)

        stream_gen = stream_json_response_sections(
            system_instruction=secure_system_instruction,
            prompt=user_prompt,
            is_cancelled_fn=is_cancelled,
            feature="analysis",
        )

        if not bypass_cache:
            cached_result = get_cached_analysis(
                user_id=user_id,
                extracted_text=resume_text,
                selected_options=options,
            )
            if cached_result is not None:
                logger.info("Analysis served from user cache company=%s role=%s", company, role)
                return cached_result

        logger.info("Executing CoordinatorAgent LLM pipeline model=%s", self.model_name)
        prompt = self._build_coordinator_prompt(resume_text=resume_text, selected_options=options)
        raw_result = generate_structured_json(prompt=prompt, model=self.model_name)

        if not isinstance(raw_result, dict):
            logger.error("CoordinatorAgent received non-dict payload type=%s", type(raw_result).__name__)
            raise ValueError("CoordinatorAgent received non-dictionary response from Gemini.")

        stored_result = set_cached_analysis(
            user_id=user_id,
            extracted_text=resume_text,
            selected_options=options,
            result_payload=raw_result,
        )

        try:
            matched_skills = final_job_match.get("matched_skills") or []
            evidence_mapping = map_skill_evidence(
                resume_text=resume_text,
                target_skills=matched_skills or None
            )
        except Exception:
            evidence_mapping = {
                "total_skills": 0,
                "supported_skills_count": 0,
                "unsupported_skills_count": 0,
                "partial_skills_count": 0,
                "evidence_score": 100,
                "summary": "Skill evidence mapping could not be evaluated.",
                "skills": []
            }

        ats_breakdown = final_resume.get("ats_breakdown")

        # Run resume timeline consistency and gap analysis (#840)
        try:
            from utils.resume_timeline_service import analyze_resume_timeline
            timeline_analysis = analyze_resume_timeline(resume_text or sanitized_resume)
        except Exception as timeline_err:
            logger.warning(f"CoordinatorAgent (stream): Error analyzing resume timeline: {timeline_err}")
            timeline_analysis = {
                "status": "error",
                "has_flags": False,
                "has_active_flags": False,
                "total_flags": 0,
                "active_flags_count": 0,
                "dismissed_flags_count": 0,
                "gap_threshold_months": 6,
                "summary": {"gaps_count": 0, "overlaps_count": 0, "inverted_count": 0, "future_count": 0},
                "flags": [],
                "timeline_items": []
            }

        # Run deterministic grounding check on summary outputs (#982)
        final_summary, grounding_audit = self._apply_summary_grounding(
            processed_resume=final_resume,
            overall_summary=final_summary,
            resume_text=resume_text or sanitized_resume,
            job_description=job_description or sanitized_jd,
            company_name=company_name,
        )

        result_payload = {
            "resume_analysis": final_resume,
            "ats_breakdown": ats_breakdown,
            "timeline_analysis": timeline_analysis,
            "job_match": final_job_match,
            "skill_gap": final_skill_gap,
            "learning_roadmap": final_roadmap,
            "interview_questions": final_interview,
            "overall_recommendation_summary": final_summary,
            "grounding_audit": grounding_audit,
            "conflicts": conflicts,
            "section_status": section_status,
            "section_errors": section_errors,
            "skill_evidence_mapping": evidence_mapping,
            "extracted_resume_text": resume_text,
            "prompt_version": prompt_version,
            "prompt_template": prompt_template_name,
            "prompt_versions": {prompt_template_name: prompt_version},
            "streaming": True,
            "completed_sections": list(completed_sections.keys()),
            "security_audit": {
                "prompt_injection_detected": bool(resume_threat["is_suspicious"] or jd_threat["is_suspicious"]),
                "resume_threat": resume_threat,
                "job_description_threat": jd_threat,
                "safety_flags": []
            }
        }

        if had_stream_error:
            result_payload["stream_error"] = stream_error_msg
            result_payload["is_partial"] = True

        if is_cancelled and is_cancelled():
            result_payload["is_cancelled"] = True

        return result_payload

    def _apply_summary_grounding(
        self,
        processed_resume: Dict[str, Any],
        overall_summary: str,
        resume_text: str,
        job_description: str,
        company_name: str,
    ) -> tuple[str, Dict[str, Any]]:
        """
        Post-processes summary text deterministically against resume & JD (#982),
        annotating ungrounded claims with 'not found in your resume' without
        silently deleting them. Never calls the AI service.
        """
        try:
            from utils.grounding_checker import check_summary_grounding
        except Exception as err:
            logger.debug(f"Grounding checker unavailable: {err}")
            return overall_summary, {"is_grounded": True, "ungrounded_items": [], "counts": {"total_ungrounded": 0}}

        summary_res = check_summary_grounding(
            summary_text=processed_resume.get("summary", ""),
            resume_text=resume_text,
            job_description=job_description,
            target_company=company_name,
        )
        processed_resume["summary"] = summary_res["text"]
        processed_resume["grounding_check"] = summary_res

        rec_res = check_summary_grounding(
            summary_text=processed_resume.get("overall_recommendation", ""),
            resume_text=resume_text,
            job_description=job_description,
            target_company=company_name,
        )
        processed_resume["overall_recommendation"] = rec_res["text"]

        overall_res = check_summary_grounding(
            summary_text=overall_summary or "",
            resume_text=resume_text,
            job_description=job_description,
            target_company=company_name,
        )

        combined_items = (
            summary_res["ungrounded_items"]
            + rec_res["ungrounded_items"]
            + overall_res["ungrounded_items"]
        )
        combined_audit = {
            "is_grounded": len(combined_items) == 0,
            "ungrounded_items": combined_items,
            "counts": {
                "skills": summary_res["counts"]["skills"] + rec_res["counts"]["skills"] + overall_res["counts"]["skills"],
                "numbers": summary_res["counts"]["numbers"] + rec_res["counts"]["numbers"] + overall_res["counts"]["numbers"],
                "employers": summary_res["counts"]["employers"] + rec_res["counts"]["employers"] + overall_res["counts"]["employers"],
                "total_ungrounded": len(combined_items),
            },
            "warning_note": overall_res["warning_note"] or summary_res["warning_note"] or rec_res["warning_note"],
        }
        return overall_res["text"], combined_audit

    def _detect_conflicts(
        self,
        job_match: Dict[str, Any],
        skill_gap: List[Dict[str, Any]],
        resume_analysis: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """
        Deterministically detects cross-section contradictions across structured analysis blocks.
        Evaluates two rules:
        1. matched_skill_in_skill_gap: A skill is classified as matched in job_match while simultaneously
           flagged as a missing skill gap to learn in skill_gap.
        2. matched_skill_in_missing_skills: A skill is classified as both matched and missing within job_match.

        Skips blank, non-string, and generic fallback values. Deduplicates by (conflict_type, normalized_skill).
        """
        if not isinstance(job_match, dict):
            job_match = {}
        if not isinstance(skill_gap, list):
            skill_gap = []
        if not isinstance(resume_analysis, dict):
            resume_analysis = {}

        raw_matched = job_match.get("matched_skills", [])
        if not isinstance(raw_matched, list):
            raw_matched = []

        raw_missing = job_match.get("missing_skills", [])
        if not isinstance(raw_missing, list):
            raw_missing = []

        from utils.skill_alias_service import get_canonical_skill

        def normalize(val: Any) -> str:
            if not isinstance(val, str):
                return ""
            can = get_canonical_skill(val)
            return can.strip().lower() if can else val.strip().lower()

        def is_valid(norm_val: str) -> bool:
            return bool(norm_val) and norm_val not in GENERIC_FALLBACK_SKILLS

        # Map normalized skill -> original display string for skill_gap
        gap_skills: Dict[str, str] = {}
        for item in skill_gap:
            if isinstance(item, dict):
                raw_skill = item.get("skill")
                norm = normalize(raw_skill)
                if is_valid(norm) and norm not in gap_skills:
                    gap_skills[norm] = str(raw_skill).strip()

        # Map normalized skill -> original display string for missing_skills
        missing_skills_map: Dict[str, str] = {}
        for s in raw_missing:
            norm = normalize(s)
            if is_valid(norm) and norm not in missing_skills_map:
                missing_skills_map[norm] = str(s).strip()

        conflicts: List[Dict[str, Any]] = []
        seen_conflicts = set()

        for s in raw_matched:
            norm = normalize(s)
            if not is_valid(norm):
                continue
            display_skill = str(s).strip()

            # Rule 1: matched_skill_in_skill_gap
            if norm in gap_skills:
                conflict_key = ("matched_skill_in_skill_gap", norm)
                if conflict_key not in seen_conflicts:
                    seen_conflicts.add(conflict_key)
                    conflicts.append({
                        "conflict_type": "matched_skill_in_skill_gap",
                        "severity": "high",
                        "skill": display_skill,
                        "sections": ["job_match.matched_skills", "skill_gap"],
                        "message": (
                            f"Skill '{display_skill}' is listed as a matched skill in Job Match, "
                            f"but also flagged as a missing skill gap in Skill Gap Analysis."
                        ),
                        "recommended_action": (
                            f"Review the resume evidence for {display_skill} and "
                            f"verify whether the skill-gap recommendation is appropriate."
                        ),
                    })

            # Rule 2: matched_skill_in_missing_skills
            if norm in missing_skills_map:
                conflict_key = ("matched_skill_in_missing_skills", norm)
                if conflict_key not in seen_conflicts:
                    seen_conflicts.add(conflict_key)
                    conflicts.append({
                        "conflict_type": "matched_skill_in_missing_skills",
                        "severity": "high",
                        "skill": display_skill,
                        "sections": ["job_match.matched_skills", "job_match.missing_skills"],
                        "message": (
                            f"Skill '{display_skill}' is simultaneously classified as both a matched skill "
                            f"and a missing skill in Job Match."
                        ),
                        "recommended_action": (
                            f"Review the contradictory Job Match classifications for {display_skill} "
                            f"to verify whether your resume demonstrates this requirement."
                        ),
                    })

        return conflicts
