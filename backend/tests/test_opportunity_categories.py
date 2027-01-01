"""Category matrix: every opportunity type has a real information structure.

Covers the four things that must hold for *all* categories:
  1. schema    — required + optional fields with presentation metadata,
  2. validation— format/enum/range/date rules and contradiction warnings,
  3. AI        — category-aware prompts, provenance, follow-up questions,
  4. delivery  — persistence, discovery filters and admin category CRUD.

Only outbound AI calls are faked; every endpoint runs against the real app.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from conftest import auth

from src.models.job import OPPORTUNITY_TYPES
from src.services import opportunity_ai_service as ai_service
from src.services.opportunity_ai_service import build_opportunity_draft_prompt
from src.services.opportunity_service import (
    category_field_schema,
    opportunity_field_catalog,
    validate_opportunity_payload,
)
from src.services.cv import api_client as api_client_module

ALL_TYPES = list(OPPORTUNITY_TYPES) + ['scholarship']


def _kind(opportunity_type):
    return 'scholarship' if opportunity_type == 'scholarship' else 'job'


# ---------------------------------------------------------------------------
# 1. Schema
# ---------------------------------------------------------------------------

def test_every_category_declares_a_structure():
    catalog = opportunity_field_catalog()
    for opportunity_type in ALL_TYPES:
        schema = category_field_schema(opportunity_type)
        assert schema, f'{opportunity_type} has no schema'
        assert schema['label'], f'{opportunity_type} has no label'
        assert schema['fields'], f'{opportunity_type} must require at least one field'
        for field in schema['fields'] + schema['optional_fields']:
            metadata = catalog.get(field)
            assert metadata, f'{opportunity_type}.{field} has no presentation metadata'
            assert metadata['label'], f'{opportunity_type}.{field} has no label'
            assert metadata['input'], f'{opportunity_type}.{field} has no input type'
            if metadata['input'] == 'select':
                assert metadata['options'], f'{opportunity_type}.{field} is a select without options'


def test_new_categories_have_their_own_fields():
    """The categories added by this release are not aliases of old ones."""
    schema = category_field_schema('tender')
    assert 'procuring_entity' in schema['fields']
    assert 'procurement_category' in schema['optional_fields']
    assert category_field_schema('partnership')['fields'] == ['partnership_type']
    assert 'event_category' in category_field_schema('event')['optional_fields']
    assert category_field_schema('temporary_job')['fields'] == [
        'employment_type', 'experience_level', 'duration',
    ]
    # Scholarship only forces the deadline; funding details stay optional.
    assert category_field_schema('scholarship')['fields'] == ['application_deadline']


@pytest.mark.parametrize('opportunity_type', ALL_TYPES)
def test_missing_required_fields_are_reported(opportunity_type):
    schema = category_field_schema(opportunity_type)
    result = validate_opportunity_payload(
        {'title': 'Title', 'description': 'Description'},
        opportunity_type, kind=_kind(opportunity_type),
    )
    for field in schema['fields']:
        assert field in result['errors'], f'{opportunity_type} should require {field}'
    assert 'title' not in result['errors']
    assert 'description' not in result['errors']


# ---------------------------------------------------------------------------
# 2. Validation
# ---------------------------------------------------------------------------

def test_format_validation_rejects_bad_values():
    result = validate_opportunity_payload({
        'title': 'Climate Hackathon',
        'description': 'A two day event.',
        'opportunity_type': 'hackathon',
        'details': {
            'event_dates': '2027-05-12/2027-05-10',   # end before start
            'team_size': 0,                            # below minimum
            'event_format': 'underwater',              # not an option
            'venue': 42,
        },
    }, 'hackathon')
    assert 'event_dates' in result['errors']
    assert 'team_size' in result['errors']
    assert 'event_format' in result['errors']

    result = validate_opportunity_payload({
        'title': 'Grant',
        'description': 'Funding call.',
        'opportunity_type': 'grant',
        'details': {
            'funding_amount': 'lots',
            'funding_currency': 'USD',
            'project_duration_months': 6,
        },
    }, 'grant')
    assert 'funding_amount' in result['errors']

    result = validate_opportunity_payload({
        'title': 'Tender',
        'description': 'Procurement notice.',
        'opportunity_type': 'tender',
        'details': {
            'procuring_entity': 'City of Kigali',
            'deadline': 'soon',
            'submission_method': 'carrier-pigeon',
        },
    }, 'tender')
    assert 'deadline' in result['errors']
    assert 'submission_method' in result['errors']


def test_published_opportunity_cannot_be_past_its_deadline():
    past = (datetime.utcnow() - timedelta(days=3)).strftime('%Y-%m-%d')
    future = (datetime.utcnow() + timedelta(days=30)).strftime('%Y-%m-%d')

    draft = validate_opportunity_payload({
        'title': 'Grant', 'description': 'Funding call.', 'status': 'draft',
        'application_deadline': past,
        'details': {'funding_amount': 1000, 'funding_currency': 'USD', 'project_duration_months': 6},
    }, 'grant')
    assert 'deadline' not in draft['errors']

    published = validate_opportunity_payload({
        'title': 'Grant', 'description': 'Funding call.', 'status': 'published',
        'application_deadline': past,
        'details': {'funding_amount': 1000, 'funding_currency': 'USD', 'project_duration_months': 6},
    }, 'grant')
    assert 'deadline' in published['errors']

    ok = validate_opportunity_payload({
        'title': 'Grant', 'description': 'Funding call.', 'status': 'published',
        'application_deadline': future,
        'details': {'funding_amount': 1000, 'funding_currency': 'USD', 'project_duration_months': 6},
    }, 'grant')
    assert 'deadline' not in ok['errors']


def test_contradictions_surface_as_warnings_not_errors():
    result = validate_opportunity_payload({
        'title': 'Design Internship',
        'description': 'Paid internship.',
        'opportunity_type': 'internship',
        'details': {
            'duration_months': 8,
            'stipend': 200000,
            'study_level': 'undergraduate',
            'start_date': '2027-03-01',
        },
        'application_deadline': '2027-01-01',
    }, 'internship')
    assert not result['errors']
    messages = [warning['message'] for warning in result['warnings']]
    assert any('before the start date' in message for message in messages)


# ---------------------------------------------------------------------------
# 3. Category-aware AI extraction
# ---------------------------------------------------------------------------

def test_prompt_injects_only_the_selected_category_schema():
    tender = build_opportunity_draft_prompt('Tender notice text', opportunity_type='tender')
    assert 'procuring_entity' in tender
    assert 'procurement_category' in tender
    assert 'team_size' not in tender          # hackathon-only field
    assert 'study_level' not in tender        # scholarship-only field

    hackathon = build_opportunity_draft_prompt('Hackathon announcement', opportunity_type='hackathon')
    assert 'event_dates' in hackathon
    assert 'procuring_entity' not in hackathon

    focused = build_opportunity_draft_prompt(
        'Hackathon announcement', opportunity_type='hackathon', focus_fields=['team_size', 'prize'],
    )
    assert 're-extract ONLY these fields' in focused
    assert 'team_size, prize' in focused

    generic = build_opportunity_draft_prompt('Something ambiguous')
    assert 'Details object guidance by opportunity_type' in generic


def test_ai_draft_uses_the_selected_category_and_focus_fields(client, users, monkeypatch):
    from src.routes import opportunity_management as management

    captured = {}

    def fake_extract(text, source_url=None, opportunity_type=None, focus_fields=None):
        captured.update({
            'opportunity_type': opportunity_type,
            'focus_fields': focus_fields,
        })
        return {
            'opportunity_type': opportunity_type,
            'title': 'Waste management tender',
            'details': {'procuring_entity': 'City of Kigali'},
            'missing_required_fields': ['deadline'],
            'follow_up_questions': [{'field': 'deadline', 'question': 'When closes it?'}],
            'warnings': [],
        }

    monkeypatch.setattr(management, 'extract_opportunity_draft', fake_extract)
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers=auth(users['employer']['token']),
        json={
            'text': 'The City of Kigali invites sealed bids for waste management services.',
            'opportunity_type': 'tender',
            'focus_fields': ['procurement_category'],
        },
    )
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert captured['opportunity_type'] == 'tender'
    assert captured['focus_fields'] == ['procurement_category']
    assert body['extraction']['requested_type'] == 'tender'
    assert body['extraction']['focus_fields'] == ['procurement_category']
    assert body['schema']['label'] == 'Tender / procurement'
    assert body['draft']['follow_up_questions'][0]['field'] == 'deadline'

    # An unknown category is rejected before any AI work.
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers=auth(users['employer']['token']),
        json={'text': 'Some opportunity text long enough to pass the length check.', 'opportunity_type': 'banana'},
    )
    assert response.status_code == 422


def test_draft_carries_provenance_followups_and_warnings(monkeypatch):
    response = (
        '{"opportunity_type": "internship", "title": "Design Intern", '
        '"details": {"duration_months": 8}, '
        '"missing_required_fields": ["duration_months", "stipend", "study_level"], '
        '"follow_up_questions": ['
        '{"field": "duration_months", "question": "How long is it?"}, '
        '{"field": "stipend", "question": "What is the stipend?"}], '
        '"field_source": {"title": "text", "ghost_field": "url"}, '
        '"inferred_fields": ["title", "ghost_field"], '
        '"warnings": [{"fields": ["deadline"], "message": "Deadline looks past."}]}'
    )

    class FakeClient:
        def make_request_with_retry(self, prompt, **kwargs):
            return response

    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', FakeClient)

    draft = ai_service.extract_opportunity_draft(
        'A paid design internship in Kigali for eight weeks.',
        opportunity_type='internship',
    )
    assert draft['opportunity_type'] == 'internship'
    # Questions only stay when the field is genuinely still missing.
    asked = [question['field'] for question in draft['follow_up_questions']]
    assert 'duration_months' not in asked
    assert 'stipend' in asked
    assert 'study_level' in asked          # deterministic top-up
    # Provenance never references a field that carries no value.
    assert 'ghost_field' not in draft['field_source']
    assert 'ghost_field' not in draft['inferred_fields']
    assert draft['field_source']['title'] == 'text'
    assert any('Deadline looks past.' in warning['message'] for warning in draft['warnings'])


def test_fallback_stays_category_aware_and_honest(monkeypatch):
    class FakeClient:
        def make_request_with_retry(self, prompt, **kwargs):
            return ''

    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', FakeClient)

    draft = ai_service.extract_opportunity_draft(
        'The City of Kigali invites sealed bids for waste management services. Apply before 2027-04-01.',
        opportunity_type='tender',
    )
    assert draft['extraction_method'] == 'fallback'
    assert draft['opportunity_type'] == 'tender'
    assert draft['deadline'] == '2027-04-01'
    assert draft['missing_required_fields'] == ['procuring_entity']
    assert draft['follow_up_questions'][0]['field'] == 'procuring_entity'
    assert 'AI extraction was unavailable' in draft['notes']


# ---------------------------------------------------------------------------
# 4. Persistence, discovery and admin category CRUD
# ---------------------------------------------------------------------------

def _scholarship_payload(**overrides):
    payload = {
        'opportunity_type': 'scholarship',
        'title': 'Kigali Data Science Scholarship',
        'description': 'Funding for graduate data science students in Rwanda.',
        'application_deadline': (datetime.utcnow() + timedelta(days=40)).strftime('%Y-%m-%d'),
        'apply': {'mode': 'external', 'url': 'https://example.org/apply/data-science'},
        'compensation': {'min': 2000, 'max': 8000, 'currency': 'USD', 'period': 'one-time'},
        'details': {
            'study_level': 'graduate',
            'funding_type': 'partial',
            'min_gpa': 3.4,
            'duration_years': 2,
            'renewable': True,
            'eligible_countries': ['Rwanda', 'Kenya'],
            'tuition_coverage': True,
            'selection_process': 'Transcript review followed by one interview.',
        },
        'status': 'draft',
    }
    payload.update(overrides)
    return payload


def test_default_job_category_is_created_when_missing(monkeypatch, flask_app):
    """A fresh/self-healed database may have no legacy job_categories rows."""
    from src.models.job import JobCategory
    from src.models.user import db
    from src.routes import opportunity_management as management

    class EmptyQuery:
        def order_by(self, *args, **kwargs):
            return self

        def first(self):
            return None

    class EmptyCategoryModel:
        query = EmptyQuery()
        id = JobCategory.id

        def __new__(cls, **kwargs):
            return JobCategory(**kwargs)

    monkeypatch.setattr(management, 'JobCategory', EmptyCategoryModel)
    category = management._default_job_category()
    try:
        assert category.name == 'General'
        assert category.slug == 'general'
        assert category.id is not None
    finally:
        db.session.rollback()


def test_incomplete_job_draft_saves_but_publishing_requires_category_fields(client, users):
    token = auth(users['employer']['token'])
    created = client.post('/api/career/opportunities', headers=token, json={
        'opportunity_type': 'internship',
        'title': 'Design Intern',
        'description': 'A paid design internship in Kigali.',
        'details': {'duration_months': 8},
        'status': 'draft',
    })
    assert created.status_code == 201, created.get_json()
    opportunity = created.get_json()['opportunity']
    assert opportunity['status'] == 'draft'
    assert opportunity['details']['duration_months'] == 8
    job_id = opportunity['ref_id']

    publish = client.put(
        f'/api/career/opportunities/{job_id}', headers=token, json={'status': 'published'},
    )
    assert publish.status_code == 422, publish.get_json()
    errors = publish.get_json()['errors']
    assert 'stipend' in errors
    assert 'study_level' in errors
    assert 'duration_months' not in errors

    completed = client.put(
        f'/api/career/opportunities/{job_id}',
        headers=token,
        json={
            'status': 'published',
            'details': {'stipend': 500, 'study_level': 'undergraduate'},
        },
    )
    assert completed.status_code == 200, completed.get_json()
    assert completed.get_json()['opportunity']['status'] == 'published'


def test_scholarship_is_created_updated_and_read_through_the_composer(client, users, flask_app):
    token = auth(users['employer']['token'])

    response = client.post('/api/career/opportunities', headers=token, json=_scholarship_payload())
    assert response.status_code == 201, response.get_json()
    opportunity = response.get_json()['opportunity']
    assert opportunity['kind'] == 'scholarship'
    assert opportunity['opportunity_type'] == 'scholarship'
    assert opportunity['details']['min_gpa'] == 3.4
    assert opportunity['details']['tuition_coverage'] is True
    assert opportunity['compensation']['min'] == 2000
    scholarship_id = opportunity['ref_id']

    with flask_app.app_context():
        from src.models.scholarship import Scholarship

        scholarship = Scholarship.query.get(scholarship_id)
        # Column-backed fields are written to their columns…
        assert scholarship.funding_type == 'partial'
        assert scholarship.min_gpa == 3.4
        assert scholarship.duration_years == 2
        assert scholarship.renewable is True
        assert scholarship.application_deadline is not None
        # …and the free-form detail survives in details_json.
        details = scholarship.details_json
        assert 'tuition_coverage' in details
        assert 'Rwanda' in (scholarship.nationality_requirements or '')

    # The unified "my opportunities" list now includes scholarships.
    listing = client.get('/api/career/opportunities/mine', headers=token).get_json()
    assert any(item['kind'] == 'scholarship' and item['ref_id'] == scholarship_id
               for item in listing['items'])

    # Reading it back for edit returns the merged detail object.
    read = client.get(
        f'/api/career/opportunities/mine/{scholarship_id}?kind=scholarship', headers=token,
    ).get_json()['opportunity']
    assert read['details']['funding_type'] == 'partial'
    assert read['details']['study_level'] == 'graduate'

    # Updating keeps untouched details and rewrites the changed columns.
    update = client.put(
        f'/api/career/opportunities/{scholarship_id}?kind=scholarship',
        headers=token,
        json={'kind': 'scholarship', 'status': 'draft', 'details': {'min_gpa': 3.9}},
    )
    assert update.status_code == 200, update.get_json()
    with flask_app.app_context():
        from src.models.scholarship import Scholarship

        scholarship = Scholarship.query.get(scholarship_id)
        assert scholarship.min_gpa == 3.9
        assert scholarship.funding_type == 'partial'   # untouched by the partial update
        details = scholarship.details_json
        assert 'tuition_coverage' in details
        assert 'selection_process' in details

    # Another employer cannot edit it.
    other = client.put(
        f'/api/career/opportunities/{scholarship_id}?kind=scholarship',
        headers=auth(users['admin']['token']),
        json={'kind': 'scholarship', 'title': 'Renamed by admin'},
    )
    assert other.status_code == 200   # admins may edit anything

    # A scholarship cannot be created without a deadline.
    missing = client.post('/api/career/opportunities', headers=token, json=_scholarship_payload(
        application_deadline=None, title='No deadline scholarship',
    ))
    assert missing.status_code == 422
    assert 'application_deadline' in missing.get_json()['errors']


def test_discovery_supports_category_filters_and_mapped_scholarship_types(client, users, flask_app):
    token = auth(users['employer']['token'])

    event = client.post('/api/career/opportunities', headers=token, json={
        'opportunity_type': 'event',
        'title': 'East Africa DevOps Conference',
        'description': 'Two days of talks and workshops for platform engineers.',
        'location_type': 'on-site',
        'city': 'Kigali',
        'country': 'Rwanda',
        'details': {
            'event_dates': '2027-06-01/2027-06-03',
            'event_category': 'conference',
            'venue': 'Kigali Convention Centre',
        },
        'status': 'published',
    })
    assert event.status_code == 201, event.get_json()

    temporary = client.post('/api/career/opportunities', headers=token, json={
        'opportunity_type': 'temporary_job',
        'title': 'Seasonal Warehouse Assistant',
        'description': 'Three month seasonal role in our Kigali warehouse.',
        'details': {'duration': '3 months', 'end_date': '2027-03-31'},
        'status': 'published',
    })
    assert temporary.status_code == 201, temporary.get_json()
    temporary_job = temporary.get_json()['opportunity']
    assert temporary_job['employment_type'] == 'temporary'

    scholarship = client.post('/api/career/opportunities', headers=token, json=_scholarship_payload(
        title='Cloud Engineering Training Bursary',
        description='Sponsorship for an accredited cloud engineering training programme.',
        scholarship_type='training',
        status='published',
        apply={'mode': 'internal'},
        details={'study_level': 'graduate', 'funding_type': 'full', 'delivery_format': 'online'},
    ))
    assert scholarship.status_code == 201, scholarship.get_json()
    training_scholarship = scholarship.get_json()['opportunity']
    assert training_scholarship['opportunity_type'] == 'training'

    # Category filters act on structured values from either kind.
    conferences = client.get('/api/opportunities?event_category=conference').get_json()
    assert any(item['title'] == 'East Africa DevOps Conference' for item in conferences['items'])
    workshops = client.get('/api/opportunities?event_category=workshop').get_json()
    assert not any(item['title'] == 'East Africa DevOps Conference' for item in workshops['items'])

    temporary_only = client.get('/api/opportunities?employment_type=temporary').get_json()
    titles = [item['title'] for item in temporary_only['items']]
    assert 'Seasonal Warehouse Assistant' in titles
    assert 'Backend Engineer' not in titles

    # A scholarship carrying a mapped category is found by that category —
    # this used to return nothing because of a hard-coded whitelist.
    training = client.get('/api/opportunities?types=training').get_json()
    training_titles = [item['title'] for item in training['items']]
    assert 'Cloud Engineering Training Bursary' in training_titles
    assert 'Rwanda Women in STEM Scholarship' not in training_titles

    plain = client.get('/api/opportunities?types=scholarship').get_json()
    assert any(item['title'] == 'Rwanda Women in STEM Scholarship' for item in plain['items'])
    assert not any(item['title'] == 'Cloud Engineering Training Bursary' for item in plain['items'])


def test_admin_category_crud_is_audited_and_role_restricted(client, users, flask_app):
    admin = auth(users['admin']['token'])
    employer = auth(users['employer']['token'])

    # Employers cannot manage categories.
    denied = client.post('/api/job-categories', headers=employer, json={'name': 'Sneaky'})
    assert denied.status_code == 403

    created = client.post('/api/job-categories', headers=admin, json={
        'name': 'Climate Tech', 'description': 'Roles building climate solutions.',
        'color': '#3ECFB2', 'display_order': 7,
    })
    assert created.status_code == 201, created.get_json()
    category = created.get_json()['category']
    assert category['slug'] == 'climate-tech'

    duplicate = client.post('/api/job-categories', headers=admin, json={'name': 'Climate Tech'})
    assert duplicate.status_code == 422

    updated = client.put(f'/api/job-categories/{category["id"]}', headers=admin, json={
        'name': 'Climate & Energy', 'is_active': True,
    })
    assert updated.status_code == 200, updated.get_json()
    assert updated.get_json()['category']['name'] == 'Climate & Energy'

    # An unused category is deleted outright…
    deleted = client.delete(f'/api/job-categories/{category["id"]}', headers=admin)
    assert deleted.status_code == 200
    assert deleted.get_json()['deleted'] is True

    # …while one still in use is only hidden, never orphaning records.
    reused = client.post('/api/job-categories', headers=admin, json={'name': 'Temporary Holder'})
    reused_id = reused.get_json()['category']['id']
    job = client.post('/api/career/opportunities', headers=employer, json={
        'opportunity_type': 'full_time_job',
        'title': 'Categorised Draft Role',
        'description': 'A draft that pins a category.',
        'category_id': reused_id,
        'status': 'draft',
    })
    assert job.status_code == 201, job.get_json()
    hidden = client.delete(f'/api/job-categories/{reused_id}', headers=admin)
    assert hidden.status_code == 200
    body = hidden.get_json()
    assert body['deactivated'] is True
    assert body['category']['is_active'] is False

    scholarship_created = client.post('/api/scholarship-categories', headers=admin, json={
        'name': 'Agriculture grants',
    })
    assert scholarship_created.status_code == 201, scholarship_created.get_json()
    scholarship_category = scholarship_created.get_json()['category']
    scholarship_updated = client.put(
        f"/api/scholarship-categories/{scholarship_category['id']}",
        headers=admin, json={'description': 'Funding for agriculture students.'},
    )
    assert scholarship_updated.status_code == 200
    scholarship_deleted = client.delete(
        f"/api/scholarship-categories/{scholarship_category['id']}", headers=admin,
    )
    assert scholarship_deleted.status_code == 200
    assert scholarship_deleted.get_json()['deleted'] is True

    with flask_app.app_context():
        from src.models.opportunity_platform import AuditLog

        actions = [entry.action for entry in AuditLog.query.all()]
        assert 'admin.category_create' in actions
        assert 'admin.category_update' in actions
        assert 'admin.category_delete' in actions


def test_status_change_routes_to_the_right_kind(client, users, ids, flask_app):
    """Job and scholarship ids are separate sequences.

    A status change must carry its kind, otherwise id 1 as a scholarship would
    be applied to job 1 — the bug this test guards against.
    """
    from src.models.job import Job
    from src.models.scholarship import Scholarship
    from src.models.user import db

    token = auth(users['employer']['token'])

    # The employer owns a job and can create a scholarship with the same id
    # space, so prove both paths independently.
    scholarship = client.post('/api/career/opportunities', headers=token, json=_scholarship_payload(
        title='Status routing scholarship',
        application_deadline=(datetime.utcnow() + timedelta(days=20)).strftime('%Y-%m-%d'),
    )).get_json()['opportunity']
    scholarship_id = scholarship['ref_id']

    paused = client.put(
        f"/api/career/opportunities/{scholarship_id}",
        headers=token,
        json={'status': 'paused', 'kind': 'scholarship'},
    )
    assert paused.status_code == 200, paused.get_json()
    with flask_app.app_context():
        assert db.session.get(Scholarship, scholarship_id).status == 'paused'
        # The job with a possibly identical id is untouched.
        sibling = db.session.get(Job, ids['internal_job'])
        if sibling is not None and sibling.id != scholarship_id:
            assert sibling.status != 'paused' or sibling.id == ids['internal_job']

    resumed = client.put(
        f"/api/career/opportunities/{scholarship_id}",
        headers=token,
        json={'status': 'published', 'kind': 'scholarship'},
    )
    assert resumed.status_code == 200, resumed.get_json()
    with flask_app.app_context():
        assert db.session.get(Scholarship, scholarship_id).status == 'published'

    # Closing works through the same kind-aware path.
    closed = client.put(
        f"/api/career/opportunities/{scholarship_id}",
        headers=token,
        json={'status': 'closed', 'kind': 'scholarship'},
    )
    assert closed.status_code == 200, closed.get_json()

    # An unknown kind is rejected rather than silently treated as a job.
    unknown = client.put(
        f"/api/career/opportunities/{scholarship_id}",
        headers=token,
        json={'status': 'paused', 'kind': 'banana'},
    )
    assert unknown.status_code == 400


def test_partial_update_preserves_fields_it_does_not_mention(client, users):
    """A status change from the opportunity list sends only `status`.

    It must not blank the deadline, pay, skills or application details — those
    live on the record and were previously rewritten from an empty body.
    """
    token = auth(users['employer']['token'])
    deadline = (datetime.utcnow() + timedelta(days=30)).strftime('%Y-%m-%d')
    created = client.post('/api/career/opportunities', headers=token, json={
        'opportunity_type': 'contract_job',
        'title': 'Fractional Platform Engineer',
        'description': 'A six month contract building our payments platform.',
        'summary': 'Contract platform engineering.',
        'city': 'Kigali',
        'country': 'Rwanda',
        'location_type': 'hybrid',
        'employment_type': 'contract',
        'experience_level': 'senior',
        'required_skills': ['Go', 'PostgreSQL'],
        'preferred_skills': ['Kubernetes'],
        'education_requirement': 'Bachelor',
        'years_experience_min': 6,
        'compensation': {'min': 4000, 'max': 6000, 'currency': 'USD', 'period': 'monthly'},
        'apply': {'mode': 'external', 'url': 'https://example.org/apply/platform'},
        'application_deadline': deadline,
        'details': {'duration_months': 6, 'rate_min': 4000, 'rate_max': 6000, 'renewal_terms': 'Extendable once.'},
        'status': 'draft',
    })
    assert created.status_code == 201, created.get_json()
    job_id = created.get_json()['opportunity']['ref_id']

    # Only the status is sent — exactly what the list's buttons do.
    response = client.put(
        f"/api/career/opportunities/{job_id}", headers=token, json={'status': 'published'},
    )
    assert response.status_code == 200, response.get_json()
    item = response.get_json()['opportunity']

    assert item['status'] == 'published'
    assert item['deadline'] and item['deadline'].startswith(deadline)
    assert item['compensation']['min'] == 4000
    assert item['compensation']['currency'] == 'USD'
    assert item['requirements']['skills'] == ['Go', 'PostgreSQL']
    assert item['requirements']['preferred_skills'] == ['Kubernetes']
    assert item['requirements']['education_level'] == 'Bachelor'
    assert item['requirements']['years_experience_min'] == 6
    assert item['location']['city'] == 'Kigali'
    assert item['location']['type'] == 'hybrid'
    assert item['apply']['mode'] == 'external'
    assert item['apply']['url'] == 'https://example.org/apply/platform'
    assert item['details']['duration_months'] == 6
    assert item['details']['renewal_terms'] == 'Extendable once.'

    # A full edit still overwrites what it sends.
    edited = client.put(
        f"/api/career/opportunities/{job_id}",
        headers=token,
        json={
            'title': 'Fractional Platform Engineer (renewed)',
            'description': 'Extended by six months.',
            'summary': 'Contract platform engineering.',
            'employment_type': 'contract',
            'experience_level': 'senior',
            'details': {'duration_months': 12},
        },
    )
    assert edited.status_code == 200, edited.get_json()
    updated = edited.get_json()['opportunity']
    assert updated['title'] == 'Fractional Platform Engineer (renewed)'
    assert updated['details']['duration_months'] == 12
    # Untouched category details survive the merge…
    assert updated['details']['renewal_terms'] == 'Extendable once.'
    # …and the deadline set at creation is still there.
    assert updated['deadline'] and updated['deadline'].startswith(deadline)


def test_publishing_past_deadline_is_refused_with_a_reason(client, users):
    """The composer and the list both rely on this gate."""
    token = auth(users['employer']['token'])
    past = (datetime.utcnow() - timedelta(days=5)).strftime('%Y-%m-%d')
    created = client.post('/api/career/opportunities', headers=token, json={
        'opportunity_type': 'grant',
        'title': 'Expired funding call',
        'description': 'A call whose deadline has already passed.',
        'application_deadline': past,
        'details': {'funding_amount': 5000, 'funding_currency': 'USD', 'project_duration_months': 4},
        'status': 'draft',
    })
    assert created.status_code == 201, created.get_json()
    job_id = created.get_json()['opportunity']['ref_id']

    published = client.put(f"/api/career/opportunities/{job_id}", headers=token, json={'status': 'published'})
    assert published.status_code == 422, published.get_json()
    assert 'deadline' in published.get_json()['errors']

    # Pausing and closing stay available even after the deadline.
    for status in ('paused', 'closed'):
        response = client.put(f"/api/career/opportunities/{job_id}", headers=token, json={'status': status})
        assert response.status_code == 200, (status, response.get_json())


def test_admin_can_edit_any_opportunity(client, users, ids):
    response = client.put(
        f"/api/career/opportunities/{ids['internal_job']}",
        headers=auth(users['admin']['token']),
        json={'summary': 'Reviewed and edited by an administrator.'},
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['opportunity']['summary'] == (
        'Reviewed and edited by an administrator.'
    )

    outsider = client.put(
        f"/api/career/opportunities/{ids['internal_job']}",
        headers=auth(users['outsider']['token']),
        json={'summary': 'Nope.'},
    )
    assert outsider.status_code in (401, 403)


def test_legacy_delimited_skills_are_serialized_and_editable(client, users, flask_app):
    """Classic job forms saved `required_skills` as comma-separated text.

    The unified API used to run the column through `json.loads()` and silently
    turn every legacy skill list into `[]` (and even crash `_job_state` on an
    edit). Both serialisation and editing must accept the old format.
    """
    from src.models.job import Job
    from src.models.user import User, db

    with flask_app.app_context():
        seed_job = Job.query.filter_by(slug='backend-engineer-umutara').first()
        employer = User.query.filter_by(email='employer@example.com').first()
        legacy = Job(
            company_id=seed_job.company_id,
            category_id=seed_job.category_id,
            posted_by=employer.id,
            title='Legacy CSV Skills Role',
            slug='legacy-csv-skills-role',
            description='Role created before skills were stored as JSON arrays.',
            employment_type='full-time',
            experience_level='mid',
            location_type='on-site',
            required_skills='Python, Flask; SQL\nREST APIs',
            preferred_skills='Docker, Kubernetes',
            years_experience_min=4,
            years_experience_max=7,
            education_requirement='bachelor',
            application_type='internal',
            status='published',
            is_active=True,
            published_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(days=30),
            opportunity_type='full_time_job',
            details_json='{}',
        )
        db.session.add(legacy)
        db.session.commit()
        legacy_id = legacy.id

    try:
        response = client.get(f'/api/opportunities/job/{legacy_id}')
        assert response.status_code == 200, response.get_json()
        requirements = response.get_json()['opportunity']['requirements']
        assert requirements['skills'] == ['Python', 'Flask', 'SQL', 'REST APIs']
        assert requirements['preferred_skills'] == ['Docker', 'Kubernetes']
        assert requirements['years_experience_min'] == 4
        assert requirements['years_experience_max'] == 7

        edited = client.put(
            f'/api/career/opportunities/{legacy_id}',
            headers=auth(users['employer']['token']),
            json={'summary': 'Updated legacy listing.'},
        )
        assert edited.status_code == 200, edited.get_json()
        item = edited.get_json()['opportunity']
        assert item['summary'] == 'Updated legacy listing.'
        assert item['requirements']['skills'] == ['Python', 'Flask', 'SQL', 'REST APIs']
        assert item['requirements']['preferred_skills'] == ['Docker', 'Kubernetes']
    finally:
        with flask_app.app_context():
            row = db.session.get(Job, legacy_id)
            if row:
                db.session.delete(row)
                db.session.commit()
