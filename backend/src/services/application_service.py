"""Application preparation, submission and status tracking.

The service is deliberately strict about what counts as "submitted":
* an internal application becomes `submitted` only after the server creates the
  record and an approved document exists where the opportunity requires one;
* an external application can only be *recorded* as self-reported, with the user's
  own note or confirmation URL, and the UI must label it that way;
* every transition writes an `ApplicationStatusEvent` for an auditable timeline.
"""

from __future__ import annotations

from datetime import datetime

from src.models.application import Application
from src.models.job import Job
from src.models.notification import Notification
from src.models.opportunity_platform import (
    ApplicationStatusEvent,
    CandidateDocument,
    OpportunityMatch,
)
from src.models.scholarship import Scholarship, ScholarshipApplication
from src.models.user import EmployerProfile, User, db
from src.services.opportunity_service import (
    KIND_JOB,
    KIND_SCHOLARSHIP,
    job_is_open,
    json_dump,
    json_load,
    record_audit,
    scholarship_is_open,
    serialize_job,
    serialize_scholarship,
)

CANDIDATE_STATUSES = (
    'draft', 'preparing', 'ready_for_review', 'approved', 'submitted',
    'under_review', 'shortlisted', 'interview', 'assessment', 'offer',
    'accepted', 'rejected', 'withdrawn', 'archived',
)

STATUS_LABELS = {
    'draft': 'Draft',
    'preparing': 'Preparing',
    'ready_for_review': 'Ready for review',
    'approved': 'Approved to send',
    'submitted': 'Submitted',
    'under_review': 'Under review',
    'shortlisted': 'Shortlisted',
    'interview': 'Interview',
    'assessment': 'Assessment',
    'offer': 'Offer',
    'accepted': 'Accepted',
    'rejected': 'Not selected',
    'withdrawn': 'Withdrawn',
    'archived': 'Archived',
}

ALLOWED_TRANSITIONS = {
    'draft': {'preparing', 'withdrawn', 'archived'},
    'preparing': {'ready_for_review', 'draft', 'withdrawn'},
    'ready_for_review': {'approved', 'preparing', 'withdrawn'},
    'approved': {'submitted', 'ready_for_review', 'withdrawn'},
    'submitted': {'under_review', 'withdrawn', 'rejected'},
    'under_review': {'shortlisted', 'rejected', 'withdrawn'},
    'shortlisted': {'interview', 'assessment', 'rejected', 'withdrawn'},
    'interview': {'assessment', 'offer', 'rejected', 'withdrawn'},
    'assessment': {'offer', 'rejected', 'withdrawn'},
    'offer': {'accepted', 'rejected', 'withdrawn'},
    'accepted': {'archived'},
    'rejected': {'archived'},
    'withdrawn': {'archived'},
    'archived': set(),
}

EMPLOYER_STATUSES = {'under_review', 'shortlisted', 'interview', 'assessment', 'offer', 'rejected'}


class ApplicationError(ValueError):
    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.details = details or {}


def _opportunity_for(kind, ref_id):
    if kind == KIND_JOB:
        job = db.session.get(Job, ref_id)
        if not job:
            raise ApplicationError('Opportunity not found.', 404)
        return job, serialize_job(job)
    if kind == KIND_SCHOLARSHIP:
        scholarship = db.session.get(Scholarship, ref_id)
        if not scholarship:
            raise ApplicationError('Opportunity not found.', 404)
        return scholarship, serialize_scholarship(scholarship)
    raise ApplicationError('Unknown opportunity kind.')


def _application_model(kind):
    return Application if kind == KIND_JOB else ScholarshipApplication


def _event(kind, application_id, user_id, actor_id, from_status, to_status, note=None, metadata=None):
    event = ApplicationStatusEvent(
        application_kind=kind,
        application_id=application_id,
        user_id=user_id,
        actor_id=actor_id or user_id,
        from_status=from_status,
        to_status=to_status,
        note=note,
        metadata_json=json_dump(metadata or {}),
    )
    db.session.add(event)
    return event


