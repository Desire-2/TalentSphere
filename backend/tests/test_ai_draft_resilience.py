"""Regression tests for AI draft JSON parsing and provider failures."""

from __future__ import annotations

from src.services import opportunity_ai_service as ai_service
from src.services.ai_json import parse_ai_json
from src.services.cv import api_client as api_client_module

from conftest import auth


TEXT = (
    'Product Design Internship in Kigali, Rwanda. Apply by 2027-03-15 at '
    'https://example.org/apply. Required skills: Figma, Python. '
    'We need a designer for 8 months of paid remote work.'
)


def test_parse_ai_json_handles_prose_thinking_and_truncation():
    """No amount of preamble, reasoning or truncation should lose the draft."""
    assert parse_ai_json('') is None
    assert parse_ai_json('plain prose without JSON') is None
    assert parse_ai_json('Sure!\n```json\n{"title": "Design Intern"}\n``` Hope this helps.') == {
        'title': 'Design Intern'
    }
    assert parse_ai_json(
        '<think>I might output {"fake": 1} but will use {"title": "Real"}.</think>'
        '\n{"title": "Real", "category_confidence": "high"}'
    ) == {'title': 'Real', 'category_confidence': 'high'}
    truncated = '{"title": "Real", "application": {"mode": "external", "url": "https://x.dev/apply"}'
    assert parse_ai_json(truncated) == {
        'title': 'Real',
        'application': {'mode': 'external', 'url': 'https://x.dev/apply'},
    }
    assert parse_ai_json('[{"title": "Array wrapped"}]') == {'title': 'Array wrapped'}


def test_extract_opportunity_draft_retries_and_recovers_truncated_json(monkeypatch):
    """A truncated first response is repaired; parsing never discards real fields."""
    responses = [
        '<think>Planning the JSON output with {example} keys.</think>',
        '```json\n{"opportunity_type": "internship", "title": "Design Intern", '
        '"details": {"duration_months": 8}, "required_skills": ["Figma"]}',
    ]

    class FakeClient:
        def __init__(self):
            self.calls = []

        def make_request_with_retry(self, prompt, **kwargs):
            self.calls.append(kwargs)
            return responses.pop(0)

    client = FakeClient()
    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', lambda: client)

    draft = ai_service.extract_opportunity_draft(TEXT)
    assert draft['extraction_method'] == 'ai'
    assert draft['title'] == 'Design Intern'
    assert draft['details']['duration_months'] == 8
    assert draft['opportunity_type'] == 'internship'
    assert len(client.calls) == 2
    assert client.calls[0]['max_tokens'] >= 4096
    assert client.calls[0]['json_mode'] is True
    assert client.calls[1]['json_mode'] is False


def test_extract_opportunity_draft_prefers_fast_nvidia_provider(monkeypatch):
    """The fast shared provider is used directly and skips slow HTTP fallbacks."""
    class FailIfCalled:
        def __init__(self):
            raise AssertionError('CVAPI fallback should not run when NVIDIA succeeds')

    monkeypatch.setattr(
        ai_service,
        '_extract_with_nvidia',
        lambda prompt, timeout: {
            'opportunity_type': 'internship',
            'title': 'Design Intern',
            'details': {'duration_months': 8},
        },
    )
    monkeypatch.setattr(api_client_module, 'CVAPIClient', FailIfCalled)

    draft = ai_service.extract_opportunity_draft(TEXT)
    assert draft['extraction_method'] == 'ai'
    assert draft['title'] == 'Design Intern'
    assert draft['details']['duration_months'] == 8


def test_extract_opportunity_draft_caps_fallback_transport_timeout(monkeypatch):
    """Slow OpenRouter requests cannot outlive the request worker's budget."""
    class FakeClient:
        def __init__(self):
            self.request_timeout = 60
            self.calls = []

        def make_request_with_retry(self, prompt, **kwargs):
            self.calls.append(kwargs)
            return ''

    client = FakeClient()
    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', lambda: client)

    draft = ai_service.extract_opportunity_draft(TEXT)
    assert draft['extraction_method'] == 'fallback'
    assert client.request_timeout <= ai_service._CVAPI_TIMEOUT_CAP_SECONDS
    assert len(client.calls) == 2


