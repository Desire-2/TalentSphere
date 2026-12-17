"""Integration fixtures for the opportunity platform.

These tests run against the real Flask app and a real (temporary) SQLite
database. No endpoint is mocked; only outbound AI calls are disabled.
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

TEST_DB = os.path.join(tempfile.gettempdir(), 'afritech_platform_test.db')
os.environ['DATABASE_URL'] = f'sqlite:///{TEST_DB}'
os.environ['CAREER_AGENT_LLM'] = 'false'
os.environ.pop('GEMINI_API_KEY', None)
os.environ['SECRET_KEY'] = 'integration-test-secret'

# Delete any database left by a previous run *before* the app is imported.
# The app self-heals missing tables at boot, so importing it can open a pooled
# connection; if that file is removed afterwards SQLite keeps the stale handle
# and every write fails with "attempt to write a readonly database".
if os.path.exists(TEST_DB):
    os.remove(TEST_DB)

from src.main import app  # noqa: E402
from src.models.company import Company  # noqa: E402
from src.models.job import Job, JobCategory  # noqa: E402
from src.models.scholarship import Scholarship, ScholarshipCategory  # noqa: E402
from src.models.user import EmployerProfile, JobSeekerProfile, User, db  # noqa: E402
from src.routes.cv_builder import limiter as cv_limiter  # noqa: E402


@pytest.fixture(scope='session')
def flask_app():
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    app.config.update(TESTING=True)
    cv_limiter.enabled = False
    with app.app_context():
        # Drop any pooled connection opened before the file was removed, so no
        # connection outlives the database it points at.
        db.engine.dispose()
        db.create_all()
        _seed()
        yield app
        db.session.remove()
        db.drop_all()
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)


def _seed():
    category = JobCategory(name='Engineering', slug='engineering', description='Engineering roles')
    scholarship_category = ScholarshipCategory(name='STEM funding', slug='stem-funding')
    db.session.add_all([category, scholarship_category])

    candidate = User(
        email='candidate@example.com',
        first_name='Aline',
        last_name='Mukamana',
        role='job_seeker',
        is_active=True,
        is_verified=True,
        location='Kigali, Rwanda',
    )
    candidate.set_password('Password123!')
    employer = User(
        email='employer@example.com',
        first_name='Eric',
        last_name='Owner',
        role='employer',
        is_active=True,
        is_verified=True,
    )
    employer.set_password('Password123!')
    outsider = User(
        email='outsider@example.com',
        first_name='Out',
        last_name='Sider',
        role='job_seeker',
        is_active=True,
        is_verified=True,
    )
    outsider.set_password('Password123!')
    admin = User(
        email='admin@example.com',
        first_name='Ada',
        last_name='Admin',
        role='admin',
        is_active=True,
        is_verified=True,
    )
    admin.set_password('Password123!')
    db.session.add_all([candidate, employer, outsider, admin])
    db.session.flush()

    company = Company(
        name='Umutara Labs',
        slug='umutara-labs',
        description='A software company in Rwanda.',
        industry='Technology',
        company_size='11-50',
        company_type='startup',
        website='https://umutara.example.com',
        country='Rwanda',
        city='Kigali',
        is_active=True,
        is_verified=True,
    )
    db.session.add(company)
    db.session.flush()
    db.session.add(EmployerProfile(user_id=employer.id, company_id=company.id, is_verified_employer=True))

    profile = JobSeekerProfile(
        user_id=candidate.id,
        professional_title='Backend Software Engineer',
        professional_summary=(
            'Backend engineer focused on Python APIs, PostgreSQL data models and reliable '
            'integrations for education and employment platforms.'
        ),
        years_of_experience=5,
        skills='["Python", "Flask", "PostgreSQL", "Docker"]',
        technical_skills='["Python", "Flask", "PostgreSQL", "Docker"]',
        soft_skills='["Communication"]',
        education_level='bachelor',
        desired_position='Backend Engineer',
        preferred_location='Kigali, Rwanda',
        preferred_work_environment='remote',
        work_authorization='citizen',
        desired_salary_min=20000,
        salary_currency='USD',
    )
    db.session.add(profile)

    outsider_profile = JobSeekerProfile(
        user_id=outsider.id,
        professional_title='Student',
        years_of_experience=0,
        skills='["Excel"]',
        education_level='high_school',
    )
    db.session.add(outsider_profile)
    db.session.flush()

    now = datetime.utcnow()
    internal_job = Job(
        company_id=company.id,
        category_id=category.id,
        posted_by=employer.id,
        title='Backend Engineer',
        slug='backend-engineer-umutara',
        description='Build Flask APIs and PostgreSQL schemas for our learning platform.',
        summary='Backend role working with Python and PostgreSQL.',
        employment_type='full-time',
        experience_level='mid',
        education_requirement='bachelor',
        location_type='remote',
        country='Rwanda',
        city='Kigali',
        is_remote=True,
        salary_min=24000,
        salary_max=36000,
        salary_currency='USD',
        required_skills='["Python", "Flask", "PostgreSQL"]',
        years_experience_min=3,
        application_type='internal',
        requires_resume=True,
        requires_cover_letter=True,
        status='published',
        is_active=True,
        published_at=now - timedelta(days=2),
        expires_at=now + timedelta(days=30),
        opportunity_type='full_time_job',
        details_json='{"employment_type": "full-time", "experience_level": "mid"}',
        verified_source=True,
    )
    external_job = Job(
        company_id=company.id,
        category_id=category.id,
        posted_by=employer.id,
        title='Senior Platform Architect',
        slug='senior-platform-architect',
        description='Lead a global platform architecture team.',
        summary='Senior architecture role.',
        employment_type='full-time',
        experience_level='senior',
        location_type='on-site',
        country='Kenya',
        city='Nairobi',
        required_skills='["Kubernetes", "Go"]',
        years_experience_min=10,
        application_type='external',
        application_url='https://example.com/apply/architect',
        status='published',
        is_active=True,
        published_at=now - timedelta(days=1),
        expires_at=now + timedelta(days=20),
        opportunity_type='full_time_job',
    )
    hackathon = Job(
        company_id=company.id,
        category_id=category.id,
        posted_by=employer.id,
        title='Kigali Climate Hackathon',
        slug='kigali-climate-hackathon',
        description='Build a prototype for climate data access.',
        summary='Two-day hackathon with a cash prize.',
        employment_type='contract',
        experience_level='entry',
        location_type='on-site',
        country='Rwanda',
        city='Kigali',
        required_skills='["Python"]',
        years_experience_min=0,
        application_type='external',
        application_url='https://example.com/hackathon',
        status='published',
        is_active=True,
        published_at=now,
        expires_at=now + timedelta(days=14),
        opportunity_type='hackathon',
        details_json='{"event_dates": "2027-01-20/2027-01-21", "team_size": 4, "prize": 2000}',
    )
    db.session.add_all([internal_job, external_job, hackathon])
    db.session.flush()

    scholarship = Scholarship(
        category_id=scholarship_category.id,
        posted_by=employer.id,
        title='Rwanda Women in STEM Scholarship',
        slug='rwanda-women-stem',
        description='Funding for women pursuing engineering degrees in Rwanda.',
        summary='Full tuition scholarship for STEM students.',
        scholarship_type='merit-based',
        study_level='bachelor',
        field_of_study='engineering',
        country='Rwanda',
        location_type='specific-country',
        amount_min=5000,
        amount_max=10000,
        currency='USD',
        funding_type='full',
        nationality_requirements='["Rwanda"]',
        application_type='external',
        application_url='https://example.com/scholarship',
        application_deadline=now + timedelta(days=45),
        status='published',
        is_active=True,
        published_at=now - timedelta(days=3),
        external_organization_name='STEM Foundation',
        details_json='{"study_level": "bachelor", "funding_amount": 10000}',
    )
    db.session.add(scholarship)
    db.session.commit()


@pytest.fixture()
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture()
def users(flask_app):
    with flask_app.app_context():
        result = {}
        for key, email in (
            ('candidate', 'candidate@example.com'),
            ('employer', 'employer@example.com'),
            ('outsider', 'outsider@example.com'),
            ('admin', 'admin@example.com'),
        ):
            user = User.query.filter_by(email=email).first()
            result[key] = {'id': user.id, 'token': user.generate_token(), 'email': email}
        return result


def auth(token):
    return {'Authorization': f'Bearer {token}'}


@pytest.fixture()
def ids(flask_app):
    with flask_app.app_context():
        internal = Job.query.filter_by(slug='backend-engineer-umutara').first()
        external = Job.query.filter_by(slug='senior-platform-architect').first()
        hackathon = Job.query.filter_by(slug='kigali-climate-hackathon').first()
        scholarship = Scholarship.query.filter_by(slug='rwanda-women-stem').first()
        return {
            'internal_job': internal.id,
            'external_job': external.id,
            'hackathon': hackathon.id,
            'scholarship': scholarship.id,
        }