def _notify_once(user_id, title, message, notification_type, data, related_application_id,
                 related_job_id=None, action_url=None):
    """Create a real, deduplicated in-app notification for a domain event."""
    from src.models.notification_preferences import NotificationPreference

    preferences = NotificationPreference.query.filter_by(user_id=user_id).first()
    if preferences and notification_type == 'application_status' and not preferences.application_status_push:
        return None
    marker = json_dump(data)
    duplicate = Notification.query.filter_by(
        user_id=user_id, notification_type=notification_type,
        related_application_id=related_application_id, data=marker,
    ).first()
    if duplicate:
        return duplicate
    notification = Notification(
        user_id=user_id, title=title[:200], message=message,
        notification_type=notification_type, data=marker,
        related_application_id=related_application_id,
        related_job_id=related_job_id,
        action_url=action_url, action_text='View application',
        priority='high' if notification_type == 'application_status' else 'normal',
        send_push=True,
    )
    db.session.add(notification)
    return notification


def _notify_employer_of_submission(application, opportunity_record, kind):
    """Notify only the people who actually own the opportunity."""
    if kind != KIND_JOB:
        return
    recipients = set()
    if opportunity_record.posted_by:
        recipients.add(opportunity_record.posted_by)
    if opportunity_record.company_id:
        for profile in EmployerProfile.query.filter_by(company_id=opportunity_record.company_id).all():
            recipients.add(profile.user_id)
    applicant_name = 'A candidate'
    applicant = db.session.get(User, application.applicant_id)
    if applicant:
        applicant_name = f'{applicant.first_name or ""} {applicant.last_name or ""}'.strip() or applicant.name or 'A candidate'
    for user_id in recipients:
        _notify_once(
            user_id=user_id,
            title='New application received',
            message=f'{applicant_name} submitted an application for {opportunity_record.title}.',
            notification_type='application_submitted',
            data={'kind': kind, 'application_id': application.id, 'event': 'submitted'},
            related_application_id=application.id, related_job_id=opportunity_record.id,
            action_url='/employer/applications',
        )


def _notify_candidate_of_status(application, kind, from_status, new_status, note):
    title = f'Application update: {STATUS_LABELS.get(new_status, new_status)}'
    message = f'Your application moved from {STATUS_LABELS.get(from_status, from_status)} to {STATUS_LABELS.get(new_status, new_status)}.'
    if note:
        message += f' Note from the employer: {note}'
    _notify_once(
        user_id=application.applicant_id, title=title, message=message,
        notification_type='application_status',
        data={'kind': kind, 'application_id': application.id, 'from': from_status, 'to': new_status},
        related_application_id=application.id,
        related_job_id=application.job_id if kind == KIND_JOB else None,
        action_url=f'/career/applications/{kind}/{application.id}',
    )


def _serialize_application(app, kind, opportunity, documents=None, timeline=None):
    return {
        'id': app.id,
        'kind': kind,
        'status': app.status,
        'status_label': STATUS_LABELS.get(app.status, app.status.replace('_', ' ').title()),
        'created_at': app.created_at.isoformat() if app.created_at else None,
        'updated_at': app.updated_at.isoformat() if app.updated_at else None,
        'opportunity': {
            'id': opportunity.get('id'),
            'kind': kind,
            'ref_id': opportunity.get('ref_id'),
            'title': opportunity.get('title'),
            'organization': opportunity.get('organization'),
            'deadline': opportunity.get('deadline'),
            'url': opportunity.get('url'),
            'apply': opportunity.get('apply'),
        },
        'content': {
            'cover_letter': getattr(app, 'cover_letter', None) or getattr(app, 'personal_statement', None),
            'resume_url': getattr(app, 'resume_url', None),
            'additional_documents': json_load(getattr(app, 'additional_documents', None), []),
            'custom_responses': json_load(getattr(app, 'custom_responses', None), {}),
            'portfolio_url': getattr(app, 'portfolio_url', None),
        },
        'documents': documents or [],
        'timeline': timeline or [],
        'channel': getattr(app, 'source', None),
        'match_score': getattr(app, 'match_score', None),
    }


def timeline_for(kind, application_id):
    rows = ApplicationStatusEvent.query.filter_by(
        application_kind=kind, application_id=application_id,
    ).order_by(ApplicationStatusEvent.created_at.asc()).all()
    return [row.to_dict() for row in rows]


