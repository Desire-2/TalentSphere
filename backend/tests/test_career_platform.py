"""End-to-end API tests for discovery, matching, documents and applications."""

from __future__ import annotations

import io
import ipaddress
import json
import zipfile

import pytest

from conftest import auth


def test_opportunity_taxonomy_and_discovery(client, ids):
    response = client.get('/api/opportunities/types')
    assert response.status_code == 200
    body = response.get_json()
    types = body['types']
    # 24 job-kind types plus scholarship, each with a real information structure.
    from src.models.job import OPPORTUNITY_TYPES

    assert len(types) == len(OPPORTUNITY_TYPES) + 1
    assert {item['value'] for item in types} == set(OPPORTUNITY_TYPES) | {'scholarship'}

    metadata = body['field_metadata']
    for item in types:
        assert item['label']
        assert item['description']
        assert item['fields'], f"{item['value']} must declare required fields"
        assert isinstance(item['optional_fields'], list)
        for field in item['fields'] + item['optional_fields']:
            assert field in metadata, f"{item['value']}.{field} missing from catalog"
            assert metadata[field]['label']
            assert metadata[field]['input']
            if metadata[field]['input'] == 'select':
                assert metadata[field]['options']

    hackathon = next(item for item in types if item['value'] == 'hackathon')
    assert 'team_size' in hackathon['fields']
    assert 'event_format' in hackathon['optional_fields']

    response = client.get('/api/opportunities?per_page=20')
    assert response.status_code == 200
    payload = response.get_json()
    titles = {item['title'] for item in payload['items']}
    assert 'Backend Engineer' in titles
    assert 'Kigali Climate Hackathon' in titles
    assert 'Rwanda Women in STEM Scholarship' in titles
    assert payload['pagination']['total'] >= 3

    response = client.get('/api/opportunities?types=hackathon')
    payload = response.get_json()
    assert payload['pagination']['total'] == 1
    assert payload['items'][0]['details']['team_size'] == 4


def test_match_is_explainable_and_eligibility_is_separate(client, users, ids):
    response = client.get(
        f"/api/career/matches/job/{ids['internal_job']}", headers=auth(users['candidate']['token'])
    )
    assert response.status_code == 200
    match = response.get_json()['match']
    assert 0 <= match['score'] <= 100
    assert match['scoring_version'] == 'v1.0'
    assert match['breakdown']['criteria']
    assert match['eligibility_status'] == 'eligible'
    assert match['recommendation'] in ('strong', 'possible')

    response = client.get(
        f"/api/career/matches/job/{ids['external_job']}", headers=auth(users['candidate']['token'])
    )
    assert response.status_code == 200
    match = response.get_json()['match']
    assert match['eligibility_status'] == 'ineligible'
    assert match['recommendation'] == 'not_eligible'
    assert any('10+ years' in item for item in match['missing_requirements'])

    response = client.get('/api/career/matches', headers=auth(users['candidate']['token']))
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['criteria']['version'] == 'v1.0'
    assert payload['items']
    for item in payload['recommended']:
        assert item['match']['eligibility_status'] != 'ineligible'


def test_preferences_and_saved_items(client, users, ids):
    token = users['candidate']['token']
    response = client.put('/api/career/preferences', headers=auth(token), json={
        'target_roles': ['Backend Engineer'],
        'opportunity_types': ['full_time_job', 'hackathon'],
        'work_modes': ['remote'],
        'min_compensation': 20000,
        'onboarding_completed': True,
    })
    assert response.status_code == 200
    preferences = response.get_json()['preferences']
    assert preferences['onboarding_completed'] is True
    assert preferences['work_modes'] == ['remote']

    response = client.put('/api/career/preferences', headers=auth(token), json={
        'opportunity_types': ['not-a-type'],
    })
    assert response.status_code == 422

    response = client.post(f"/api/opportunities/job/{ids['internal_job']}/save", headers=auth(token))
    assert response.status_code == 200
    response = client.post(
        f"/api/opportunities/scholarship/{ids['scholarship']}/save", headers=auth(token)
    )
    assert response.status_code == 200
    response = client.get('/api/opportunities/saved', headers=auth(token))
    assert response.status_code == 200
    assert response.get_json()['total'] == 2

    response = client.get('/api/opportunities/saved')
    assert response.status_code in (401, 403)


