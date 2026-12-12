"""
Main application entry point for AI Campus Placement Agent.
Exports `app = create_app()` for WSGI servers and local development (#553).
"""

import os
import json
import uuid
import sys
import logging
import click
from flask import Flask, Response, jsonify, render_template, request, session
from routes import create_app
from utils.application_tracker import (
    APPLICATION_STATUSES,
    ApplicationTrackerError,
    create_application,
    delete_application,
    export_applications_json,
    import_applications_json,
    list_applications,
    update_application,
)
from utils.database import get_analysis_by_id, list_recent_analyses
from utils.resume_builder import (
    ResumeBuilderError,
    extract_builder_prefill_from_analysis,
    generate_single_column_docx,
)
from routes.common import (
    APPLICATION_STAGES,
    WALKTHROUGH_STEPS_CATALOG,
    get_available_companies,
    coordinator_agent,
    live_interview_agent,
    save_resume_review_cache,
    get_resume_review_cache,
    _is_student_authorized,
    _extract_and_validate_resume,
    get_analysis,
    get_db_connection,
    get_valid_password_reset_token,
    extract_text_from_file,
)
from utils.gd_coach import (
    GD_CATEGORIES,
    GDCoachError,
    evaluate_gd_response,
    get_topics_by_category,
)
from utils.database import save_analysis
from utils.pdf_reader import ResumeExtractionError, extract_resume_input
from utils.resume_section_parser import (
    MAX_PASTED_RESUME_CHARS,
    assemble_resume_from_sections,
    parse_resume_sections,
)
from utils.demo_manager import DemoResetEnvironmentError, reset_demo_data
from utils.section_feedback import SectionFeedbackError, record_anonymous_feedback
from utils.summarize_feedback import summarize_section_feedback
logger = logging.getLogger(__name__)

app = create_app()

def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    new_uid = f"sess-{uuid.uuid4().hex[:12]}"
    session["user_id"] = new_uid
    return new_uid


@app.route("/", methods=["GET"])
def index():
    return render_template(
        "index.html",
        max_pasted_chars=MAX_PASTED_RESUME_CHARS,
    )


@app.route("/api/resume/preview", methods=["POST"])
def api_preview_resume_sections():
    """
    Extracts text from an uploaded PDF/DOCX (including LinkedIn 'Save to PDF')
    or pasted text, parses Experience, Education, Skills, Summary, and Projects,
    and returns editable section blocks so the user can review and correct any
    parsing mistakes before running AI analysis.
    """
    uploaded_file = request.files.get("resume_file")
    pasted_text = request.form.get("pasted_resume_text")
    if pasted_text is None and request.is_json:
        body = request.get_json(silent=True) or {}
        pasted_text = body.get("pasted_resume_text")

    try:
        extracted_text = extract_resume_input(
            uploaded_file=uploaded_file,
            pasted_text=pasted_text,
        )
        parsed_preview = parse_resume_sections(extracted_text)
        return (
            jsonify(
                {
                    "success": True,
                    "extracted_text": extracted_text,
                    "char_count": len(extracted_text),
                    **parsed_preview,
                }
            ),
            200,
        )
    except ResumeExtractionError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@app.route("/analyze", methods=["POST"])
