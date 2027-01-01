"""Opportunity discovery, saved items, matching and career dashboard APIs."""

from __future__ import annotations

from datetime import datetime

from flask import Blueprint, jsonify, request

from src.models.application import Application
from src.models.job import (
    OPPORTUNITY_TYPE_LABELS,
    OPPORTUNITY_TYPES,
    TYPE_DESCRIPTIONS,
)
from src.models.notification import Notification
from src.models.opportunity_platform import (
    CandidateDocument,
    CandidateEvidence,
    OpportunityMatch,
)
from src.models.scholarship import ScholarshipApplication
from src.models.user import JobSeekerProfile, User, db
from src.routes.auth import token_required
from src.services.matching_service import (
    SCORING_VERSION,
    criteria_document,
    evaluate_all_for_user,
    evaluate_opportunity,
)
from src.services.opportunity_service import (
    KIND_JOB,
    KIND_SCHOLARSHIP,
    category_field_schema,
    create_report,
    discover_opportunities,
    discover_saved,
    get_opportunity,
    get_or_create_preferences,
    opportunity_field_catalog,
    json_dump,
    json_load,
    record_audit,
    save_opportunity,
    unsave_opportunity,
)

opportunities_bp = Blueprint('opportunities', __name__, url_prefix='/api')


def _optional_user():
    header = request.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        return None
    token = header.replace('Bearer ', '', 1).strip()
    try:
        return User.verify_token(token)
    except Exception:
        return None


def _json_body():
    return request.get_json(silent=True) or {}


def _error(message, status=400, **extra):
    payload = {'success': False, 'message': message}
    payload.update(extra)
    return jsonify(payload), status


def _kind(value):
    if value not in (KIND_JOB, KIND_SCHOLARSHIP):
        return None
    return value


@opportunities_bp.route('/opportunities/types', methods=['GET'])
def opportunity_types():
    types = []
    for value in OPPORTUNITY_TYPES:
        schema = category_field_schema(value) or {}
        types.append({
            'value': value,
            'label': OPPORTUNITY_TYPE_LABELS.get(value, value.replace('_', ' ').title()),
            'fields': schema.get('fields', []),
            'optional_fields': schema.get('optional_fields', []),
            'description': TYPE_DESCRIPTIONS.get(value),
        })
    scholarship_schema = category_field_schema('scholarship') or {}
    types.append({
        'value': 'scholarship',
        'label': 'Scholarship',
        'fields': scholarship_schema.get('fields', []),
        'optional_fields': scholarship_schema.get('optional_fields', []),
        'description': TYPE_DESCRIPTIONS.get('scholarship'),
    })
    return jsonify({
        'success': True,
        'types': types,
        'total': len(types),
        'field_metadata': opportunity_field_catalog(),
    })


@opportunities_bp.route('/opportunities', methods=['GET'])
def list_opportunities():
    user = _optional_user()
    data = discover_opportunities(request.args, user=user)
    return jsonify({'success': True, **data})


@opportunities_bp.route('/opportunities/saved', methods=['GET'])
@token_required
def list_saved(current_user):
    data = discover_saved(current_user)
    return jsonify({'success': True, **data})