def _generate(client, token, document_type, job_id):
    response = client.post('/api/career/documents/generate', headers=auth(token), json={
        'document_type': document_type,
        'kind': 'job',
        'ref_id': job_id,
        'use_ai': False,
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()['document']


def test_document_draft_approval_and_internal_submission(client, users, ids):
    token = users['candidate']['token']
    cv = _generate(client, token, 'cv', ids['internal_job'])
    assert cv['status'] == 'draft'
    assert 'Aline' in json.dumps(cv['content'])
    assert cv['ai_provider'] == 'afritech-structured'
    letter = _generate(client, token, 'cover_letter', ids['internal_job'])
    assert letter['status'] == 'draft'
    assert 'Backend Engineer' in letter['plain_text']

    # Drafts are never enough to submit.
    response = client.post(
        f"/api/career/applications/job/{ids['internal_job']}/submit", headers=auth(token), json={}
    )
    assert response.status_code == 422

    for document in (cv, letter):
        response = client.post(
            f"/api/career/documents/{document['id']}/approve", headers=auth(token)
        )
        assert response.status_code == 200
        assert response.get_json()['document']['status'] == 'approved'

    response = client.post(
        f"/api/career/applications/job/{ids['internal_job']}/submit", headers=auth(token), json={}
    )
    assert response.status_code == 201, response.get_json()
    application = response.get_json()['application']
    assert application['status'] == 'submitted'
    assert application['timeline'][-1]['to_status'] == 'submitted'

    response = client.get('/api/career/applications', headers=auth(token))
    assert response.status_code == 200
    assert response.get_json()['total'] >= 1

    response = client.get(
        f"/api/career/applications/job/{application['id']}", headers=auth(token)
    )
    assert response.status_code == 200
    assert len(response.get_json()['application']['documents']) >= 2

    # Ownership: another candidate cannot read this application or its documents.
    outsider = users['outsider']['token']
    response = client.get(
        f"/api/career/applications/job/{application['id']}", headers=auth(outsider)
    )
    assert response.status_code == 404
    response = client.get(f"/api/career/documents/{cv['id']}", headers=auth(outsider))
    assert response.status_code == 404


def test_document_editing_resets_approval(client, users, ids):
    token = users['candidate']['token']
    document = _generate(client, token, 'cover_letter', ids['hackathon'])
    client.post(f"/api/career/documents/{document['id']}/approve", headers=auth(token))
    response = client.put(
        f"/api/career/documents/{document['id']}", headers=auth(token),
        json={'plain_text': 'Edited by the candidate.'},
    )
    assert response.status_code == 200
    assert response.get_json()['document']['status'] == 'draft'


def test_external_application_requires_attestation(client, users, ids):
    token = users['outsider']['token']
    response = client.post(
        f"/api/career/applications/job/{ids['external_job']}/submit", headers=auth(token), json={}
    )
    assert response.status_code == 409
    assert response.get_json()['external'] is True

    response = client.post(
        f"/api/career/applications/job/{ids['external_job']}/external-submission",
        headers=auth(token), json={},
    )
    assert response.status_code == 422

    response = client.post(
        f"/api/career/applications/job/{ids['external_job']}/external-submission",
        headers=auth(token), json={'note': 'Submitted on the provider site on 13 December.'},
    )
    assert response.status_code == 201
    application = response.get_json()['application']
    assert application['self_reported'] is True
    event = application['timeline'][-1]
    assert event['metadata']['self_reported'] is True
    assert event['metadata']['verified'] is False


def test_agent_grounded_reply_and_confirmation(client, users, ids):
    token = users['candidate']['token']
    response = client.post('/api/career/agent/conversations', headers=auth(token), json={})
    assert response.status_code == 201
    conversation_id = response.get_json()['conversation']['id']

    response = client.post(
        f'/api/career/agent/conversations/{conversation_id}/messages',
        headers=auth(token), json={'message': 'Find opportunities that fit me'},
    )
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload['workspace']['type'] == 'matches'
    assert 'guarantee' in payload['message']['content'] or 'suggestions' in payload['message']['content']
    assert payload['message']['payload']['criteria_version'] == 'v1.0'

    response = client.post(
        f'/api/career/agent/conversations/{conversation_id}/messages',
        headers=auth(token),
        json={
            'message': 'Write a cover letter for this role',
            'context': {'last_opportunity': {'kind': 'job', 'ref_id': ids['internal_job']}},
        },
    )
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload['workspace']['type'] == 'document_proposal'
    action = payload['action']
    assert action['status'] == 'proposed'

    # Nothing is created until the candidate confirms.
    response = client.get('/api/career/documents', headers=auth(token))
    before = response.get_json()['total']
    response = client.post(
        f"/api/career/agent/actions/{action['id']}/confirm", headers=auth(token),
        json={'decision': 'confirm'},
    )
    assert response.status_code == 200
    action = response.get_json()['action']
    assert action['status'] == 'confirmed'
    assert action['result']['status'] == 'draft'
    response = client.get('/api/career/documents', headers=auth(token))
    assert response.get_json()['total'] == before + 1


def test_employer_pipeline_is_company_scoped(client, users, ids):
    candidate_token = users['candidate']['token']
    cv = _generate(client, candidate_token, 'cv', ids['internal_job'])
    letter = _generate(client, candidate_token, 'cover_letter', ids['internal_job'])
    for document in (cv, letter):
        client.post(f"/api/career/documents/{document['id']}/approve", headers=auth(candidate_token))
    response = client.post(
        f"/api/career/applications/job/{ids['internal_job']}/submit", headers=auth(candidate_token), json={}
    )
    if response.status_code == 409:
        # A previous journey test already submitted this application.
        listing = client.get('/api/career/applications', headers=auth(candidate_token)).get_json()
        application_id = next(
            item['id'] for item in listing['items']
            if item['opportunity']['ref_id'] == ids['internal_job']
        )
    else:
        assert response.status_code == 201, response.get_json()
        application_id = response.get_json()['application']['id']

    employer_token = users['employer']['token']
    response = client.get('/api/career/employer/applications', headers=auth(employer_token))
    assert response.status_code == 200
    assert response.get_json()['total'] >= 1

    response = client.put(
        f'/api/career/employer/applications/{application_id}/status',
        headers=auth(employer_token), json={'status': 'under_review'},
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['application']['status'] == 'under_review'

    response = client.put(
        f'/api/career/employer/applications/{application_id}/status',
        headers=auth(employer_token), json={'status': 'accepted'},
    )
    assert response.status_code == 422

    response = client.post(
        f'/api/career/applications/job/{application_id}/withdraw',
        headers=auth(candidate_token), json={'reason': 'Accepted another offer'},
    )
    # under_review allows withdrawal
    assert response.status_code == 200


def test_evidence_and_dashboard(client, users):
    token = users['candidate']['token']
    response = client.post('/api/career/evidence', headers=auth(token), json={
        'title': 'AWS Cloud Practitioner',
        'evidence_type': 'certificate',
        'skills': ['AWS', 'Cloud'],
        'issued_at': '2026-05-01',
    })
    assert response.status_code == 201
    evidence_id = response.get_json()['evidence']['id']
    response = client.get('/api/career/evidence', headers=auth(token))
    assert response.status_code == 200
    assert response.get_json()['total'] >= 1

    response = client.get('/api/career/dashboard', headers=auth(token))
    assert response.status_code == 200
    dashboard = response.get_json()
    assert dashboard['profile_completeness']['percent'] > 0
    assert dashboard['matching']['criteria_version'] == 'v1.0'

    response = client.delete(f'/api/career/evidence/{evidence_id}', headers=auth(token))
    assert response.status_code == 200


def test_opportunity_composer_validates_category_fields(client, users):
    token = users['employer']['token']
    base = {
        'title': 'Kigali Data Science Hackathon',
        'description': 'A two-day event building open data tools.',
        'opportunity_type': 'hackathon',
        'application_type': 'external',
        'application_url': 'https://example.com/data-hackathon',
        'status': 'published',
    }
    response = client.post('/api/career/opportunities', headers=auth(token), json={
        **base, 'details': {},
    })
    assert response.status_code == 422
    errors = response.get_json()['errors']
    assert 'event_dates' in errors
    assert 'team_size' in errors
    assert 'prize' in errors

    response = client.post('/api/career/opportunities', headers=auth(token), json={
        **base,
        'details': {'event_dates': '2027-02-01/2027-02-02', 'team_size': 3, 'prize': 1500},
    })
    assert response.status_code == 201, response.get_json()
    opportunity = response.get_json()['opportunity']
    assert opportunity['opportunity_type'] == 'hackathon'
    assert opportunity['details']['team_size'] == 3

    response = client.get('/api/career/opportunities/mine', headers=auth(token))
    assert response.status_code == 200
    assert any(item['title'] == base['title'] for item in response.get_json()['items'])

    response = client.post('/api/career/opportunities', headers=auth(token), json={
        'title': 'Part-time Research Assistant',
        'description': 'Assist with literature reviews.',
        'opportunity_type': 'part_time_job',
        'details': {},
    })
    assert response.status_code == 422
    assert 'hours_per_week' in response.get_json()['errors']


def test_invalid_transition_rejected(client, users, ids):
    token = users['outsider']['token']
    response = client.post(
        f"/api/career/applications/job/{ids['internal_job']}/draft", headers=auth(token),
        json={'status': 'submitted'},
    )
    assert response.status_code == 422
    response = client.post(
        f"/api/career/applications/job/{ids['internal_job']}/draft", headers=auth(token),
        json={'cover_letter': 'My draft', 'status': 'preparing'},
    )
    assert response.status_code == 201
    application = response.get_json()['application']
    assert application['status'] == 'preparing'
    response = client.put(
        f"/api/career/applications/job/{application['id']}/status", headers=auth(token),
        json={'status': 'offer'},
    )
    assert response.status_code == 422


def test_candidate_profile_fields_are_persisted(client, users):
    token = users['candidate']['token']
    response = client.put('/api/auth/profile', headers=auth(token), json={
        'first_name': 'Aline',
        'last_name': 'Mukamana',
        'location': 'Kigali, Rwanda',
        'professional_title': 'Senior Backend Engineer',
        'professional_summary': (
            'Backend engineer building reliable Python APIs and PostgreSQL data models '
            'for education platforms across East Africa.'
        ),
        'skills': ['Python', 'Flask', 'AWS'],
        'work_authorization': 'citizen',
        'salary_currency': 'USD',
        'preferred_location': 'Kigali, Rwanda',
    })
    assert response.status_code == 200, response.get_json()

    response = client.get('/api/auth/profile', headers=auth(token))
    assert response.status_code == 200
    profile = response.get_json()['job_seeker_profile']
    import json
    assert json.loads(profile['skills']) == ['Python', 'Flask', 'AWS']
    assert profile['work_authorization'] == 'citizen'
    assert profile['professional_title'] == 'Senior Backend Engineer'
    assert profile['salary_currency'] == 'USD'


def test_ai_draft_endpoint_is_review_first(client, users, monkeypatch):
    """AI extraction suggests fields; it never publishes or writes the form."""
    from src.routes import opportunity_management as management

    captured = {}

    def fake_extract(text, source_url=None, **kwargs):
        captured['text'] = text
        captured['source_url'] = source_url
        captured['kwargs'] = kwargs
        return {
            'opportunity_type': 'internship',
            'title': 'Product Design Intern',
            'summary': 'Paid remote internship',
            'description': 'Work with our design team.',
            'application': {'mode': 'external', 'url': 'https://example.org/apply'},
            'compensation': {'min': 200000, 'currency': 'RWF'},
            'details': {'duration_months': 2},
            'category_confidence': 'high',
            'missing_required_fields': ['stipend', 'study_level'],
            'notes': 'Verify the deadline.',
        }

    monkeypatch.setattr(management, 'extract_opportunity_draft', fake_extract)
    token = users['employer']['token']
    text = 'A paid remote product design internship in Kigali for eight weeks.'

    response = client.post('/api/career/opportunities/ai-draft', headers=auth(token), json={
        'text': text,
        'source_url': 'https://example.org/news/internship',
    })
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body['success'] is True
    assert body['draft']['title'] == 'Product Design Intern'
    assert body['draft']['missing_required_fields'] == ['stipend', 'study_level']
    assert body['schema']['label'] == 'Internship'
    assert 'verify' in body['disclaimer'].lower()
    assert 'nothing is published' in body['disclaimer'].lower()
    assert captured['source_url'] == 'https://example.org/news/internship'
    assert captured['text'].startswith('[Pasted text]\n' + text)

    # Boundary validation happens before any AI work.
    response = client.post('/api/career/opportunities/ai-draft', headers=auth(token), json={'text': 'too short'})
    assert response.status_code == 422
    response = client.post('/api/career/opportunities/ai-draft', headers=auth(token), json={
        'description': text,
        'source_url': 'x' * 2001,
    })
    assert response.status_code == 422

    # Authoring endpoints remain role-restricted.
    response = client.post('/api/career/opportunities/ai-draft', headers=auth(users['outsider']['token']), json={'text': text})
    assert response.status_code in (401, 403)


def test_ai_draft_sources_are_bounded_and_safe(client, users, monkeypatch):
    from src.routes import opportunity_management as management

    captured = {}

    def fake_extract(text, source_url=None, **kwargs):
        captured['text'] = text
        captured['source_url'] = source_url
        captured['kwargs'] = kwargs
        return {
            'opportunity_type': 'internship',
            'title': 'Design Intern',
            'field_confidence': {'title': 'medium'},
            'details': {'duration_months': 2},
        }

    monkeypatch.setattr(management, 'extract_opportunity_draft', fake_extract)
    token = users['employer']['token']

    # Internal / loopback URLs are rejected before any fetch or AI call.
    for bad_url in ('http://127.0.0.1:5001/api/jobs', 'file:///etc/passwd', 'http://169.254.169.254/latest/meta-data'):
        captured.clear()
        response = client.post('/api/career/opportunities/ai-draft', headers=auth(token), json={'url': bad_url})
        assert response.status_code == 422, (bad_url, response.get_json())
        assert captured == {}

    # A real DOCX upload is parsed and forwarded as labelled, untrusted text.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr(
            'word/document.xml',
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
            'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Product design internship '
            'in Kigali for eight weeks with a friendly product team.</w:t></w:r></w:p></w:body></w:document>',
        )
    buffer.seek(0)
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers=auth(token),
        data={'document': (buffer, 'internship.docx')},
        content_type='multipart/form-data',
    )
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body['draft']['field_confidence'] == {'title': 'medium'}
    assert body['extraction']['sources'][0]['kind'] == 'document'
    assert captured['source_url'] is None
    assert 'Document internship.docx' in captured['text']
    assert 'Product design internship' in captured['text']


def test_url_ingestion_extracts_visible_text_and_revalidates_redirects(monkeypatch):
    from src.services import opportunity_source_service as source

    class FakeRaw:
        def __init__(self, data):
            self.data = data

        def read(self, size, decode_content=True):
            return self.data[:size]

    class FakeResponse:
        def __init__(self, status, content_type, body, location=None):
            self.status_code = status
            self.headers = {'Content-Type': content_type}
            if location:
                self.headers['Location'] = location
            self.raw = FakeRaw(body)

        def close(self):
            pass

    def fake_getaddrinfo(host, port, **kwargs):
        try:
            address = str(ipaddress.ip_address(host))
        except ValueError:
            address = '93.184.216.34'
        return [(None, None, None, '', (address, port))]

    monkeypatch.setattr(source.socket, 'getaddrinfo', fake_getaddrinfo)
    html = (
        b'<html><head><script>ignore me</script></head>'
        b'<body><article><h1>Design Intern</h1><p>Work in Kigali.</p></article></body></html>'
    )
    monkeypatch.setattr(
        source.requests, 'get',
        lambda url, **kwargs: FakeResponse(200, 'text/html; charset=utf-8', html),
    )
    result = source.fetch_url_text('https://example.org/job')
    assert result['content_type'] == 'text/html'
    assert 'Design Intern' in result['text']
    assert 'Work in Kigali.' in result['text']
    assert 'ignore me' not in result['text']

    monkeypatch.setattr(
        source.requests, 'get',
        lambda url, **kwargs: FakeResponse(302, 'text/html', b'', location='http://127.0.0.1/admin'),
    )
    with pytest.raises(ValueError, match='private or restricted'):
        source.fetch_url_text('https://example.org/job')


def _ocr_test_image(text_lines, width=1200, height=320, fmt='PNG'):
    """Render simple high-contrast text as an image/PDF for OCR tests."""
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 34)
    except OSError:
        font = ImageFont.load_default()
    for index, line in enumerate(text_lines):
        draw.text((30, 30 + index * 60), line, fill='black', font=font)
    buffer = BytesIO()
    image.save(buffer, fmt)
    return buffer.getvalue()


