"""Document Generation API Routes

Exposes the complete document generation pipeline as REST endpoints.
"""

from __future__ import annotations

from flask import Blueprint, request, jsonify, send_file
from flask_login import login_required, current_user
from io import BytesIO

from src.services.document_orchestrator import (
    generate_documents,
    GenerationRequest,
)
from src.services.document_orchestrator import GenerationResult
from src.services.document_orchestrator import DocumentOrchestrator
from src.services.approval_workflow import ApprovalWorkflowManager
from src.services.candidate_evidence import build_candidate_evidence_profile
from src.services.job_requirements import analyze_job_requirements
from src.services.content_strategy import create_content_strategy
from src.services.cv_writer import generate_cv
from src.services.cover_letter_writer import generate_cover_letter
from src.services.enhanced_renderer import render_document
from src.models.user import User
from src.models.job_seeker_profile import JobSeekerProfile
from src.models.work_experience import WorkExperience
from src.models.education import Education
from src.models.certification import Certification
from src.models.project import Project

document_gen_bp = Blueprint("document_generation", __name__, url_prefix="/api/document-generation")


@document_gen_bp.route("/generate", methods=["POST"])
@login_required
def generate_documents_endpoint():
    """Generate CV and/or cover letter."""
    data = request.get_json() or {}

    # Parse request
    gen_request = GenerationRequest(
        user_id=current_user.id,
        job_text=data.get("job_text"),
        job_metadata=data.get("job_metadata"),
        cv_upload_data=data.get("cv_upload_data"),
        template_preference=data.get("template_preference"),
        tone=data.get("tone", "professional"),
        include_cover_letter=data.get("include_cover_letter", True),
        skip_questions=data.get("skip_questions", False),
        auto_approve=data.get("auto_approve", False),
    )

    try:
        result = generate_documents(gen_request)
        return jsonify({
            "success": True,
            "workflow_id": result.workflow_id,
            "stage": result.stage,
            "cv_content": result.cv_content,
            "cover_letter_content": result.cover_letter_content,
            "questions": result.questions,
            "changes": result.changes,
            "workflow_state": result.workflow_state,
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@document_gen_bp.route("/answer-questions", methods=["POST"])
@login_required
def answer_questions_endpoint():
    """Submit answers to clarification questions."""
    data = request.get_json() or {}
    workflow_id = data.get("workflow_id")
    answers = data.get("answers", {})

    if not workflow_id:
        return jsonify({"success": False, "error": "workflow_id required"}), 400

    try:
        orchestrator = DocumentOrchestrator(current_user.id)
        result = orchestrator.submit_answers(workflow_id, answers)
        return jsonify({"success": True, "result": result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@document_gen_bp.route("/approve-changes", methods=["POST"])
@login_required
def approve_changes_endpoint():
    """Accept or reject proposed changes."""
    data = request.get_json() or {}
    workflow_id = data.get("workflow_id")
    accept_ids = data.get("accept", [])
    reject_ids = data.get("reject", [])

    if not workflow_id:
        return jsonify({"success": False, "error": "workflow_id required"}), 400

    try:
        orchestrator = DocumentOrchestrator(current_user.id)
        if accept_ids:
            orchestrator.approve_changes(workflow_id, accept_ids)
        if reject_ids:
            orchestrator.reject_changes(workflow_id, reject_ids)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@document_gen_bp.route("/finalize", methods=["POST"])
@login_required
def finalize_endpoint():
    """Finalize approval and save documents."""
    data = request.get_json() or {}
    workflow_id = data.get("workflow_id")

    if not workflow_id:
        return jsonify({"success": False, "error": "workflow_id required"}), 400

    try:
        orchestrator = DocumentOrchestrator(current_user.id)
        result = orchestrator.finalize(workflow_id)
        return jsonify({"success": True, "result": result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@document_gen_bp.route("/export/<workflow_id>/<format>", methods=["GET"])
@login_required
def export_document_endpoint(workflow_id: str, format: str):
    """Export generated document as PDF or DOCX."""
    if format not in ("pdf", "docx"):
        return jsonify({"success": False, "error": "Invalid format"}), 400

    try:
        orchestrator = DocumentOrchestrator(current_user.id)
        # Would load workflow and return document
        # For now, return placeholder
        return jsonify({"success": False, "error": "Not fully implemented"}), 501
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@document_gen_bp.route("/templates", methods=["GET"])
@login_required
def list_templates_endpoint():
    """List available document templates."""
    from src.services.document_design import get_design_family_payload
    return jsonify({
        "success": True,
        "templates": get_design_family_payload(),
    })


@document_gen_bp.route("/analyze-job", methods=["POST"])
@login_required
def analyze_job_endpoint():
    """Analyze a job posting for requirements."""
    data = request.get_json() or {}
    job_text = data.get("job_text", "")
    job_metadata = data.get("job_metadata", {})

    if not job_text:
        return jsonify({"success": False, "error": "job_text required"}), 400

    try:
        analysis = analyze_job_requirements(job_text, job_metadata)
        return jsonify({
            "success": True,
            "analysis": {
                "title": analysis.title,
                "company": analysis.company,
                "seniority_level": analysis.seniority_level.value,
                "years_experience_min": analysis.years_experience_min,
                "years_experience_max": analysis.years_experience_max,
                "responsibilities": [
                    {"text": r.text, "category": r.category, "priority": r.priority.value}
                    for r in analysis.responsibilities
                ],
                "requirements": [
                    {"text": r.text, "category": r.category, "priority": r.priority.value, "canonical": r.canonical_form}
                    for r in analysis.requirements
                ],
                "must_have_keywords": analysis.must_have_keywords,
                "should_have_keywords": analysis.should_have_keywords,
                "core_tech_stack": analysis.core_tech_stack,
                "success_criteria": [
                    {"metric": s.metric, "target": s.target, "timeframe": s.timeframe}
                    for s in analysis.success_criteria
                ],
                "culture_signals": {
                    "values": analysis.culture_signals.values,
                    "work_style": analysis.culture_signals.work_style,
                    "red_flags": analysis.culture_signals.red_flags,
                },
                "confidence": analysis.confidence,
            }
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@document_gen_bp.route("/evidence-profile", methods=["GET"])
@login_required
def evidence_profile_endpoint():
    """Get the candidate's evidence profile."""
    try:
        user = User.query.get(current_user.id)
        profile = JobSeekerProfile.query.filter_by(user_id=current_user.id).first()
        if not profile:
            return jsonify({"success": False, "error": "Profile not found"}), 404

        experiences = WorkExperience.query.filter_by(user_id=current_user.id).all()
        educations = Education.query.filter_by(user_id=current_user.id).all()
        certifications = Certification.query.filter_by(user_id=current_user.id).all()
        projects = Project.query.filter_by(user_id=current_user.id).all()

        evidence = build_candidate_evidence_profile(
            user_id=current_user.id,
            user=user,
            profile=profile,
            experiences=experiences,
            educations=educations,
            certifications=certifications,
            projects=projects,
        )

        return jsonify({
            "success": True,
            "evidence_profile": {
                "identity": evidence.identity,
                "professional_identity": evidence.professional_identity,
                "evidence_sources": [e.to_dict() for e in evidence.evidence_sources],
                "missing_information": [
                    {
                        "field": m.field,
                        "category": m.category.value,
                        "reason": m.reason,
                        "impact": m.impact,
                        "suggested_questions": m.suggested_questions,
                    }
                    for m in evidence.missing_information
                ],
                "career_preferences": evidence.career_preferences,
                "writing_preferences": evidence.writing_preferences,
            })
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 500