def analyze_resume():
    user_id = _resolve_user_id()
    analysis_id = f"ana-{uuid.uuid4().hex[:10]}"

    uploaded_file = request.files.get("resume_file")
    pasted_text = request.form.get("pasted_resume_text") or request.form.get("resume_text")
    corrected_sections_raw = (request.form.get("corrected_sections_json") or "").strip()

    try:
        if corrected_sections_raw:
            corrected_sections = json.loads(corrected_sections_raw)
            resume_text = assemble_resume_from_sections(
                sections=corrected_sections,
                fallback_text=pasted_text or "",
            )
            if not resume_text:
                return jsonify({"success": False, "message": "Corrected resume sections cannot be empty."}), 400
        else:
            resume_text = extract_resume_input(
                uploaded_file=uploaded_file,
                pasted_text=pasted_text,
            )
    except (ResumeExtractionError, json.JSONDecodeError) as exc:
        msg = exc.message if isinstance(exc, ResumeExtractionError) else "Invalid section preview payload."
        return jsonify({"success": False, "message": msg}), 400

    company_name = (request.form.get("company_name") or "").strip()
    target_role = (request.form.get("target_role") or "").strip()
    job_description = (request.form.get("job_description") or "").strip()
    redact_pii = request.form.get("redact_pii") in ("true", "1", "on", True)
    bypass_cache = request.form.get("bypass_cache") in ("true", "1", "on", True)

    selected_options = {
        "company_name": company_name,
        "target_role": target_role,
        "job_description": job_description,
        "redact_pii": redact_pii,
    }

    coordinator = CoordinatorAgent()
    result_payload = coordinator.run(
        user_id=user_id,
        resume_text=resume_text,
        selected_options=selected_options,
        bypass_cache=bypass_cache,
        analysis_id=analysis_id,
    )

    save_analysis(
        analysis_id=analysis_id,
        company_name=company_name,
        target_role=target_role,
        resume_text=resume_text,
        job_description=job_description,
        result_payload=result_payload,
    )
    return redirect(url_for("view_dashboard", analysis_id=analysis_id))
def get_startup_debug_mode() -> bool:
    """
    Safely determines whether Flask debug mode should be enabled during startup (#DisableDebug).

    Fail-closed policy:
    1. If running in a production or serverless environment (APP_ENV=production,
       FLASK_ENV=production, or VERCEL=1), debug mode is strictly forbidden to prevent
       interactive debugger code execution vulnerabilities and internal stack leaks.
    2. In non-production environments:
       - Enabled if FLASK_DEBUG is explicitly truthy ('1', 'true', 'yes', 'on')
       - Enabled if '--debug' CLI argument is passed
       - Enabled if APP_ENV or FLASK_ENV is explicitly 'development'
       - Disabled otherwise (safe development default).
    """
    app_env = os.getenv("APP_ENV", os.getenv("FLASK_ENV", "")).strip().lower()
    is_prod = (
        app_env == "production"
        or os.getenv("VERCEL") == "1"
    )

    if is_prod:
        if "--debug" in sys.argv or os.getenv("FLASK_DEBUG", "").strip().lower() in ("1", "true", "yes", "on"):
            logger.warning("Refusing to enable Flask debug mode in production environment.")
        return False

    raw_debug = os.getenv("FLASK_DEBUG", "").strip().lower()
    if raw_debug in ("1", "true", "yes", "on"):
        return True
    if raw_debug in ("0", "false", "no", "off"):
        return False

    if "--debug" in sys.argv:
        return True

    if app_env == "development":
        return True

    return False


__all__ = [
    "app",
    "create_app",
    "get_startup_debug_mode",
    "APPLICATION_STAGES",
    "WALKTHROUGH_STEPS_CATALOG",
    "get_available_companies",
    "coordinator_agent",
    "live_interview_agent",
    "save_resume_review_cache",
    "get_resume_review_cache",
    "_is_student_authorized",
    "_extract_and_validate_resume",
    "get_analysis",
    "get_db_connection",
    "get_valid_password_reset_token",
    "extract_text_from_file",
]
@app.route("/resume-builder", methods=["GET"])
def resume_builder_page():
    recent_analyses = list_recent_analyses(limit=15, include_demo=True)
    requested_analysis_id = (request.args.get("analysis_id") or "").strip()

    target_record = None
    if requested_analysis_id:
        target_record = get_analysis_by_id(requested_analysis_id)
    elif recent_analyses:
        target_record = get_analysis_by_id(recent_analyses[0]["id"])

    prefill = extract_builder_prefill_from_analysis(target_record)
    return render_template(
        "resume_builder.html",
        prefill=prefill,
        recent_analyses=recent_analyses,
    )