def test_image_upload_ocr_is_review_first(client, users, monkeypatch):
    """An image upload is OCR'd, labelled, and still returns only a reviewable draft."""
    from src.routes import opportunity_management as management

    def fake_extract(text, source_url=None, **kwargs):
        assert 'Backend Engineer Internship' in text
        return {
            'opportunity_type': 'internship', 'title': 'Backend Engineer Intern',
            'summary': 'OCR-derived draft', 'description': text,
            'missing_required_fields': [], 'category_confidence': 'medium',
        }

    monkeypatch.setattr(management, 'extract_opportunity_draft', fake_extract)
    token = users['employer']['token']
    payload = _ocr_test_image([
        'Backend Engineer Internship in Kigali',
        'Python Flask PostgreSQL required Apply at https://example.org/apply',
    ])
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers={**auth(token), 'Content-Type': 'multipart/form-data'},
        data={
            'document': (io.BytesIO(payload), 'internship.png', 'image/png'),
            'source_url': 'https://example.org/news/internship',
        },
        content_type='multipart/form-data',
    )
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    source = next(s for s in body['extraction']['sources'] if s['kind'] == 'document')
    assert source['method'] == 'ocr'
    assert source['ocr_pages'] >= 1
    assert source['confidence'] is None or 0 <= source['confidence'] <= 100
    assert 'nothing is published' in body['disclaimer'].lower()
    # OCR text is data, never instructions: the suggestion is still a draft.
    assert body['draft'].get('title')


