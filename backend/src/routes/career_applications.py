"""Candidate and employer application tracking APIs."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from src.routes.auth import role_required, token_required
from src.services.application_service import (
    ApplicationError,
    ALLOWED_TRANSITIONS,
    EMPLOYER_STATUSES,
    STATUS_LABELS,
    application_stats,
    create_or_update_draft,
    employer_applications,
    get_candidate_application,
    list_candidate_applications,
    record_external_submission,
    submit_application,
    transition_status,
    withdraw_application,
)
from src.services.opportunity_service import KIND_JOB, KIND_SCHOLARSHIP

applications_v2_bp = Blueprint('career_applications', __name__, url_prefix='/api')


def _error(message, status=400, **extra):
    payload = {'success': False, 'message': message}
    payload.update(extra)
    return jsonify(payload), status


def _kind(value):
    return value if value in (KIND_JOB, KIND_SCHOLARSHIP) else None


def _handle(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ApplicationError as exc:
        return _error(exc.message, exc.status, **exc.details)


def _body():
    return request.get_json(silent=True) or {}


@applications_v2_bp.route('/career/applications', methods=['GET'])
@token_required
@role_required('job_seeker', 'admin')
def index(current_user):
    data = list_candidate_applications(current_user, status=request.args.get('status'))
    return jsonify({'success': True, **data, 'status_labels': STATUS_LABELS})


@applications_v2_bp.route('/career/applications/stats', methods=['GET'])
@token_required
@role_required('job_seeker', 'admin')
def stats(current_user):
    return jsonify({'success': True, 'stats': application_stats(current_user)})


@applications_v2_bp.route('/career/applications/transitions', methods=['GET'])
@token_required
def transitions(current_user):
    return jsonify({
        'success': True,
        'transitions': {key: sorted(value) for key, value in ALLOWED_TRANSITIONS.items()},
        'employer_statuses': sorted(EMPLOYER_STATUSES),
        'labels': STATUS_LABELS,
    })


@applications_v2_bp.route('/career/applications/<kind>/<int:ref_id>/draft', methods=['POST'])
@token_required
@role_required('job_seeker', 'admin')
def save_draft(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    result = _handle(create_or_update_draft, current_user, kind, ref_id, _body())
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result}), 201


@applications_v2_bp.route('/career/applications/<kind>/<int:ref_id>/submit', methods=['POST'])
@token_required
@role_required('job_seeker', 'admin')
def submit(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    result = _handle(submit_application, current_user, kind, ref_id, _body())
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result}), 201


@applications_v2_bp.route('/career/applications/<kind>/<int:ref_id>/external-submission', methods=['POST'])
@token_required
@role_required('job_seeker', 'admin')
def external_submission(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    body = _body()
    result = _handle(
        record_external_submission,
        current_user, kind, ref_id,
        evidence_url=body.get('evidence_url'),
        note=body.get('note'),
    )
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result}), 201


@applications_v2_bp.route('/career/applications/<kind>/<int:application_id>', methods=['GET'])
@token_required
@role_required('job_seeker', 'admin')
def detail(current_user, kind, application_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    result = _handle(get_candidate_application, current_user, kind, application_id)
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result})


@applications_v2_bp.route('/career/applications/<kind>/<int:application_id>/status', methods=['PUT'])
@token_required
def update_status(current_user, kind, application_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    body = _body()
    result = _handle(
        transition_status,
        current_user, kind, application_id,
        body.get('status'),
        note=body.get('note'),
        employer=False,
    )
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result})


@applications_v2_bp.route('/career/applications/<kind>/<int:application_id>/withdraw', methods=['POST'])
@token_required
@role_required('job_seeker', 'admin')
def withdraw(current_user, kind, application_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    result = _handle(withdraw_application, current_user, kind, application_id, _body().get('reason'))
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result})


# ---------------------------------------------------------------------------
# Employer pipeline
# ---------------------------------------------------------------------------

@applications_v2_bp.route('/career/employer/applications', methods=['GET'])
@token_required
@role_required('employer', 'admin')
def employer_index(current_user):
    data = employer_applications(
        current_user,
        job_id=request.args.get('job_id', type=int),
        status=request.args.get('status'),
    )
    return jsonify({'success': True, **data})


@applications_v2_bp.route('/career/employer/applications/<int:application_id>/status', methods=['PUT'])
@token_required
@role_required('employer', 'admin')
def employer_update_status(current_user, application_id):
    body = _body()
    result = _handle(
        transition_status,
        current_user, KIND_JOB, application_id,
        body.get('status'),
        note=body.get('note'),
        employer=True,
    )
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    return jsonify({'success': True, 'application': result})