def list_candidate_applications(user, status=None):
    items = []
    for app in Application.query.filter_by(applicant_id=user.id).order_by(Application.updated_at.desc()).all():
        job = db.session.get(Job, app.job_id)
        if not job:
            continue
        if status and app.status != status:
            continue
        items.append(_serialize_application(app, KIND_JOB, serialize_job(job)))
    for app in ScholarshipApplication.query.filter_by(applicant_id=user.id).order_by(ScholarshipApplication.updated_at.desc()).all():
        scholarship = db.session.get(Scholarship, app.scholarship_id)
        if not scholarship:
            continue
        if status and app.status != status:
            continue
        items.append(_serialize_application(app, KIND_SCHOLARSHIP, serialize_scholarship(scholarship)))
    items.sort(key=lambda item: item['updated_at'] or '', reverse=True)
    counts = {}
    for item in items:
        counts[item['status']] = counts.get(item['status'], 0) + 1
    return {'items': items, 'total': len(items), 'counts': counts}


def get_candidate_application(user, kind, application_id):
    model = _application_model(kind)
    app = model.query.filter_by(id=application_id).first()
    if not app:
        raise ApplicationError('Application not found.', 404)
    owner = app.applicant_id if hasattr(app, 'applicant_id') else app.user_id
    if owner != user.id:
        raise ApplicationError('Application not found.', 404)
    opportunity = _opportunity_for(kind, app.job_id if kind == KIND_JOB else app.scholarship_id)[1]
    documents = CandidateDocument.query.filter_by(
        user_id=user.id,
        opportunity_kind=kind,
        opportunity_ref_id=(app.job_id if kind == KIND_JOB else app.scholarship_id),
    ).order_by(CandidateDocument.version.desc()).all()
    return _serialize_application(
        app, kind, opportunity,
        documents=[d.to_dict(include_content=False) for d in documents],
        timeline=timeline_for(kind, app.id),
    )


def _match_score(user, kind, ref_id):
    row = OpportunityMatch.query.filter_by(
        user_id=user.id, opportunity_kind=kind, opportunity_ref_id=ref_id,
    ).first()
    return row.score if row else None


def _latest_approved_document(user, kind, ref_id, document_type):
    return CandidateDocument.query.filter_by(
        user_id=user.id,
        opportunity_kind=kind,
        opportunity_ref_id=ref_id,
        document_type=document_type,
        status='approved',
    ).order_by(CandidateDocument.version.desc()).first()


def create_or_update_draft(user, kind, ref_id, data, transition=None):
    model = _application_model(kind)
    opportunity_record, opportunity = _opportunity_for(kind, ref_id)
    open_check = job_is_open(opportunity_record) if kind == KIND_JOB else scholarship_is_open(opportunity_record)
    if not open_check:
        raise ApplicationError('This opportunity is closed.', 409)

    id_field = 'job_id' if kind == KIND_JOB else 'scholarship_id'
    app = model.query.filter_by(
        applicant_id=user.id, **{id_field: ref_id},
    ).order_by(model.id.desc()).first()

    creating = False
    if not app:
        creating = True
        app = model(applicant_id=user.id, **{id_field: ref_id}, status='draft')
        db.session.add(app)
        db.session.flush()

    if app.status in ('submitted', 'under_review', 'shortlisted', 'interview', 'assessment', 'offer', 'accepted', 'rejected'):
        raise ApplicationError('A submitted application can no longer be edited here.', 409)

    if 'cover_letter' in data:
        app.cover_letter = data.get('cover_letter')
    if kind == KIND_SCHOLARSHIP:
        for field in ('personal_statement', 'academic_achievements', 'extracurricular_activities', 'financial_need_statement'):
            if field in data:
                setattr(app, field, data.get(field))
        if 'essay_responses' in data:
            app.essay_responses = json_dump(data.get('essay_responses'))
    if 'resume_url' in data:
        app.resume_url = data.get('resume_url')
    if 'portfolio_url' in data:
        app.portfolio_url = data.get('portfolio_url')
    if 'additional_documents' in data:
        app.additional_documents = json_dump(data.get('additional_documents') or [])
    if 'custom_responses' in data:
        app.custom_responses = json_dump(data.get('custom_responses') or {})

    app.match_score = _match_score(user, kind, ref_id)
    previous = app.status

    requested = transition or data.get('status')
    if requested:
        if requested not in ('preparing', 'ready_for_review', 'approved', 'draft'):
            raise ApplicationError('Drafts can only move to preparing, ready for review or approved.', 422)
        if requested not in ALLOWED_TRANSITIONS.get(app.status, set()) and requested != app.status:
            raise ApplicationError(
                f'Cannot move an application from {app.status} to {requested}.', 422,
            )
        app.status = requested

    if creating:
        _event(kind, app.id, user.id, user.id, None, app.status or 'draft',
               metadata={'created': True, 'channel': 'internal'})
    elif requested and requested != previous:
        _event(kind, app.id, user.id, user.id, previous, app.status)

    db.session.commit()
    result = _serialize_application(
        app, kind, opportunity,
        documents=[d.to_dict(include_content=False) for d in CandidateDocument.query.filter_by(
            user_id=user.id, opportunity_kind=kind, opportunity_ref_id=ref_id,
        ).all()],
        timeline=timeline_for(kind, app.id),
    )
    return result