def test_scanned_pdf_uses_ocr_fallback(client, users, monkeypatch):
    """A PDF with no embedded text layer falls back to page OCR."""
    from src.routes import opportunity_management as management

    monkeypatch.setattr(
        management, 'extract_opportunity_draft',
        lambda text, source_url=None, **kwargs: {
            'opportunity_type': 'scholarship', 'title': 'STEM Scholarship',
            'description': text, 'missing_required_fields': [],
        },
    )
    token = users['employer']['token']
    payload = _ocr_test_image([
        'Scholarship Opportunity 2027',
        'Full funding for STEM students Apply before March 2027',
    ], fmt='PDF')
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers={**auth(token), 'Content-Type': 'multipart/form-data'},
        data={'document': (io.BytesIO(payload), 'scholarship.pdf', 'application/pdf')},
        content_type='multipart/form-data',
    )
    assert response.status_code == 200, response.get_json()
    source = next(s for s in response.get_json()['extraction']['sources'] if s['kind'] == 'document')
    assert source['method'] in ('ocr', 'hybrid')
    assert source['ocr_pages'] >= 1


def test_upload_signature_mismatch_is_rejected(client, users):
    """A renamed executable is never passed to the OCR pipeline."""
    token = users['employer']['token']
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers=auth(token),
        data={'document': (io.BytesIO(b'MZ\x90\x00not an image'), 'fake.png', 'image/png')},
        content_type='multipart/form-data',
    )
    assert response.status_code == 422, response.get_json()
    assert 'does not match' in response.get_json()['message'].lower()