@app.route("/api/resume-builder/export-docx", methods=["POST"])
def api_export_resume_docx():
    payload = request.get_json(silent=True) or request.form.to_dict()
    try:
        docx_bytes = generate_single_column_docx(payload)
    except ResumeBuilderError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    raw_name = (
        (payload.get("contact") or {}).get("full_name")
        if isinstance(payload.get("contact"), dict)
        else payload.get("full_name")
    ) or "Resume"
    safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw_name).strip()).strip("_") or "Resume"
    filename = f"{safe_slug}_ATS_Resume.docx"

    return Response(
        docx_bytes,
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
@app.route("/api/feedback/section", methods=["POST"])
@limiter.limit(getattr(Config, "RATE_LIMIT_DEFAULT", "100/minute"))
def api_submit_section_feedback():
    """
    Records anonymous thumbs-up / thumbs-down feedback for an individual report section.
    Accepts ONLY section_name, rating, and optional short reason; never stores
    resume text, analysis IDs, session IDs, or personal details.
    """
    payload = request.get_json(silent=True) or request.form.to_dict()
    try:
        stored = record_anonymous_feedback(
            section_name=payload.get("section_name", ""),
            rating=payload.get("rating", ""),
            reason=payload.get("reason", ""),
        )
        return (
            jsonify(
                {
                    "success": True,
                    "message": "Thank you! Your anonymous section rating was recorded.",
                    "feedback": stored,
                }
            ),
            201,
        )
    except SectionFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@app.route("/api/feedback/summary", methods=["GET"])
def api_get_section_feedback_summary():
    prompt_version = request.args.get("prompt_version") or None
    summary = summarize_section_feedback(prompt_version=prompt_version)
    return jsonify({"success": True, "summary": summary}), 200
@app.cli.command("reset-demo")
@click.option("--db-path", default=None, help="Optional SQLite database path override.")
def reset_demo_cli(db_path: str | None) -> None:
    """Development-only command to reset and reload demo account & sample reports."""
    try:
        summary = reset_demo_data(db_path=db_path)
    except DemoResetEnvironmentError as exc:
        raise click.ClickException(str(exc)) from exc

    click.echo(
        f"Demo data reset complete in '{summary['environment']}' mode. "
        f"Created demo account '{summary['created_demo_account']['id']}' and "
        f"{len(summary['created_demo_report_ids'])} sample reports "
        f"(preserved {summary['preserved_real_analyses_count']} real user analyses)."
    )

@app.route("/outreach-generator", methods=["GET"])
def outreach_generator_page():
    return render_template("outreach.html", templates=OUTREACH_TEMPLATES)


@app.route("/api/generate-outreach", methods=["POST"])
@limiter.limit(getattr(Config, "RATE_LIMIT_OUTREACH", "20/hour"))
def api_generate_outreach():
    payload = request.get_json(silent=True) or request.form.to_dict()
    try:
        draft = generate_outreach_draft(
            template_key=payload.get("template", ""),
            company=payload.get("company", ""),
            role=payload.get("role", ""),
            recipient_name=payload.get("recipient_name", ""),
            key_points=payload.get("key_points", ""),
        )
        return jsonify({"success": True, **draft}), 200
    except OutreachGeneratorError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
@app.route("/api/dev/reset-demo", methods=["POST"])
def api_reset_demo():
    """
    Development-only HTTP endpoint to reload demo data.
    Refuses with HTTP 403 outside development/testing environments.
    """
    try:
        summary = reset_demo_data()
        return jsonify(summary), 200
    except DemoResetEnvironmentError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Environment Not Allowed",
                    "message": str(exc),
                }
            ),
            403,
        )


if __name__ == "__main__":
    debug = get_startup_debug_mode()
    port = int(os.getenv("PORT", 5000))
    # When debug mode is active in development, bind to 127.0.0.1 to prevent exposing the debugger over network
    default_host = "127.0.0.1" if debug else "0.0.0.0"
    host = os.getenv("HOST", default_host)

    if debug:
        print(f" * Starting development server on http://{host}:{port} (Debug: ON)")
    else:
        print(f" * Starting server on http://{host}:{port} (Debug: OFF - Safe Startup)")

    app.run(host=host, port=port, debug=debug)