def submit_application(user, kind, ref_id, data):
    model = _application_model(kind)
    opportunity_record, opportunity = _opportunity_for(kind, ref_id)
    open_check = job_is_open(opportunity_record) if kind == KIND_JOB else scholarship_is_open(opportunity_record)
    if not open_check:
        raise ApplicationError('This opportunity is already closed.', 409)

    apply_info = opportunity.get('apply') or {}
    if apply_info.get('mode') == 'external':
        raise ApplicationError(
            'This opportunity is applied for on the provider’s website. '
            'AfriTech Bridge cannot submit it for you; record your external application with your own confirmation.',
            409,
            {'external': True, 'apply_url': apply_info.get('url'), 'instructions': apply_info.get('instructions')},
        )

    requires_resume = apply_info.get('requires_resume', True)
    requires_cover_letter = apply_info.get('requires_cover_letter', False)
    approved_cv = _latest_approved_document(user, kind, ref_id, 'cv')
    approved_letter = _latest_approved_document(user, kind, ref_id, 'cover_letter')
    missing = []
    if requires_resume and not approved_cv:
        missing.append('an approved CV')
    if requires_cover_letter and not approved_letter:
        missing.append('an approved cover letter')
    if missing:
        raise ApplicationError(
            'Before submitting, approve ' + ' and '.join(missing) + '. Drafts are never sent.',
            422,
            {'missing_documents': missing},
        )

    id_field = 'job_id' if kind == KIND_JOB else 'scholarship_id'
    app = model.query.filter_by(applicant_id=user.id, **{id_field: ref_id}).order_by(model.id.desc()).first()
    if not app:
        app = model(applicant_id=user.id, **{id_field: ref_id}, status='draft')
        db.session.add(app)
        db.session.flush()

    if app.status in ('submitted', 'under_review', 'shortlisted', 'interview', 'assessment', 'offer', 'accepted'):
        raise ApplicationError('This application has already been submitted.', 409)

    app.status = 'submitted'
    app.source = 'afritech_bridge'
    if approved_cv:
        app.resume_url = approved_cv.file_url or f'/api/career/documents/{approved_cv.id}/download'
    if approved_letter and hasattr(app, 'cover_letter'):
        app.cover_letter = approved_letter.plain_text
    if data.get('custom_responses'):
        app.custom_responses = json_dump(data['custom_responses'])
    if data.get('additional_documents'):
        app.additional_documents = json_dump(data['additional_documents'])
    app.match_score = _match_score(user, kind, ref_id)

    previous = app.status
    _event(kind, app.id, user.id, user.id, previous, 'submitted', note='Submitted inside AfriTech Bridge',
           metadata={'channel': 'internal', 'cv_document_id': approved_cv.id if approved_cv else None})

    if kind == KIND_JOB:
        opportunity_record.application_count = (opportunity_record.application_count or 0) + 1
        _notify_employer_of_submission(app, opportunity_record, kind)
    else:
        _notify_once(
            user_id=user.id, title='Scholarship application recorded',
            message=f'Your application for {opportunity_record.title} was recorded in AfriTech Bridge.',
            notification_type='application_submitted',
            data={'kind': kind, 'application_id': app.id, 'event': 'submitted'},
            related_application_id=app.id,
            action_url=f'/career/applications/{kind}/{app.id}',
        )
    db.session.commit()

    record_audit(user.id, 'application.submitted', 'application', app.id, {'kind': kind, 'ref_id': ref_id})
    return _serialize_application(app, kind, opportunity, timeline=timeline_for(kind, app.id))