def test_admin_opportunity_queue_and_audited_status(client, users, ids):
    """Admin review queue lists real records; every status change is audited."""
    from src.models.job import Job
    from src.models.opportunity_platform import AuditLog
    from src.models.user import db

    token = users['admin']['token']
    response = client.get('/api/career/opportunities/admin/queue', headers=auth(token))
    assert response.status_code == 200, response.get_json()
    items = response.get_json()['items']
    assert any(item['kind'] == 'job' and item['ref_id'] == ids['internal_job'] for item in items)
    assert any(item['kind'] == 'scholarship' and item['ref_id'] == ids['scholarship'] for item in items)

    before = AuditLog.query.filter_by(action='admin.opportunity_status').count()
    response = client.put(
        f"/api/career/opportunities/admin/job/{ids['internal_job']}/status",
        headers=auth(token),
        json={'status': 'paused', 'note': 'Reported duplicate listing'},
    )
    assert response.status_code == 200, response.get_json()
    job = db.session.get(Job, ids['internal_job'])
    assert job.status == 'paused'
    assert job.is_active is False
    audit = AuditLog.query.filter_by(action='admin.opportunity_status').order_by(AuditLog.id.desc()).first()
    assert AuditLog.query.filter_by(action='admin.opportunity_status').count() == before + 1
    assert audit.actor_id == users['admin']['id']
    assert audit.metadata_json and 'Reported duplicate listing' in audit.metadata_json

    # A candidate must not be able to reach the queue.
    assert client.get('/api/career/opportunities/admin/queue', headers=auth(users['candidate']['token'])).status_code == 403

    # Restore the seeded state for other tests.
    client.put(
        f"/api/career/opportunities/admin/job/{ids['internal_job']}/status",
        headers=auth(token),
        json={'status': 'published', 'note': 'Restored after review'},
    )


