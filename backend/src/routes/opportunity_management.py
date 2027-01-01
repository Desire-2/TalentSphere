"""Employer/admin authoring for all 16 opportunity types.

The existing ``/api/jobs`` route remains untouched for the classic job form. This
route powers the unified opportunity composer, which validates category-specific
fields before anything can be published.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request

from src.models.company import Company
from src.models.job import Job, JobCategory, OPPORTUNITY_TYPES
from src.models.scholarship import Scholarship, ScholarshipCategory
from src.models.user import EmployerProfile, db
from src.routes.auth import role_required, token_required
from src.services.opportunity_ai_service import extract_opportunity_draft
from src.services.opportunity_source_service import (
    extract_upload_text,
    fetch_url_text,
    joined_source_text,
)
from src.services.opportunity_service import (
    _text,
    category_field_schema,
    cross_field_warnings,
    parse_string_list,
    record_audit,
    serialize_job,
    serialize_scholarship,
    validate_opportunity_payload,
)

opportunity_management_bp = Blueprint('opportunity_management', __name__, url_prefix='/api/career/opportunities')

EMPLOYMENT_TYPE_BY_OPPORTUNITY = {
    'full_time_job': 'full-time',
    'part_time_job': 'part-time',
    'remote_job': 'full-time',
    'contract_job': 'contract',
    'temporary_job': 'temporary',
    'internship': 'internship',
    'graduate_program': 'full-time',
    'fellowship': 'contract',
    'grant': 'contract',
    'competition': 'contract',
    'hackathon': 'contract',
    'volunteering': 'contract',
    'apprenticeship': 'contract',
    'freelance': 'freelance',
    'training': 'contract',
    'entrepreneurship': 'contract',
    'research': 'contract',
    'mentorship': 'contract',
    'exchange_program': 'contract',
    'award': 'contract',
    'event': 'contract',
    'tender': 'contract',
    'partnership': 'contract',
    'other': 'contract',
}


def _error(message, status=400, **extra):
    payload = {'success': False, 'message': message}
    payload.update(extra)
    return jsonify(payload), status


def _slugify(value):
    value = re.sub(r'[^a-z0-9]+', '-', (value or '').lower()).strip('-')
    return value[:180] or 'opportunity'


def _unique_slug(title, organisation):
    base = _slugify(f'{title}-{organisation}')
    slug = base
    counter = 1
    while Job.query.filter_by(slug=slug).first():
        slug = f'{base}-{counter}'
        counter += 1
    return slug


def _default_job_category():
    """Return a category for composer-created jobs, creating a General one if needed.

    The unified opportunity composer only needs the code-managed type taxonomy;
    it does not require admins to have seeded the legacy job_categories table.
    """
    category = JobCategory.query.order_by(JobCategory.id).first()
    if category:
        return category
    category = JobCategory(
        name='General',
        slug='general',
        description='General opportunities',
        is_active=True,
    )
    db.session.add(category)
    db.session.flush()
    return category


def _job_state(job):
    """The composer-shaped view of a stored job.

    `update_opportunity` merges the request body over this, so a partial update
    (for example a status change from the opportunity list) keeps every field it
    did not mention instead of blanking them.
    """
    details = json.loads(job.details_json) if job.details_json else {}
    return {
        'title': job.title,
        'description': job.description,
        'summary': job.summary,
        'opportunity_type': job.opportunity_type,
        'employment_type': job.employment_type,
        'experience_level': job.experience_level,
        'location_type': job.location_type,
        'city': job.city,
        'state': job.state,
        'country': job.country,
        'education_requirement': job.education_requirement,
        'years_experience_min': job.years_experience_min,
        'required_skills': parse_string_list(job.required_skills),
        'preferred_skills': parse_string_list(job.preferred_skills),
        'compensation': {
            'min': job.salary_min,
            'max': job.salary_max,
            'currency': job.salary_currency,
            'period': job.salary_period,
        },
        'apply': {
            'mode': job.application_type or 'internal',
            'url': job.application_url,
            'email': job.application_email,
            'instructions': job.application_instructions,
            'requires_resume': bool(job.requires_resume),
            'requires_cover_letter': bool(job.requires_cover_letter),
            'requires_portfolio': bool(job.requires_portfolio),
        },
        'application_deadline': job.application_deadline.isoformat() if job.application_deadline else None,
        'expires_at': job.expires_at.isoformat() if job.expires_at else None,
        'source_url': job.source_url,
        'status': job.status,
        'details': details,
    }


def _parse_datetime(value):
    if not value:
        return None
    try:
        if 'T' in str(value):
            return datetime.fromisoformat(str(value).replace('Z', '+00:00')).replace(tzinfo=None)
        return datetime.fromisoformat(f'{value}T23:59:59')
    except ValueError:
        raise ValueError('Dates must be ISO formatted (YYYY-MM-DD or full ISO datetime).')


def _company_for(user, data):
    if user.role == 'external_admin' or data.get('job_source') == 'external':
        if not data.get('external_company_name'):
            raise ValueError('External opportunities need an external_company_name.')
        return None, data.get('external_company_name')

    company_id = data.get('company_id')
    if not company_id:
        profile = EmployerProfile.query.filter_by(user_id=user.id).first()
        company_id = profile.company_id if profile else None
    if not company_id:
        raise ValueError('Complete your company profile before publishing an opportunity.')
    company = db.session.get(Company, company_id)
    if not company:
        raise ValueError('Company not found.')
    if user.role == 'employer':
        profile = EmployerProfile.query.filter_by(user_id=user.id).first()
        if not profile or profile.company_id != company.id:
            raise PermissionError('You can only publish opportunities for your own company.')
    return company, company.name


@opportunity_management_bp.route('/ai-draft', methods=['POST'])
@token_required
@role_required('employer', 'admin', 'external_admin')
def ai_draft_opportunity(current_user):
    """Extract a draft from pasted text, a public URL and/or a document upload.

    PDFs, DOCX and images (with OCR for scans) are converted to bounded plain
    text before the AI call. The AI never fetches a URL itself and its output is
    always held as a reviewable suggestion.
    """
    is_multipart = request.content_type and request.content_type.startswith('multipart/form-data')
    body = {} if is_multipart else (request.get_json(silent=True) or {})
    pasted_text = (body.get('text') or body.get('description') or request.form.get('text') or '').strip()
    source_url = (body.get('source_url') or request.form.get('source_url') or '').strip() or None
    fetched_url = (body.get('url') or request.form.get('url') or '').strip() or None
    if source_url and len(source_url) > 2000:
        return _error('Source URL is too long.', 422)

    sources = []
    extraction = {'sources': []}
    if pasted_text:
        sources.append({'label': 'Pasted text', 'text': pasted_text[:12000]})
        extraction['sources'].append({'kind': 'text', 'char_count': len(pasted_text)})
    if fetched_url:
        try:
            fetched = fetch_url_text(fetched_url)
        except ValueError as exc:
            return _error(str(exc), 422)
        sources.append({
            'label': f'Text from {fetched["source_url"]}',
            'text': fetched['text'],
        })
        extraction['sources'].append({
            'kind': 'url',
            'url': fetched['source_url'],
            'content_type': fetched['content_type'],
            'char_count': fetched['char_count'],
            'truncated': fetched['truncated'],
        })
        source_url = source_url or fetched['source_url']
    uploaded = request.files.get('document') if is_multipart else None
    if uploaded and uploaded.filename:
        try:
            document = extract_upload_text(uploaded)
        except ValueError as exc:
            return _error(str(exc), 422)
        sources.append({'label': f'Document {document["filename"]}', 'text': document['text']})
        extraction['sources'].append({
            'kind': 'document',
            'filename': document['filename'],
            'char_count': document['char_count'],
            'truncated': document['truncated'],
            'method': document.get('method', 'text'),
            'ocr_pages': document.get('ocr_pages', 0),
            'confidence': document.get('confidence'),
        })

    if sum(len(source['text']) for source in sources) < 20:
        return _error('Provide at least 20 characters of text, a readable URL, or a PDF/DOCX/image document.', 422)
    raw_text = joined_source_text(sources)

    requested_type = (
        body.get('opportunity_type') or request.form.get('opportunity_type') or ''
    ).strip() or None
    if requested_type and requested_type not in set(OPPORTUNITY_TYPES) | {'scholarship'}:
        return _error('Unknown opportunity type.', 422, errors={'opportunity_type': 'Unknown opportunity type.'})
    focus_fields = body.get('focus_fields') or request.form.get('focus_fields')
    if isinstance(focus_fields, str):
        focus_fields = [part.strip() for part in focus_fields.split(',') if part.strip()]
    if not isinstance(focus_fields, list) or not focus_fields:
        focus_fields = None
    else:
        focus_fields = [str(field) for field in focus_fields[:40]]

    try:
        draft = extract_opportunity_draft(
            raw_text,
            source_url=source_url,
            opportunity_type=requested_type,
            focus_fields=focus_fields,
        )
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception as exc:
        return _error(f'Could not generate a draft: {exc}', 500)

    opp_type = draft.get('opportunity_type')
    schema = category_field_schema(opp_type) if opp_type else None
    return jsonify({
        'success': True,
        'draft': draft,
        'schema': schema,
        'extraction': {
            **extraction,
            'method': draft.get('extraction_method', 'ai'),
            'requested_type': requested_type,
            'focus_fields': focus_fields,
        },
        'disclaimer': (
            'AI-extracted suggestions only. Verify every field (deadlines, pay, requirements, links) '
            'before publishing. Nothing is published automatically.'
        ),
    })


def _apply_payload(job, data, user):
    opportunity_type = data.get('opportunity_type') or job.opportunity_type or 'full_time_job'
    if opportunity_type not in OPPORTUNITY_TYPES:
        raise ValueError('Choose a valid opportunity type. Scholarships use the scholarship endpoint.')

    details = data.get('details') or {}
    payload = dict(data)
    if payload.get('status') is None:
        # Existing drafts may stay incomplete while edited; a brand-new
        # record without an explicit draft status must satisfy the full
        # category schema (the route stores it as a draft only after checks).
        payload['status'] = (job.status or 'draft') if getattr(job, 'id', None) is not None else None
    payload.setdefault('employment_type', EMPLOYMENT_TYPE_BY_OPPORTUNITY[opportunity_type])
    payload.setdefault('experience_level', 'entry')
    validation = validate_opportunity_payload(payload, opportunity_type)
    if validation['errors']:
        return validation['errors']

    details = validation['details']
    job.opportunity_type = opportunity_type
    job.details_json = json.dumps(details, ensure_ascii=False)
    job.title = data['title'].strip()
    job.description = data['description'].strip()
    job.summary = (data.get('summary') or '').strip() or None
    job.employment_type = payload['employment_type']
    job.experience_level = payload['experience_level']
    job.location_type = data.get('location_type') or ('remote' if opportunity_type == 'remote_job' else 'on-site')
    job.is_remote = job.location_type == 'remote'
    job.city = data.get('city')
    job.state = data.get('state')
    job.country = data.get('country')
    job.education_requirement = data.get('education_requirement')
    job.years_experience_min = data.get('years_experience_min') or 0
    job.required_skills = json.dumps(parse_string_list(data.get('required_skills')), ensure_ascii=False)
    job.preferred_skills = json.dumps(parse_string_list(data.get('preferred_skills')), ensure_ascii=False)

    compensation = data.get('compensation') or {}
    job.salary_min = compensation.get('min') or data.get('salary_min')
    job.salary_max = compensation.get('max') or data.get('salary_max')
    job.salary_currency = (compensation.get('currency') or data.get('salary_currency') or 'USD')[:3]
    job.salary_period = compensation.get('period') or data.get('salary_period') or 'yearly'

    apply_info = data.get('apply') or {}
    job.application_type = apply_info.get('mode') or data.get('application_type') or 'internal'
    job.application_url = apply_info.get('url') or data.get('application_url')
    job.application_email = apply_info.get('email') or data.get('application_email')
    job.application_instructions = apply_info.get('instructions') or data.get('application_instructions')
    job.requires_resume = apply_info.get('requires_resume', data.get('requires_resume', True))
    job.requires_cover_letter = apply_info.get('requires_cover_letter', data.get('requires_cover_letter', False))
    job.requires_portfolio = apply_info.get('requires_portfolio', data.get('requires_portfolio', False))
    if job.application_type == 'external' and not job.application_url:
        return {'apply.url': 'An application URL is required for external applications.'}
    if job.application_type == 'email' and not job.application_email:
        return {'apply.email': 'An application email is required for email applications.'}

    job.application_deadline = _parse_datetime(data.get('application_deadline'))
    job.expires_at = _parse_datetime(data.get('expires_at'))
    return {}


# ---------------------------------------------------------------------------
# Scholarships (the second kind of opportunity)
# ---------------------------------------------------------------------------

def _scholarship_category(data):
    category_id = data.get('scholarship_category_id') or data.get('category_id')
    if category_id:
        category = db.session.get(ScholarshipCategory, category_id)
        return category, None
    category = (
        ScholarshipCategory.query.filter_by(is_active=True)
        .order_by(ScholarshipCategory.display_order, ScholarshipCategory.id).first()
        or ScholarshipCategory.query.first()
    )
    return category, None if category else 'Create a scholarship category before publishing scholarships.'


def _scholarship_from_payload(data, details, deadline, company, source, status, existing=None):
    """Build or update a Scholarship from the unified composer payload.

    Column-backed fields (study level, funding type, GPA, age, duration) are
    written to their columns *and* kept inside details_json, so every reader —
    the composer, discovery filters and the detail page — sees one shape.
    """
    compensation = data.get('compensation') or {}
    apply_info = data.get('apply') or {}
    apply_mode = apply_info.get('mode') or data.get('application_type') or 'external'
    application_url = apply_info.get('url') or data.get('application_url')
    application_email = apply_info.get('email') or data.get('application_email')
    if apply_mode == 'external' and not application_url:
        raise ValueError('An application URL is required for external applications.')
    if apply_mode == 'email' and not application_email:
        raise ValueError('An application email is required for email applications.')

    def detail(key, default=None):
        return details.get(key) if details.get(key) not in (None, '', []) else default

    scholarship = existing or Scholarship()
    if existing is None:
        scholarship.slug = 'pending'
        scholarship.scholarship_source = source

    scholarship.organization_id = company.id if company else None
    scholarship.title = _text(data.get('title'))
    scholarship.description = _text(data.get('description'))
    scholarship.summary = _text(data.get('summary')) or None
    scholarship.scholarship_type = _text(data.get('scholarship_type')) or 'scholarship'
    scholarship.study_level = _text(data.get('study_level')) or _text(detail('study_level')) or None
    scholarship.field_of_study = _text(data.get('field_of_study')) or _text(detail('field_of_study')) or None
    scholarship.location_type = _text(data.get('location_type')) or 'any'
    scholarship.country = _text(data.get('country')) or None
    scholarship.city = _text(data.get('city')) or None
    scholarship.state = _text(data.get('state')) or None
    scholarship.amount_min = compensation.get('min') or data.get('amount_min')
    scholarship.amount_max = compensation.get('max') or data.get('amount_max')
    scholarship.currency = (compensation.get('currency') or data.get('currency') or 'USD')[:3]
    scholarship.funding_type = _text(detail('funding_type')) or 'full'
    scholarship.renewable = bool(detail('renewable', False))
    try:
        scholarship.duration_years = int(detail('duration_years') or 1)
    except (TypeError, ValueError):
        scholarship.duration_years = 1
    try:
        scholarship.min_gpa = float(detail('min_gpa')) if detail('min_gpa') not in (None, '') else None
    except (TypeError, ValueError):
        scholarship.min_gpa = None
    try:
        scholarship.max_age = int(detail('max_age')) if detail('max_age') not in (None, '') else None
    except (TypeError, ValueError):
        scholarship.max_age = None
    eligible_countries = detail('eligible_countries')
    if eligible_countries:
        scholarship.nationality_requirements = json.dumps(eligible_countries, ensure_ascii=False)
    required_documents = detail('required_documents')
    if required_documents:
        scholarship.required_documents = json.dumps(required_documents, ensure_ascii=False)

    scholarship.application_deadline = deadline
    scholarship.application_type = apply_mode
    scholarship.application_url = application_url
    scholarship.application_email = application_email
    scholarship.application_instructions = _text(apply_info.get('instructions')) or None
    scholarship.status = status
    scholarship.is_active = status == 'published'
    scholarship.details_json = json.dumps(details, ensure_ascii=False)
    return scholarship


def _create_scholarship(current_user, data):
    payload = dict(data)
    if current_user.role == 'external_admin' and not payload.get('external_company_name'):
        payload['external_company_name'] = payload.get('external_organization_name')
    company, organisation = _company_for(current_user, payload)

    validation = validate_opportunity_payload(payload, 'scholarship', kind='scholarship')
    errors = dict(validation['errors'])
    deadline = _parse_datetime(payload.get('application_deadline') or payload.get('deadline'))
    if not deadline:
        errors['application_deadline'] = 'Application deadline is required.'
    if errors:
        return _error('This scholarship is missing category-specific information.', 422, errors=errors)

    category, category_error = _scholarship_category(payload)
    if category_error:
        return _error(category_error, 422)

    status = payload.get('status') or 'draft'
    if status not in ('draft', 'published'):
        return _error('New opportunities can only be draft or published.', 422)

    scholarship = _scholarship_from_payload(
        payload, validation['details'], deadline, company,
        'external' if current_user.role == 'external_admin' else 'internal', status,
    )
    scholarship.posted_by = current_user.id
    scholarship.category_id = category.id
    scholarship.source_url = _text(payload.get('source_url')) or None
    scholarship.external_organization_name = organisation if company is None else None
    scholarship.external_organization_website = (
        _text(payload.get('external_organization_website')) or
        (_text(payload.get('external_company_website')) if company is None else None) or None
    )
    if status == 'published':
        scholarship.published_at = datetime.utcnow()

    slug_base = _slugify(f'{scholarship.title}-{organisation or "scholarship"}')
    slug = slug_base
    counter = 1
    while (
        Job.query.filter_by(slug=slug).first()
        or Scholarship.query.filter_by(slug=slug).first()
    ):
        slug = f'{slug_base}-{counter}'
        counter += 1
    scholarship.slug = slug

    db.session.add(scholarship)
    db.session.commit()
    record_audit(current_user.id, 'opportunity.create', 'scholarship', scholarship.id, {
        'status': status, 'title': scholarship.title,
    })
    return jsonify({
        'success': True,
        'opportunity': serialize_scholarship(scholarship),
        'warnings': cross_field_warnings(payload, validation['details']),
    }), 201


def _update_scholarship(current_user, scholarship_id, data):
    scholarship = db.session.get(Scholarship, scholarship_id)
    if not scholarship:
        return _error('Scholarship not found.', 404)
    if current_user.role == 'employer':
        profile = EmployerProfile.query.filter_by(user_id=current_user.id).first()
        owns = scholarship.posted_by == current_user.id or (
            profile and profile.company_id and scholarship.organization_id == profile.company_id
        )
        if not owns:
            return _error('You can only edit your own opportunities.', 403)
    elif current_user.role == 'external_admin' and scholarship.posted_by != current_user.id:
        return _error('You can only edit your own opportunities.', 403)

    existing_details = json.loads(scholarship.details_json) if scholarship.details_json else {}
    for key in ('study_level', 'field_of_study', 'funding_type', 'min_gpa', 'max_age', 'duration_years', 'renewable'):
        if existing_details.get(key) in (None, '', [], {}) and getattr(scholarship, key, None) not in (None, '', [], {}):
            existing_details[key] = getattr(scholarship, key)
    merged = {
        'title': scholarship.title,
        'summary': scholarship.summary,
        'description': scholarship.description,
        'opportunity_type': 'scholarship',
        'scholarship_type': scholarship.scholarship_type,
        'location_type': scholarship.location_type,
        'city': scholarship.city,
        'country': scholarship.country,
        'state': scholarship.state,
        'application_deadline': scholarship.application_deadline.isoformat() if scholarship.application_deadline else None,
        'application_type': scholarship.application_type,
        'application_url': scholarship.application_url,
        'application_email': scholarship.application_email,
        'application_instructions': scholarship.application_instructions,
        'compensation': {
            'min': scholarship.amount_min,
            'max': scholarship.amount_max,
            'currency': scholarship.currency,
        },
        'status': scholarship.status,
        **{key: value for key, value in data.items() if key != 'details'},
        'details': {**existing_details, **(data.get('details') or {})},
    }
    if 'compensation' in data and isinstance(data['compensation'], dict):
        merged['compensation'] = {**merged['compensation'], **data['compensation']}
    if 'apply' in data and isinstance(data['apply'], dict):
        merged['application_type'] = data['apply'].get('mode') or merged['application_type']
        merged['application_url'] = data['apply'].get('url')
        merged['application_email'] = data['apply'].get('email')
        merged['application_instructions'] = data['apply'].get('instructions')

    validation = validate_opportunity_payload(merged, 'scholarship', kind='scholarship')
    errors = dict(validation['errors'])
    deadline = _parse_datetime(merged.get('application_deadline') or merged.get('deadline'))
    if not deadline:
        errors['application_deadline'] = 'Application deadline is required.'
    if errors:
        return _error('This scholarship is missing category-specific information.', 422, errors=errors)

    status = merged.get('status') or scholarship.status
    if status not in ('draft', 'published', 'paused', 'closed'):
        return _error('Unsupported status.', 422)

    _scholarship_from_payload(
        merged, validation['details'], deadline,
        db.session.get(Company, scholarship.organization_id) if scholarship.organization_id else None,
        scholarship.scholarship_source or 'internal',
        status, existing=scholarship,
    )
    if status == 'published' and not scholarship.published_at:
        scholarship.published_at = datetime.utcnow()
    db.session.commit()
    record_audit(current_user.id, 'opportunity.update', 'scholarship', scholarship.id, {
        'status': status, 'title': scholarship.title,
    })
    return jsonify({
        'success': True,
        'opportunity': serialize_scholarship(scholarship),
        'warnings': cross_field_warnings(merged, validation['details']),
    })


@opportunity_management_bp.route('', methods=['POST'])
@token_required
@role_required('employer', 'admin', 'external_admin')
def create_opportunity(current_user):
    data = request.get_json(silent=True) or {}
    if data.get('opportunity_type') == 'scholarship':
        # Scholarships keep their own model (funding, GPA, study level), so the
        # unified composer writes them through a kind-aware path.
        return _create_scholarship(current_user, data)
    try:
        company, organisation = _company_for(current_user, data)
        errors = {}
        if not (data.get('title') or '').strip():
            errors['title'] = 'Title is required.'
        if not (data.get('description') or '').strip():
            errors['description'] = 'Description is required.'
        if errors:
            return _error('Complete the required fields.', 422, errors=errors)

        category_id = data.get('category_id')
        if category_id:
            if not db.session.get(JobCategory, category_id):
                return _error('Category not found.', 422, errors={'category_id': 'Unknown category.'})
        else:
            category_id = _default_job_category().id

        job = Job(
            company_id=company.id if company else None,
            category_id=category_id,
            posted_by=current_user.id,
            title=data['title'].strip(),
            slug='pending',
            description=data['description'].strip(),
            employment_type='full-time',
            status='draft',
            job_source='external' if company is None else 'internal',
            external_company_name=None if company else organisation,
            external_company_website=data.get('external_company_website'),
            source_url=data.get('source_url'),
            verified_source=bool(data.get('verified_source')) if current_user.role != 'employer' else False,
        )
        errors = _apply_payload(job, data, current_user)
        if errors:
            return _error('This opportunity is missing category-specific information.', 422, errors=errors)

        job.slug = _unique_slug(job.title, organisation)
        requested_status = data.get('status') or 'draft'
        if requested_status not in ('draft', 'published'):
            return _error('New opportunities can only be draft or published.', 422)
        job.status = requested_status
        if requested_status == 'published':
            job.published_at = datetime.utcnow()
            if not job.expires_at:
                job.expires_at = datetime.utcnow() + timedelta(days=30)
            job.last_verified_at = datetime.utcnow() if job.verified_source else None
        db.session.add(job)
        db.session.commit()
        stored_details = json.loads(job.details_json) if job.details_json else {}
        return jsonify({
            'success': True,
            'opportunity': serialize_job(job),
            'warnings': cross_field_warnings(data, stored_details),
        }), 201
    except PermissionError as exc:
        return _error(str(exc), 403)
    except ValueError as exc:
        return _error(str(exc), 422)


@opportunity_management_bp.route('/<int:job_id>', methods=['PUT'])
@token_required
@role_required('employer', 'admin', 'external_admin')
def update_opportunity(current_user, job_id):
    data = request.get_json(silent=True) or {}
    kind = _text(data.get('kind') or request.args.get('kind') or 'job')
    if kind == 'scholarship':
        return _update_scholarship(current_user, job_id, data)
    if kind != 'job':
        return _error('Unknown opportunity kind.', 400)
    job = db.session.get(Job, job_id)
    if not job:
        return _error('Opportunity not found.', 404)
    if current_user.role == 'employer':
        profile = EmployerProfile.query.filter_by(user_id=current_user.id).first()
        owns = (job.posted_by == current_user.id) or (
            profile and profile.company_id and job.company_id == profile.company_id
        )
        if not owns:
            return _error('You can only edit your own opportunities.', 403)

    # Merge over the stored record so a partial body (e.g. `{"status": "paused"}`
    # from the opportunity list) cannot blank the fields it does not mention.
    state = _job_state(job)
    existing_details = state['details']
    incoming_details = data.get('details') or {}
    merged = {
        **state,
        **{key: value for key, value in data.items() if key not in ('details', 'kind')},
        'details': {**existing_details, **incoming_details},
    }
    try:
        errors = _apply_payload(job, merged, current_user)
        if errors:
            return _error('This opportunity is missing category-specific information.', 422, errors=errors)
        if data.get('status'):
            if data['status'] not in ('draft', 'published', 'paused', 'closed'):
                return _error('Unsupported status.', 422)
            job.status = data['status']
            if data['status'] == 'published' and not job.published_at:
                job.published_at = datetime.utcnow()
        db.session.commit()
        stored_details = json.loads(job.details_json) if job.details_json else {}
        return jsonify({
            'success': True,
            'opportunity': serialize_job(job),
            'warnings': cross_field_warnings(merged, stored_details),
        })
    except ValueError as exc:
        return _error(str(exc), 422)


@opportunity_management_bp.route('/mine', methods=['GET'])
@token_required
@role_required('employer', 'admin', 'external_admin')
def my_opportunities(current_user):
    from sqlalchemy import or_

    filters = [Job.posted_by == current_user.id]
    profile = EmployerProfile.query.filter_by(user_id=current_user.id).first()
    if profile and profile.company_id:
        filters.append(Job.company_id == profile.company_id)
    jobs = Job.query.filter(or_(*filters)).order_by(Job.created_at.desc()).all()

    scholarship_filters = [Scholarship.posted_by == current_user.id]
    if profile and profile.company_id:
        scholarship_filters.append(Scholarship.organization_id == profile.company_id)
    scholarships = (
        Scholarship.query.filter(or_(*scholarship_filters))
        .order_by(Scholarship.created_at.desc()).all()
    )

    items = [serialize_job(job) for job in jobs] + [
        serialize_scholarship(scholarship) for scholarship in scholarships
    ]
    items.sort(key=lambda item: item.get('posted_at') or '', reverse=True)
    return jsonify({
        'success': True,
        'items': items,
        'total': len(items),
    })


@opportunity_management_bp.route('/mine/<int:job_id>', methods=['GET'])
@token_required
@role_required('employer', 'admin', 'external_admin')
def get_my_opportunity(current_user, job_id):
    from sqlalchemy import or_

    kind = _text(request.args.get('kind') or 'job')
    if kind == 'scholarship':
        scholarship = db.session.get(Scholarship, job_id)
        if not scholarship:
            return _error('Opportunity not found.', 404)
        allowed = scholarship.posted_by == current_user.id
        profile = EmployerProfile.query.filter_by(user_id=current_user.id).first()
        if not allowed and profile and profile.company_id and scholarship.organization_id == profile.company_id:
            allowed = True
        if current_user.role == 'admin':
            allowed = True
        if not allowed:
            return _error('Opportunity not found.', 404)
        return jsonify({'success': True, 'opportunity': serialize_scholarship(scholarship)})
    if kind != 'job':
        return _error('Unknown opportunity kind.', 400)

    job = db.session.get(Job, job_id)
    if not job:
        return _error('Opportunity not found.', 404)
    allowed = job.posted_by == current_user.id
    profile = EmployerProfile.query.filter_by(user_id=current_user.id).first()
    if not allowed and profile and profile.company_id and job.company_id == profile.company_id:
        allowed = True
    if current_user.role == 'admin':
        allowed = True
    if not allowed:
        return _error('Opportunity not found.', 404)
    return jsonify({'success': True, 'opportunity': serialize_job(job)})


@opportunity_management_bp.route('/<kind>/<int:ref_id>/track-external-click', methods=['POST'])
@token_required
@role_required('job_seeker', 'employer', 'admin')
def track_external_click(current_user, kind, ref_id):
    """Record that a logged-in user opened the external application link (not a submission)."""
    if kind == 'job':
        job = db.session.get(Job, ref_id)
        if not job or job.status != 'published':
            return _error('Opportunity not found.', 404)
        record_audit(current_user.id, 'opportunity.external_click', 'job', ref_id, {
            'kind': 'job', 'apply_url': job.application_url,
        })
    elif kind == 'scholarship':
        from src.models.scholarship import Scholarship

        scholarship = db.session.get(Scholarship, ref_id)
        if not scholarship or scholarship.status != 'published':
            return _error('Opportunity not found.', 404)
        record_audit(current_user.id, 'opportunity.external_click', 'scholarship', ref_id, {
            'kind': 'scholarship', 'apply_url': scholarship.application_url,
        })
    else:
        return _error('Unknown opportunity kind.', 400)
    db.session.commit()
    return jsonify({'success': True})


@opportunity_management_bp.route('/admin/queue', methods=['GET'])
@token_required
@role_required('admin')
def admin_opportunity_queue(current_user):
    jobs = Job.query.order_by(Job.created_at.desc()).limit(500).all()
    from src.models.scholarship import Scholarship

    scholarships = Scholarship.query.order_by(Scholarship.created_at.desc()).limit(500).all()
    return jsonify({
        'success': True,
        'items': [serialize_job(job) for job in jobs] + [serialize_scholarship(s) for s in scholarships],
    })


@opportunity_management_bp.route('/admin/<kind>/<int:ref_id>/status', methods=['PUT'])
@token_required
@role_required('admin')
def admin_opportunity_status(current_user, kind, ref_id):
    from src.models.scholarship import Scholarship

    data = request.get_json(silent=True) or {}
    status = data.get('status')
    note = (data.get('note') or '').strip()
    if status not in ('published', 'paused', 'closed', 'draft'):
        return _error('Unsupported status.', 422)
    if kind == 'job':
        job = db.session.get(Job, ref_id)
        if not job:
            return _error('Opportunity not found.', 404)
        previous = job.status
        job.status = status
        if status == 'published':
            job.is_active = True
            job.published_at = job.published_at or datetime.utcnow()
        elif status in ('paused', 'closed'):
            job.is_active = False
        record_audit(current_user.id, 'admin.opportunity_status', 'job', ref_id, {
            'from': previous, 'to': status, 'note': note,
        })
    elif kind == 'scholarship':
        scholarship = db.session.get(Scholarship, ref_id)
        if not scholarship:
            return _error('Opportunity not found.', 404)
        previous = scholarship.status
        scholarship.status = status
        if status == 'published':
            scholarship.is_active = True
        elif status in ('paused', 'closed'):
            scholarship.is_active = False
        record_audit(current_user.id, 'admin.opportunity_status', 'scholarship', ref_id, {
            'from': previous, 'to': status, 'note': note,
        })
    else:
        return _error('Unknown opportunity kind.', 400)
    db.session.commit()
    return jsonify({'success': True})