def record_external_submission(user, kind, ref_id, evidence_url=None, note=None):
    """Record a self-reported external application — never presented as verified."""
    if not evidence_url and not note:
        raise ApplicationError(
            'Add a confirmation link or a short note so the record is clearly your own attestation.',
            422,
        )
    model = _application_model(kind)
    opportunity_record, opportunity = _opportunity_for(kind, ref_id)
    is_open = job_is_open(opportunity_record) if kind == KIND_JOB else scholarship_is_open(opportunity_record)
    if not is_open:
        raise ApplicationError('This opportunity is closed.', 409)

    id_field = 'job_id' if kind == KIND_JOB else 'scholarship_id'
    app = model.query.filter_by(applicant_id=user.id, **{id_field: ref_id}).order_by(model.id.desc()).first()
    if not app:
        app = model(applicant_id=user.id, **{id_field: ref_id}, status='draft')
        db.session.add(app)
        db.session.flush()

    previous = app.status
    if previous not in ('draft', 'preparing', 'ready_for_review', 'approved', 'submitted'):
        raise ApplicationError('This application cannot be marked as externally submitted.', 409)

    app.status = 'submitted'
    app.source = 'external_self_reported'
    _event(
        kind, app.id, user.id, user.id, previous, 'submitted',
        note=note,
        metadata={
            'channel': 'external',
            'self_reported': True,
            'evidence_url': evidence_url,
            'verified': False,
        },
    )
    if kind == KIND_JOB:
        opportunity_record.application_count = (opportunity_record.application_count or 0) + 1
    _notify_once(
        user_id=user.id, title='External application recorded',
        message=(f'You recorded your own application for {opportunity_record.title}. '
                 'This is a self-reported record; the employer has not been notified by AfriTech Bridge.'),
        notification_type='application_submitted',
        data={'kind': kind, 'application_id': app.id, 'event': 'external_self_reported', 'verified': False},
        related_application_id=app.id, related_job_id=None,
        action_url=f'/career/applications/{kind}/{app.id}',
    )
    db.session.commit()
    record_audit(user.id, 'application.external_recorded', 'application', app.id, {'kind': kind})
    result = _serialize_application(app, kind, opportunity, timeline=timeline_for(kind, app.id))
    result['self_reported'] = True
    return result


def withdraw_application(user, kind, application_id, reason=None):
    model = _application_model(kind)
    app = model.query.filter_by(id=application_id, applicant_id=user.id).first()
    if not app:
        raise ApplicationError('Application not found.', 404)
    if 'withdrawn' not in ALLOWED_TRANSITIONS.get(app.status, set()):
        raise ApplicationError(f'Cannot withdraw an application in status {app.status}.', 409)
    previous = app.status
    app.status = 'withdrawn'
    _event(kind, app.id, user.id, user.id, previous, 'withdrawn', note=reason)
    if kind == KIND_JOB:
        opportunity_record, _ = _opportunity_for(kind, app.job_id)
        recipients = {opportunity_record.posted_by} if opportunity_record.posted_by else set()
        for profile in EmployerProfile.query.filter_by(company_id=opportunity_record.company_id).all():
            recipients.add(profile.user_id)
        for recipient_id in recipients:
            _notify_once(
                user_id=recipient_id, title='Candidate withdrew an application',
                message=f'A candidate withdrew their application for {opportunity_record.title}.',
                notification_type='application_status',
                data={'kind': kind, 'application_id': app.id, 'from': previous, 'to': 'withdrawn'},
                related_application_id=app.id, related_job_id=app.job_id,
                action_url='/employer/applications',
            )
    db.session.commit()
    return {'id': app.id, 'kind': kind, 'status': 'withdrawn'}