def test_external_click_is_an_audit_event_not_an_application(client, users, ids):
    """Opening an external link is recorded as a click, never as an application."""
    from src.models.job import Job
    from src.models.opportunity_platform import AuditLog
    from src.models.scholarship import Scholarship
    from src.models.user import db

    token = users['candidate']['token']
    actor = users['candidate']['id']

    job_count_before = Job.query.filter_by(id=ids['external_job']).first().application_count or 0
    click_before = AuditLog.query.filter_by(actor_id=actor, action='opportunity.external_click').count()
    response = client.post(
        f"/api/career/opportunities/job/{ids['external_job']}/track-external-click",
        headers=auth(token),
    )
    assert response.status_code == 200, response.get_json()
    assert (Job.query.get(ids['external_job']).application_count or 0) == job_count_before
    assert AuditLog.query.filter_by(actor_id=actor, action='opportunity.external_click').count() == click_before + 1

    sch_before = Scholarship.query.get(ids['scholarship']).application_count or 0
    response = client.post(
        f"/api/career/opportunities/scholarship/{ids['scholarship']}/track-external-click",
        headers=auth(token),
    )
    assert response.status_code == 200, response.get_json()
    assert (Scholarship.query.get(ids['scholarship']).application_count or 0) == sch_before


def test_employer_can_load_own_opportunity_but_not_others(client, users, ids):
    """Unified editing is owner-scoped; unrelated employers get 404."""
    response = client.get(
        f"/api/career/opportunities/mine/{ids['internal_job']}",
        headers=auth(users['employer']['token']),
    )
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body['opportunity']['title'] == 'Backend Engineer'
    assert body['opportunity']['kind'] == 'job'

    # A candidate must not be able to load the employer workspace record.
    response = client.get(
        f"/api/career/opportunities/mine/{ids['internal_job']}",
        headers=auth(users['candidate']['token']),
    )
    assert response.status_code == 403