@opportunities_bp.route('/opportunities/<kind>/<int:ref_id>', methods=['GET'])
def opportunity_detail(kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    user = _optional_user()
    record, data = get_opportunity(kind, ref_id, user=user)
    if not data:
        return _error('Opportunity not found or no longer open.', 404)
    if user:
        from src.services.opportunity_service import saved_opportunity_keys
        data['saved'] = (kind, ref_id) in saved_opportunity_keys(user.id)
        match = OpportunityMatch.query.filter_by(
            user_id=user.id, opportunity_kind=kind, opportunity_ref_id=ref_id,
        ).first()
        data['match'] = match.to_dict() if match else None
        if record and data.get('is_open'):
            record.view_count = (record.view_count or 0) + 1
            db.session.commit()
    return jsonify({'success': True, 'opportunity': data})


@opportunities_bp.route('/opportunities/<kind>/<int:ref_id>/save', methods=['POST'])
@token_required
def save(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    if not save_opportunity(current_user, kind, ref_id):
        return _error('Opportunity not found.', 404)
    record_audit(current_user.id, 'opportunity.saved', kind, ref_id)
    return jsonify({'success': True, 'saved': True, 'kind': kind, 'ref_id': ref_id})


@opportunities_bp.route('/opportunities/<kind>/<int:ref_id>/save', methods=['DELETE'])
@token_required
def unsave(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    unsave_opportunity(current_user, kind, ref_id)
    record_audit(current_user.id, 'opportunity.unsaved', kind, ref_id)
    return jsonify({'success': True, 'saved': False, 'kind': kind, 'ref_id': ref_id})


@opportunities_bp.route('/opportunities/<kind>/<int:ref_id>/report', methods=['POST'])
@token_required
def report_opportunity(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    body = _json_body()
    reason = (body.get('reason') or '').strip()
    if not reason:
        return _error('A report reason is required.')
    report = create_report(current_user, kind, ref_id, reason[:100], body.get('details'))
    record_audit(current_user.id, 'opportunity.reported', kind, ref_id, {'report_id': report.id})
    return jsonify({'success': True, 'report': report.to_dict()}), 201


# ---------------------------------------------------------------------------
# Preferences and matching
# ---------------------------------------------------------------------------

PREFERENCE_FIELDS = (
    'target_roles', 'opportunity_types', 'preferred_locations', 'preferred_countries',
    'work_modes', 'industries', 'languages', 'min_compensation', 'currency',
    'availability', 'deal_breakers', 'career_goal', 'biggest_challenge',
)
LIST_PREFERENCE_FIELDS = {
    'target_roles', 'opportunity_types', 'preferred_locations', 'preferred_countries',
    'work_modes', 'industries', 'languages', 'deal_breakers',
}


@opportunities_bp.route('/career/preferences', methods=['GET'])
@token_required
def get_preferences(current_user):
    preferences = get_or_create_preferences(current_user)
    return jsonify({'success': True, 'preferences': preferences.to_dict()})


@opportunities_bp.route('/career/preferences', methods=['PUT'])
@token_required
def update_preferences(current_user):
    body = _json_body()
    preferences = get_or_create_preferences(current_user)
    errors = {}
    for field in PREFERENCE_FIELDS:
        if field not in body:
            continue
        value = body[field]
        if field in LIST_PREFERENCE_FIELDS:
            if value in (None, ''):
                value = []
            if not isinstance(value, list):
                errors[field] = 'Expected a list.'
                continue
            if field == 'opportunity_types':
                allowed = set(OPPORTUNITY_TYPES) | {'scholarship'}
                invalid = [v for v in value if v not in allowed]
                if invalid:
                    errors[field] = f'Unknown types: {", ".join(map(str, invalid))}.'
                    continue
            setattr(preferences, field, json_dump(value))
        elif field == 'min_compensation':
            if value in (None, ''):
                setattr(preferences, field, None)
            else:
                try:
                    setattr(preferences, field, int(value))
                except (TypeError, ValueError):
                    errors[field] = 'Expected a whole number.'
        else:
            setattr(preferences, field, value)
    if errors:
        return _error('Some preferences could not be saved.', 422, errors=errors)
    if body.get('onboarding_completed'):
        preferences.onboarding_completed = True
    preferences.last_reviewed_at = datetime.utcnow()
    db.session.commit()
    record_audit(current_user.id, 'career.preferences_updated', 'candidate', current_user.id,
                 {'fields': [f for f in PREFERENCE_FIELDS if f in body]})
    return jsonify({'success': True, 'preferences': preferences.to_dict()})


@opportunities_bp.route('/career/matching/criteria', methods=['GET'])
def matching_criteria():
    return jsonify({'success': True, **criteria_document()})


@opportunities_bp.route('/career/matches', methods=['GET'])
@token_required
def matches(current_user):
    limit = min(60, max(1, int(request.args.get('limit') or 24)))
    data = evaluate_all_for_user(current_user, limit=limit, persist=True)
    return jsonify({
        'success': True,
        **data,
        'criteria': criteria_document(),
    })


@opportunities_bp.route('/career/matches/<kind>/<int:ref_id>', methods=['GET'])
@token_required
def match_detail(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    result = evaluate_opportunity(current_user, kind, ref_id)
    if not result:
        return _error('Opportunity not found or no longer open.', 404)
    return jsonify({'success': True, 'match': result})


@opportunities_bp.route('/career/matches/<kind>/<int:ref_id>/refresh', methods=['POST'])
@token_required
def refresh_match(current_user, kind, ref_id):
    if not _kind(kind):
        return _error('Unknown opportunity kind.', 400)
    result = evaluate_opportunity(current_user, kind, ref_id)
    if not result:
        return _error('Opportunity not found or no longer open.', 404)
    return jsonify({'success': True, 'match': result})


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------

@opportunities_bp.route('/career/evidence', methods=['GET'])
@token_required
def list_evidence(current_user):
    rows = CandidateEvidence.query.filter_by(user_id=current_user.id).order_by(
        CandidateEvidence.synced_at.desc()
    ).all()
    return jsonify({'success': True, 'items': [row.to_dict() for row in rows], 'total': len(rows)})


@opportunities_bp.route('/career/evidence', methods=['POST'])
@token_required
def create_evidence(current_user):
    body = _json_body()
    title = (body.get('title') or '').strip()
    evidence_type = (body.get('evidence_type') or '').strip()
    if not title:
        return _error('A title is required.')
    if evidence_type not in ('course', 'certificate', 'project', 'skill', 'assessment', 'achievement', 'volunteering'):
        return _error('Unsupported evidence type.')
    external_id = (body.get('external_id') or f'internal-{datetime.utcnow().timestamp()}').strip()
    existing = CandidateEvidence.query.filter_by(
        user_id=current_user.id, provider='internal', external_id=external_id,
    ).first()
    if existing:
        return _error('That evidence has already been recorded.', 409)
    issued_at = None
    if body.get('issued_at'):
        try:
            issued_at = datetime.fromisoformat(str(body['issued_at']).replace('Z', '+00:00')).replace(tzinfo=None)
        except ValueError:
            return _error('issued_at must be an ISO date.')
    row = CandidateEvidence(
        user_id=current_user.id,
        provider='internal',
        external_id=external_id,
        evidence_type=evidence_type,
        title=title[:300],
        description=body.get('description'),
        skills=json_dump(body.get('skills') or []),
        url=body.get('url'),
        verified=False,
        issued_at=issued_at,
    )
    db.session.add(row)
    db.session.commit()
    record_audit(current_user.id, 'evidence.created', 'candidate_evidence', row.id)
    return jsonify({'success': True, 'evidence': row.to_dict()}), 201


@opportunities_bp.route('/career/evidence/<int:evidence_id>', methods=['DELETE'])
@token_required
def delete_evidence(current_user, evidence_id):
    row = CandidateEvidence.query.filter_by(id=evidence_id, user_id=current_user.id).first()
    if not row:
        return _error('Evidence not found.', 404)
    db.session.delete(row)
    db.session.commit()
    record_audit(current_user.id, 'evidence.deleted', 'candidate_evidence', evidence_id)
    return jsonify({'success': True})


@opportunities_bp.route('/career/skill-gaps', methods=['GET'])
@token_required
def skill_gaps(current_user):
    from src.services.agent_service import _tool_skill_gaps
    result, workspace = _tool_skill_gaps(current_user)
    return jsonify({
        'success': True,
        'gaps': result.get('gaps', []),
        'workspace': workspace,
        'note': 'Gaps are requirements that appear in at least two of your strongest matches but are absent from your profile.',
    })


# ---------------------------------------------------------------------------
# Candidate career dashboard
# ---------------------------------------------------------------------------

def _profile_completeness(user):
    profile = JobSeekerProfile.query.filter_by(user_id=user.id).first()
    checks = {
        'name': bool(user.first_name and user.last_name),
        'professional title': bool(profile and profile.professional_title),
        'summary': bool(profile and profile.professional_summary and len(profile.professional_summary) > 60),
        'skills': bool(profile and json_load(profile.skills, [])),
        'experience': bool(profile and profile.years_of_experience),
        'education': bool(profile and profile.education_level),
        'location': bool(profile and (profile.preferred_location or profile.preferred_locations)),
        'work authorisation': bool(profile and profile.work_authorization),
    }
    completed = sum(1 for value in checks.values() if value)
    return {
        'percent': int(round(completed / len(checks) * 100)),
        'checks': [{'label': label, 'complete': value} for label, value in checks.items()],
        'missing': [label for label, value in checks.items() if not value],
    }


@opportunities_bp.route('/career/dashboard', methods=['GET'])
@token_required
def career_dashboard(current_user):
    if current_user.role not in ('job_seeker', 'admin'):
        return _error('The career workspace is available to candidates only.', 403)
    preferences = get_or_create_preferences(current_user)
    saved = discover_saved(current_user)
    counts = {}
    for match in OpportunityMatch.query.filter_by(user_id=current_user.id).all():
        counts[match.eligibility_status] = counts.get(match.eligibility_status, 0) + 1

    job_applications = Application.query.filter_by(applicant_id=current_user.id).count()
    scholarship_applications = ScholarshipApplication.query.filter_by(applicant_id=current_user.id).count()
    active_applications = (
        Application.query.filter(
            Application.applicant_id == current_user.id,
            Application.status.in_(['submitted', 'under_review', 'shortlisted', 'interview', 'assessment', 'offer']),
        ).count()
        + ScholarshipApplication.query.filter(
            ScholarshipApplication.applicant_id == current_user.id,
            ScholarshipApplication.status.in_(['pending', 'under_review', 'shortlisted', 'submitted']),
        ).count()
    )
    documents = CandidateDocument.query.filter_by(user_id=current_user.id).all()
    unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()

    strongest = OpportunityMatch.query.filter_by(
        user_id=current_user.id,
    ).filter(OpportunityMatch.eligibility_status != 'ineligible').order_by(
        OpportunityMatch.score.desc()
    ).limit(5).all()

    upcoming = []
    for match in OpportunityMatch.query.filter_by(user_id=current_user.id).all():
        _, opportunity = get_opportunity(match.opportunity_kind, match.opportunity_ref_id)
        if opportunity and opportunity.get('days_until_deadline') is not None:
            upcoming.append({
                'title': opportunity['title'],
                'organization': opportunity['organization'],
                'deadline': opportunity['deadline'],
                'days': opportunity['days_until_deadline'],
                'kind': match.opportunity_kind,
                'ref_id': match.opportunity_ref_id,
                'score': match.score,
                'eligibility': match.eligibility_status,
                'url': opportunity['url'],
            })
    upcoming.sort(key=lambda item: item['days'])

    return jsonify({
        'success': True,
        'profile_completeness': _profile_completeness(current_user),
        'onboarding': {
            'completed': preferences.onboarding_completed,
            'has_preferences': bool(preferences.target_roles or preferences.opportunity_types),
        },
        'matching': {
            'criteria_version': SCORING_VERSION,
            'counts': counts,
            'strongest': [match.to_dict() for match in strongest],
            'evaluated': sum(counts.values()),
        },
        'applications': {
            'total': job_applications + scholarship_applications,
            'active': active_applications,
        },
        'documents': {
            'total': len(documents),
            'drafts': sum(1 for d in documents if d.status == 'draft'),
            'approved': sum(1 for d in documents if d.status == 'approved'),
        },
        'saved': {'total': saved['total']},
        'notifications': {'unread': unread},
        'upcoming_deadlines': upcoming[:6],
    })