def transition_status(user, kind, application_id, new_status, note=None, employer=False):
    model = _application_model(kind)
    app = model.query.filter_by(id=application_id).first()
    if not app:
        raise ApplicationError('Application not found.', 404)

    if not employer:
        if app.applicant_id != user.id:
            raise ApplicationError('Application not found.', 404)
        allowed = ALLOWED_TRANSITIONS.get(app.status, set())
        if new_status not in allowed:
            raise ApplicationError(f'Candidates cannot move an application from {app.status} to {new_status}.', 422)
    else:
        if kind != KIND_JOB:
            raise ApplicationError('Scholarship decisions are managed by the provider.', 400)
        job = db.session.get(Job, app.job_id)
        if not job:
            raise ApplicationError('Job not found.', 404)
        if user.role == 'employer':
            employer_profile = EmployerProfile.query.filter_by(user_id=user.id).first()
            owns_company = bool(
                employer_profile
                and employer_profile.company_id
                and job.company_id == employer_profile.company_id
            )
            posted_job = job.posted_by == user.id
            if not (owns_company or posted_job):
                raise ApplicationError('You can only update applications for your own company.', 403)
        if new_status not in EMPLOYER_STATUSES:
            raise ApplicationError('Unsupported employer status.', 422)
        allowed = ALLOWED_TRANSITIONS.get(app.status, set())
        if new_status not in allowed:
            raise ApplicationError(f'Cannot move an application from {app.status} to {new_status}.', 422)

    previous = app.status
    app.status = new_status
    if note is not None:
        app.employer_notes = note
    app.reviewed_at = datetime.utcnow()
    _event(kind, app.id, app.applicant_id, user.id, previous, new_status, note=note,
           metadata={'by': 'employer' if employer else 'candidate'})
    if employer and new_status != previous:
        _notify_candidate_of_status(app, kind, previous, new_status, note)
    db.session.commit()
    record_audit(user.id, 'application.status_changed', 'application', app.id,
                 {'from': previous, 'to': new_status, 'employer': employer})
    return {'id': app.id, 'kind': kind, 'status': new_status, 'previous': previous}


def employer_applications(user, job_id=None, status=None):
    from sqlalchemy import or_

    employer_profile = EmployerProfile.query.filter_by(user_id=user.id).first()
    filters = [Job.posted_by == user.id]
    if employer_profile and employer_profile.company_id:
        filters.append(Job.company_id == employer_profile.company_id)

    query = Job.query.filter(or_(*filters))
    if job_id:
        query = query.filter(Job.id == job_id)
    jobs = {job.id: job for job in query.all()}
    if not jobs:
        return {'items': [], 'total': 0, 'jobs': []}

    app_query = Application.query.filter(Application.job_id.in_(list(jobs.keys())))
    if status:
        app_query = app_query.filter(Application.status == status)
    items = []
    for app in app_query.order_by(Application.created_at.desc()).all():
        job = jobs[app.job_id]
        items.append({
            'id': app.id,
            'kind': KIND_JOB,
            'status': app.status,
            'status_label': STATUS_LABELS.get(app.status, app.status),
            'applicant_id': app.applicant_id,
            'job': {'id': job.id, 'title': job.title},
            'match_score': app.match_score,
            'created_at': app.created_at.isoformat() if app.created_at else None,
            'timeline': timeline_for(KIND_JOB, app.id),
        })
    return {
        'items': items,
        'total': len(items),
        'jobs': [{'id': job.id, 'title': job.title, 'applications': sum(1 for i in items if i['job']['id'] == job.id)} for job in jobs.values()],
    }


def application_stats(user):
    data = list_candidate_applications(user)
    counts = data['counts']
    active = sum(counts.get(s, 0) for s in ('submitted', 'under_review', 'shortlisted', 'interview', 'assessment', 'offer'))
    return {
        'total': data['total'],
        'active': active,
        'drafts': counts.get('draft', 0) + counts.get('preparing', 0) + counts.get('ready_for_review', 0),
        'interviews': counts.get('interview', 0),
        'offers': counts.get('offer', 0) + counts.get('accepted', 0),
        'counts': counts,
    }