def test_extract_opportunity_draft_falls_back_without_inventing_facts(monkeypatch):
    """Empty/unparseable AI output yields an honest, reviewable rules-based draft."""
    class FakeClient:
        def make_request_with_retry(self, prompt, **kwargs):
            return ''

    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', FakeClient)

    draft = ai_service.extract_opportunity_draft(TEXT)
    assert draft['extraction_method'] == 'fallback'
    assert draft['opportunity_type'] == 'internship'
    assert draft['title'] == 'Product Design Internship'
    assert draft['city'] == 'Kigali'
    assert draft['country'] == 'Rwanda'
    assert draft['deadline'] == '2027-03-15'
    assert draft['application']['url'] == 'https://example.org/apply'
    assert draft['required_skills'] == ['Figma', 'Python']
    assert draft['details']['duration_months'] == 8
    assert draft['notes'].startswith('AI extraction was unavailable')
    assert draft['category_confidence'] == 'low'


def test_fallback_does_not_guess_missing_facts(monkeypatch):
    """Unclear fields stay null/empty and are flagged for manual entry."""
    class FakeClient:
        def make_request_with_retry(self, prompt, **kwargs):
            return 'not json at all'

    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', FakeClient)

    draft = ai_service.extract_opportunity_draft(
        'Community volunteer opportunity helping to clean up the park. Bring comfortable shoes.'
    )
    assert draft['extraction_method'] == 'fallback'
    assert draft['deadline'] is None
    assert draft['application']['url'] is None
    assert draft['compensation']['currency'] is None
    assert draft['location_type'] is None
    assert 'commitment_hours' in draft['missing_required_fields']
    assert 'cause_area' in draft['missing_required_fields']


def test_ai_client_passes_structured_output_options(monkeypatch):
    """The shared API client no longer hard-codes temperature and token budget."""
    captured = {}

    class Client(api_client_module.CVAPIClient):
        def __init__(self):
            super().__init__()
            self._rate_limit_wait = lambda: None

        def call_openrouter(self, prompt, **kwargs):
            captured.update(kwargs)
            return '{"ok": true}'

    client = Client()
    result = client.make_request_with_retry(
        'prompt', max_retries=1, temperature=0.1, max_tokens=8192, json_mode=True,
    )
    assert result == '{"ok": true}'
    assert captured == {
        'temperature': 0.1,
        'max_tokens': 8192,
        'json_mode': True,
    }


def test_types_endpoint_exposes_category_field_metadata(client):
    """The composer can render type-specific controls from one shared catalog."""
    response = client.get('/api/opportunities/types')
    assert response.status_code == 200
    body = response.get_json()
    metadata = body['field_metadata']

    from src.models.job import OPPORTUNITY_TYPE_FIELDS

    for fields in OPPORTUNITY_TYPE_FIELDS.values():
        for field in fields:
            assert field in metadata
            assert metadata[field]['label']
            assert metadata[field]['input']

    # Fields that live on the parent record are marked once, not duplicated.
    assert metadata['employment_type']['path'] == 'employment_type'
    assert metadata['experience_level']['path'] == 'experience_level'
    assert metadata['deadline']['path'] == 'deadline'
    assert metadata['funding_amount']['input'] == 'number'
    assert metadata['tracks']['input'] == 'tags'


def test_normalise_promotes_top_level_category_fields(monkeypatch):
    """A model that ignores the nesting rule still yields usable category fields."""
    class FakeClient:
        def make_request_with_retry(self, prompt, **kwargs):
            return (
                '{"opportunity_type": "grant", "title": "Climate Grant", '
                '"funding_amount": 50000, "funding_currency": "USD", "details": {}}'
            )

    monkeypatch.setattr(ai_service, '_extract_with_nvidia', lambda *args, **kwargs: None)
    monkeypatch.setattr(api_client_module, 'CVAPIClient', FakeClient)

    draft = ai_service.extract_opportunity_draft('Climate research funding call in Rwanda for 12 months.')
    assert draft['details']['funding_amount'] == 50000
    assert draft['details']['funding_currency'] == 'USD'
    assert 'funding_amount' not in draft['missing_required_fields']
    assert 'project_duration_months' in draft['missing_required_fields']


def test_draft_endpoint_reports_extraction_method(client, users, monkeypatch):
    """The UI can tell AI extraction from the rules-based fallback."""
    from src.routes import opportunity_management as management

    monkeypatch.setattr(
        management, 'extract_opportunity_draft',
        lambda text, source_url=None, **kwargs: {
            'opportunity_type': 'internship', 'title': 'Design Intern',
            'extraction_method': 'fallback',
        },
    )
    response = client.post(
        '/api/career/opportunities/ai-draft',
        headers=auth(users['employer']['token']),
        json={'text': TEXT},
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()['extraction']['method'] == 'fallback'
