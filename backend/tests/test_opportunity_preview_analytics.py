"""Regression coverage for job analytics and non-public opportunity previews.

* ``GET /api/jobs/:id/analytics`` used to fail with a 500 because the route
  referenced ``Application`` without importing it.
* Draft/paused/closed opportunities were invisible to everyone, including the
  employer who owns them and administrators reviewing them. The detail endpoint
  now allows privileged previews while keeping public access open-only.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text

from conftest import auth

from src.models.application import Application
from src.models.company import Company
from src.models.job import Job, JobCategory
from src.models.scholarship import Scholarship
from src.models.user import EmployerProfile, User, db


def _add_employer(flask_app, *, prefix, company_id=None):
    """Create an extra employer account and return its auth credentials."""
    with flask_app.app_context():
        tag = uuid.uuid4().hex[:8]
        employer = User(
            email=f'{prefix}-{tag}@example.com',
            first_name='Extra',
            last_name='Employer',
            role='employer',
            is_active=True,
            is_verified=True,
        )
        employer.set_password('Password123!')
        db.session.add(employer)
        db.session.flush()
        if company_id:
            db.session.add(EmployerProfile(
                user_id=employer.id,
                company_id=company_id,
                is_verified_employer=True,
            ))
        db.session.commit()
        return {'id': employer.id, 'token': employer.generate_token()}


def _opportunity_statuses(item, expected_status, expected_open):
    assert item['status'] == expected_status
    assert item['is_open'] is expected_open


def test_job_analytics_returns_breakdown_for_owner_and_admin(client, users, flask_app):
    """The analytics endpoint no longer crashes on the missing Application import."""
    with flask_app.app_context():
        category = JobCategory.query.first()
        company = Company.query.filter_by(slug='umutara-labs').first()
        employer = User.query.filter_by(email='employer@example.com').first()
        candidate = User.query.filter_by(email='candidate@example.com').first()
        outsider = User.query.filter_by(email='outsider@example.com').first()
        now = datetime.utcnow()
        job = Job(
            company_id=company.id,
            category_id=category.id,
            posted_by=employer.id,
            title='Analytics Regression Role',
            slug=f'analytics-regression-{uuid.uuid4().hex[:8]}',
            description='A published role used to exercise analytics.',
            summary='Analytics regression role.',
            employment_type='full-time',
            experience_level='mid',
            location_type='remote',
            country='Rwanda',
            city='Kigali',
            application_type='internal',
            status='published',
            is_active=True,
            published_at=now,
            expires_at=now + timedelta(days=30),
            opportunity_type='full_time_job',
        )
        db.session.add(job)
        db.session.flush()

        busy = Application(
            job_id=job.id, applicant_id=candidate.id, status='preparing', created_at=now,
        )
        legacy = Application(
            job_id=job.id, applicant_id=outsider.id, status='submitted', created_at=now,
        )
        db.session.add_all([busy, legacy])
        db.session.flush()
        # Production still has legacy rows with a NULL status; Flask sorts JSON
        # keys, so a None key would turn the response into a 500.
        db.session.execute(
            text('UPDATE applications SET status = NULL WHERE id = :id'),
            {'id': legacy.id},
        )
        db.session.commit()
        job_id = job.id

    other_employer = _add_employer(flask_app, prefix='analytics-other')

    for token, expected_status in (
        (users['employer']['token'], 200),
        (users['admin']['token'], 200),
        (other_employer['token'], 403),
        (users['candidate']['token'], 403),
    ):
        response = client.get(f'/api/jobs/{job_id}/analytics', headers=auth(token))
        assert response.status_code == expected_status, response.get_json()
        if expected_status != 200:
            continue
        body = response.get_json()
        assert body['job']['id'] == job_id
        analytics = body['applicationAnalytics']
        assert analytics['totalApplications'] == 2
        assert analytics['statusBreakdown'] == {'preparing': 1, 'submitted': 1}
        assert all(isinstance(key, str) for key in analytics['statusBreakdown'])
        assert isinstance(analytics['dailyApplications'], list)
        metrics = body['performanceMetrics']
        assert set(metrics) == {
            'views', 'applications', 'bookmarks', 'conversionRate', 'bookmarkRate',
        }
        assert metrics['applications'] == 2


def test_non_public_opportunity_details_are_previewable_by_owner_and_admin(client, users, flask_app):
    """Draft, paused and closed listings are previewable only by their managers."""
    with flask_app.app_context():
        company = Company.query.filter_by(slug='umutara-labs').first()
        company_id = company.id

    colleague = _add_employer(flask_app, prefix='preview-colleague', company_id=company_id)
    unrelated = _add_employer(flask_app, prefix='preview-unrelated')

    owner_auth = auth(users['employer']['token'])
    admin_auth = auth(users['admin']['token'])
    candidate_auth = auth(users['candidate']['token'])
    colleague_auth = auth(colleague['token'])
    unrelated_auth = auth(unrelated['token'])

    def assert_detail_access(kind, ref_id, expected_status, expected_open):
        for headers in ({}, candidate_auth, unrelated_auth):
            response = client.get(f'/api/opportunities/{kind}/{ref_id}', headers=headers)
            assert response.status_code == 404, (kind, ref_id, response.get_json())
        for headers in (owner_auth, admin_auth, colleague_auth):
            response = client.get(f'/api/opportunities/{kind}/{ref_id}', headers=headers)
            assert response.status_code == 200, response.get_json()
            _opportunity_statuses(response.get_json()['opportunity'], expected_status, expected_open)

    def assert_legacy_job_access(job_id, expected_status, expected_open):
        for headers in ({}, candidate_auth, unrelated_auth):
            response = client.get(f'/api/jobs/{job_id}', headers=headers)
            assert response.status_code == 404, response.get_json()
        for headers in (owner_auth, admin_auth, colleague_auth):
            response = client.get(f'/api/jobs/{job_id}', headers=headers)
            assert response.status_code == 200, response.get_json()
            body = response.get_json()
            assert body['status'] == expected_status
            assert body['is_open'] is expected_open

    deadline = (datetime.utcnow() + timedelta(days=30)).strftime('%Y-%m-%d')

    # --- Job lifecycle: draft -> published -> paused -> closed ---
    created_job = client.post('/api/career/opportunities', headers=owner_auth, json={
        'opportunity_type': 'contract_job',
        'title': f'Preview Contract Role {uuid.uuid4().hex[:6]}',
        'description': 'A contract role used to test non-public previews.',
        'summary': 'Preview contract role.',
        'city': 'Kigali',
        'country': 'Rwanda',
        'location_type': 'hybrid',
        'employment_type': 'contract',
        'experience_level': 'senior',
        'required_skills': ['Go', 'PostgreSQL'],
        'years_experience_min': 4,
        'compensation': {'min': 4000, 'max': 6000, 'currency': 'USD', 'period': 'monthly'},
        'apply': {'mode': 'external', 'url': 'https://example.org/apply/preview'},
        'application_deadline': deadline,
        'details': {'duration_months': 6},
        'status': 'draft',
    })
    assert created_job.status_code == 201, created_job.get_json()
    job_id = created_job.get_json()['opportunity']['ref_id']

    with flask_app.app_context():
        views_before = db.session.get(Job, job_id).view_count or 0

    assert_detail_access('job', job_id, 'draft', False)
    assert_legacy_job_access(job_id, 'draft', False)

    # Previewing a non-public listing must not inflate its public view count.
    with flask_app.app_context():
        assert (db.session.get(Job, job_id).view_count or 0) == views_before

    published = client.put(
        f'/api/career/opportunities/{job_id}', headers=owner_auth, json={'status': 'published'},
    )
    assert published.status_code == 200, published.get_json()
    public_job = client.get(f'/api/opportunities/job/{job_id}')
    assert public_job.status_code == 200, public_job.get_json()
    _opportunity_statuses(public_job.get_json()['opportunity'], 'published', True)
    public_legacy_job = client.get(f'/api/jobs/{job_id}')
    assert public_legacy_job.status_code == 200, public_legacy_job.get_json()
    assert public_legacy_job.get_json()['status'] == 'published'
    assert public_legacy_job.get_json()['is_open'] is True

    for status in ('paused', 'closed'):
        changed = client.put(
            f'/api/career/opportunities/{job_id}',
            headers=owner_auth,
            json={'status': status},
        )
        assert changed.status_code == 200, changed.get_json()
        assert_detail_access('job', job_id, status, False)
        assert_legacy_job_access(job_id, status, False)

    # --- Scholarship lifecycle: draft -> published -> paused -> closed ---
    created_scholarship = client.post('/api/career/opportunities', headers=owner_auth, json={
        'opportunity_type': 'scholarship',
        'title': f'Preview Scholarship {uuid.uuid4().hex[:6]}',
        'description': 'Funding used to test non-public previews.',
        'application_deadline': deadline,
        'apply': {'mode': 'external', 'url': 'https://example.org/apply/preview-scholarship'},
        'compensation': {'min': 2000, 'max': 8000, 'currency': 'USD', 'period': 'one-time'},
        'details': {'study_level': 'graduate', 'funding_type': 'partial'},
        'status': 'draft',
    })
    assert created_scholarship.status_code == 201, created_scholarship.get_json()
    scholarship_id = created_scholarship.get_json()['opportunity']['ref_id']

    assert_detail_access('scholarship', scholarship_id, 'draft', False)

    published = client.put(
        f'/api/career/opportunities/{scholarship_id}',
        headers=owner_auth,
        json={'status': 'published', 'kind': 'scholarship'},
    )
    assert published.status_code == 200, published.get_json()
    public_scholarship = client.get(f'/api/opportunities/scholarship/{scholarship_id}')
    assert public_scholarship.status_code == 200, public_scholarship.get_json()
    _opportunity_statuses(public_scholarship.get_json()['opportunity'], 'published', True)

    for status in ('paused', 'closed'):
        changed = client.put(
            f'/api/career/opportunities/{scholarship_id}',
            headers=owner_auth,
            json={'status': status, 'kind': 'scholarship'},
        )
        assert changed.status_code == 200, changed.get_json()
        assert_detail_access('scholarship', scholarship_id, status, False)

    with flask_app.app_context():
        assert db.session.get(Job, job_id).status == 'closed'
        assert db.session.get(Scholarship, scholarship_id).status == 'closed'
