"""Unified opportunity discovery, validation, saving and audit helpers.

`Job` is the canonical table for every non-scholarship opportunity type and
`Scholarship` keeps its funding-specific structure. This module normalises both
into one API shape so discovery, saved items, matching and the career agent never
need to special-case the frontend contract.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta

from sqlalchemy import and_, or_

from src.models.job import (
    Job,
    JobBookmark,
    OPPORTUNITY_TYPE_FIELDS,
    OPPORTUNITY_TYPE_LABELS,
    OPPORTUNITY_TYPE_OPTIONAL_FIELDS,
    OPPORTUNITY_TYPES,
)
from src.models.opportunity_platform import (
    AuditLog,
    CandidateCareerPreference,
    OpportunityMatch,
    OpportunityReport,
)
from src.models.scholarship import Scholarship, ScholarshipBookmark
from src.models.user import EmployerProfile, db


KIND_JOB = 'job'
KIND_SCHOLARSHIP = 'scholarship'
OPPORTUNITY_KINDS = (KIND_JOB, KIND_SCHOLARSHIP)

ALL_TYPES = OPPORTUNITY_TYPES + ('scholarship',)

# Presentation contract for the category-specific fields declared in
# OPPORTUNITY_TYPE_FIELDS. `path` marks fields that live on the parent record
# instead of details_json, so the unified composer can map them once instead of
# showing a duplicate "details" input that validation would ignore.
OPPORTUNITY_FIELD_METADATA = {
    'employment_type': {
        'label': 'Employment type', 'input': 'select', 'path': 'employment_type',
        'options': ['full-time', 'part-time', 'contract', 'internship', 'freelance', 'temporary'],
    },
    'experience_level': {
        'label': 'Experience level', 'input': 'select', 'path': 'experience_level',
        'options': ['entry', 'mid', 'senior', 'lead', 'executive'],
    },
    'deadline': {
        'label': 'Application deadline', 'input': 'date', 'path': 'deadline',
        'help': 'Stored as the opportunity deadline; no separate details entry is needed.',
    },
    'application_deadline': {
        'label': 'Application deadline', 'input': 'date', 'path': 'deadline',
        'help': 'Stored as the opportunity deadline; no separate details entry is needed.',
    },
    'hours_per_week': {'label': 'Hours per week', 'input': 'number', 'min': 1, 'max': 168, 'help': 'Expected weekly hours (1-168).'},
    'timezone': {'label': 'Timezone', 'input': 'text', 'placeholder': 'e.g. Africa/Kigali'},
    'work_mode': {'label': 'Work mode', 'input': 'select', 'options': ['on-site', 'hybrid', 'remote']},
    'duration_months': {'label': 'Duration (months)', 'input': 'number', 'min': 0},
    'stipend': {'label': 'Stipend', 'input': 'currency', 'min': 0, 'help': 'Use the currency field below for the amount.'},
    'study_level': {
        'label': 'Study level', 'input': 'text', 'placeholder': 'e.g. undergraduate',
        'options': ['undergraduate', 'graduate', 'postgraduate', 'phd', 'vocational'],
        'help': 'Known levels: undergraduate, graduate, postgraduate, phd, vocational (comma-separate several).',
    },
    'programme_length_months': {'label': 'Programme length (months)', 'input': 'number', 'min': 0},
    'start_date': {'label': 'Start date', 'input': 'date'},
    'tracks': {'label': 'Tracks', 'input': 'tags', 'help': 'Separate multiple tracks with commas.'},
    'focus_area': {'label': 'Focus area', 'input': 'text'},
    'funding_amount': {'label': 'Funding amount', 'input': 'number', 'min': 0},
    'funding_currency': {'label': 'Funding currency', 'input': 'text', 'placeholder': 'e.g. USD'},
    'project_duration_months': {'label': 'Project duration (months)', 'input': 'number', 'min': 0},
    'prize': {'label': 'Prize', 'input': 'text'},
    'team_size': {'label': 'Team size', 'input': 'number', 'min': 1},
    'event_dates': {
        'label': 'Event dates', 'input': 'date_range',
        'placeholder': 'e.g. 2027-05-10 to 2027-05-12',
        'help': 'Start and end dates (YYYY-MM-DD to YYYY-MM-DD).',
    },
    'commitment_hours': {'label': 'Commitment (hours)', 'input': 'number', 'min': 0},
    'duration': {'label': 'Duration', 'input': 'text', 'placeholder': 'e.g. 6 weeks'},
    'cause_area': {'label': 'Cause area', 'input': 'text'},
    'trade': {'label': 'Trade', 'input': 'text'},
    'qualification_awarded': {'label': 'Qualification awarded', 'input': 'text'},
    'rate_min': {'label': 'Minimum rate', 'input': 'number', 'min': 0},
    'rate_max': {'label': 'Maximum rate', 'input': 'number', 'min': 0},
    'rate_currency': {'label': 'Rate currency', 'input': 'text', 'placeholder': 'e.g. USD'},
    'engagement_type': {'label': 'Engagement type', 'input': 'text'},
    'provider': {'label': 'Provider', 'input': 'text'},
    'cost': {'label': 'Cost', 'input': 'number', 'min': 0},
    'certification': {'label': 'Certification', 'input': 'text'},
    'programme_type': {'label': 'Programme type', 'input': 'text'},
    'funding_available': {'label': 'Funding available', 'input': 'text'},
    'research_area': {'label': 'Research area', 'input': 'text'},
    'field_of_study': {'label': 'Field of study', 'input': 'text'},

    # Employment baseline (optional for every employment-style type).
    'department': {'label': 'Department', 'input': 'text'},
    'responsibilities': {'label': 'Responsibilities', 'input': 'long_text'},
    'benefits': {'label': 'Benefits', 'input': 'tags'},
    'working_hours': {'label': 'Working hours', 'input': 'text', 'placeholder': 'e.g. 9:00-17:00, Mon-Fri'},
    'number_of_vacancies': {'label': 'Number of vacancies', 'input': 'number', 'min': 1},
    'required_documents': {'label': 'Required documents', 'input': 'tags'},
    'interview_process': {'label': 'Interview / selection process', 'input': 'long_text'},

    # Internships, apprenticeships, mentorships.
    'learning_objectives': {'label': 'Learning objectives', 'input': 'long_text'},
    'eligibility': {'label': 'Eligibility', 'input': 'long_text'},
    'mentorship': {'label': 'Mentorship / supervision', 'input': 'boolean'},
    'end_date': {'label': 'End date', 'input': 'date'},
    'expected_commitment': {'label': 'Expected commitment', 'input': 'text', 'placeholder': 'e.g. 4 days per week'},
    'entry_requirements': {'label': 'Entry requirements', 'input': 'long_text'},
    'renewal_terms': {'label': 'Renewal terms', 'input': 'text'},
    'equipment_provided': {'label': 'Equipment provided', 'input': 'boolean'},
    'cohort_size': {'label': 'Cohort size', 'input': 'number', 'min': 1},
    'availability': {'label': 'Availability', 'input': 'text'},
    'portfolio_required': {'label': 'Portfolio required', 'input': 'boolean'},

    # Fellowships and research.
    'program_objectives': {'label': 'Programme objectives', 'input': 'long_text'},
    'selection_process': {'label': 'Selection process', 'input': 'long_text'},
    'principal_investigator': {'label': 'Principal investigator', 'input': 'text'},
    'research_objectives': {'label': 'Research objectives', 'input': 'long_text'},
    'deliverables': {'label': 'Expected deliverables', 'input': 'tags'},

    # Grants and funding.
    'eligible_applicants': {'label': 'Eligible applicants', 'input': 'long_text'},
    'eligible_sectors': {'label': 'Eligible sectors', 'input': 'tags'},
    'geographic_eligibility': {'label': 'Geographic eligibility', 'input': 'text'},
    'co_financing': {'label': 'Co-financing requirement', 'input': 'text'},
    'selection_criteria': {'label': 'Selection criteria', 'input': 'long_text'},

    # Competitions, hackathons and awards.
    'theme': {'label': 'Theme', 'input': 'text'},
    'evaluation_criteria': {'label': 'Evaluation criteria', 'input': 'long_text'},
    'stages': {'label': 'Competition stages', 'input': 'tags'},
    'eligible_countries': {'label': 'Eligible countries', 'input': 'tags'},
    'individual_or_team': {
        'label': 'Participation', 'input': 'select',
        'options': ['individual', 'team', 'both'],
    },
    'event_format': {
        'label': 'Event format', 'input': 'select',
        'options': ['in_person', 'online', 'hybrid'],
    },
    'venue': {'label': 'Venue / platform', 'input': 'text'},
    'tools': {'label': 'Tools & technologies', 'input': 'tags'},
    'judging_criteria': {'label': 'Judging criteria', 'input': 'long_text'},
    'award_category': {
        'label': 'Award category', 'input': 'select',
        'options': ['academic', 'innovation', 'community', 'leadership', 'research', 'other'],
    },
    'ceremony_date': {'label': 'Ceremony / announcement date', 'input': 'date'},

    # Training and certification.
    'modules': {'label': 'Modules / topics', 'input': 'tags'},
    'delivery_format': {
        'label': 'Delivery format', 'input': 'select',
        'options': ['in_person', 'online', 'hybrid'],
    },
    'scholarship_available': {'label': 'Scholarship / sponsorship available', 'input': 'boolean'},
    'equipment_required': {'label': 'Required equipment / materials', 'input': 'text'},

    # Entrepreneurship.
    'target_stage': {
        'label': 'Funding stage', 'input': 'select',
        'options': ['idea', 'seed', 'early', 'growth'],
    },

    # Volunteering and community programs.
    'expenses_covered': {'label': 'Expenses covered', 'input': 'boolean'},
    'training_provided': {'label': 'Training provided', 'input': 'boolean'},

    # Exchange programmes.
    'host_institution': {'label': 'Host institution', 'input': 'text'},
    'destination_country': {'label': 'Destination country', 'input': 'text'},
    'language_requirements': {'label': 'Language requirements', 'input': 'tags'},

    # Events and conferences.
    'event_category': {
        'label': 'Event category', 'input': 'select',
        'options': ['conference', 'professional_event', 'seminar', 'workshop', 'meetup', 'community_event', 'other'],
        'help': 'Use "conference" for conferences and "professional_event" for industry events.',
    },
    'target_audience': {'label': 'Target audience', 'input': 'text'},
    'registration_fee': {'label': 'Registration fee', 'input': 'number', 'min': 0},
    'speakers': {'label': 'Speakers / contributors', 'input': 'tags'},

    # Tenders and procurement.
    'procuring_entity': {'label': 'Procuring entity', 'input': 'text'},
    'tender_reference': {'label': 'Tender reference number', 'input': 'text'},
    'procurement_category': {
        'label': 'Procurement category', 'input': 'select',
        'options': ['goods', 'works', 'services', 'consultancy', 'other'],
    },
    'supplier_requirements': {'label': 'Supplier requirements', 'input': 'long_text'},
    'submission_documents': {'label': 'Submission documents', 'input': 'tags'},
    'submission_method': {
        'label': 'Submission method', 'input': 'select',
        'options': ['online_portal', 'email', 'physical_submission', 'hybrid'],
    },
    'opening_date': {'label': 'Opening date', 'input': 'date'},
    'estimated_value': {'label': 'Estimated value', 'input': 'number', 'min': 0},
    'estimated_value_currency': {'label': 'Estimated value currency', 'input': 'text', 'placeholder': 'e.g. USD'},
    'contact_information': {'label': 'Contact information', 'input': 'text'},

    # Partnerships.
    'partnership_type': {
        'label': 'Partnership type', 'input': 'select',
        'options': ['strategic', 'technology', 'research', 'distribution', 'sponsorship', 'other'],
    },
    'target_partners': {'label': 'Target partners', 'input': 'tags'},
    'required_capabilities': {'label': 'Required capabilities', 'input': 'tags'},
    'expected_contribution': {'label': 'Expected contribution', 'input': 'long_text'},

    # Admin-configured / other categories.
    'opportunity_category': {
        'label': 'Category description', 'input': 'text',
        'help': 'Describe what kind of opportunity this is (e.g. residency, prize draw, call for proposals).',
    },

    # Scholarship-specific fields (validated with kind='scholarship').
    'funding_type': {
        'label': 'Funding coverage', 'input': 'select',
        'options': ['full', 'partial', 'tuition-only', 'living-expenses', 'other'],
        'help': 'How much of the study costs the award covers.',
    },
    'min_gpa': {'label': 'Minimum GPA / grade', 'input': 'number', 'min': 0},
    'max_age': {'label': 'Maximum age', 'input': 'number', 'min': 0},
    'duration_years': {'label': 'Duration (years)', 'input': 'number', 'min': 0},
    'renewable': {'label': 'Renewable', 'input': 'boolean'},
    'tuition_coverage': {'label': 'Tuition covered', 'input': 'boolean'},
    'living_allowance': {'label': 'Living allowance', 'input': 'boolean'},
    'travel_allowance': {'label': 'Travel allowance', 'input': 'boolean'},
}


def opportunity_field_catalog():
    """Return presentation metadata for every category-specific field."""
    keys = set(OPPORTUNITY_FIELD_METADATA)
    for fields in OPPORTUNITY_TYPE_FIELDS.values():
        keys.update(fields)
    for fields in OPPORTUNITY_TYPE_OPTIONAL_FIELDS.values():
        keys.update(fields)
    scholarship = category_field_schema('scholarship') or {}
    keys.update(scholarship.get('fields', []))
    keys.update(scholarship.get('optional_fields', []))
    catalog = {}
    for key in sorted(keys):
        metadata = OPPORTUNITY_FIELD_METADATA.get(key, {})
        catalog[key] = {
            'label': metadata.get('label', key.replace('_', ' ').title()),
            'input': metadata.get('input', 'text'),
            **{name: value for name, value in metadata.items() if name not in ('label', 'input')},
        }
    return catalog


SCHOLARSHIP_TYPE_MAP = {
    'fellowship': 'fellowship',
    'grant': 'grant',
    'competition': 'competition',
    'hackathon': 'hackathon',
    'research': 'research',
    'apprenticeship': 'apprenticeship',
    'training': 'training',
    'entrepreneurship': 'entrepreneurship',
    'volunteering': 'volunteering',
    'internship': 'internship',
}


class ValidationError(ValueError):
    def __init__(self, errors):
        super().__init__('Invalid opportunity payload')
        self.errors = errors


def json_load(value, default):
    if value in (None, ''):
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        parsed = json.loads(value)
        return parsed
    except (TypeError, ValueError):
        return default


def json_dump(value):
    return json.dumps(value, ensure_ascii=False)


def parse_string_list(value):
    """Normalise a stored list of strings (skills, tags, etc.).

    The unified composer stores JSON arrays, while legacy job forms stored a
    comma-separated string. Accept lists, JSON strings and delimited text so
    older listings never lose their skills when serialised.
    """
    if value in (None, ''):
        return []
    if isinstance(value, (list, tuple)):
        items = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, list):
            items = parsed
        elif isinstance(parsed, str):
            items = re.split(r'[,;\r\n]+', parsed)
        else:
            items = re.split(r'[,;\r\n]+', text)
    else:
        items = [value]
    result = []
    seen = set()
    for item in items:
        if item is None:
            continue
        if isinstance(item, dict):
            item = item.get('name') or item.get('label') or item.get('value') or item.get('skill') or ''
        text = str(item).strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def _text(value):
    return (value or '').strip()


def scholarship_opportunity_type(scholarship):
    raw = (scholarship.scholarship_type or '').lower()
    for needle, mapped in SCHOLARSHIP_TYPE_MAP.items():
        if needle in raw:
            return mapped
    return 'scholarship'


def scholarship_is_open(scholarship):
    return bool(
        scholarship.is_active
        and scholarship.status == 'published'
        and scholarship.application_deadline
        and scholarship.application_deadline > datetime.utcnow()
    )


def job_is_open(job):
    if not (job.is_active and job.status == 'published'):
        return False
    if job.expires_at and job.expires_at <= datetime.utcnow():
        return False
    return True


# ---------------------------------------------------------------------------
# Category-specific validation
# ---------------------------------------------------------------------------

# Scholarships keep their own model; only the deadline is mandatory (it is
# also enforced by the database). Everything else is optional because funding
# arrangements and eligibility vary — a scholarship must never be forced to
# invent full funding, a GPA cut-off or a study level it does not state.
SCHOLARSHIP_REQUIRED_FIELDS = ['application_deadline']
SCHOLARSHIP_OPTIONAL_FIELDS = [
    'study_level', 'field_of_study', 'funding_type', 'min_gpa', 'max_age',
    'duration_years', 'language_requirements', 'eligible_countries',
    'tuition_coverage', 'living_allowance', 'travel_allowance',
    'selection_process', 'renewable',
]


def category_field_schema(opportunity_type):
    """Required + optional field definitions for one opportunity category.

    ``fields`` must be present before publishing; ``optional_fields`` are
    offered by the composer, validated for format when present, and never
    block a save. Scholarship funding lives in the parent compensation columns
    (amount_min/max/currency), so it is deliberately not duplicated here.
    """
    if opportunity_type == 'scholarship':
        return {
            'label': 'Scholarship',
            'fields': SCHOLARSHIP_REQUIRED_FIELDS,
            'optional_fields': SCHOLARSHIP_OPTIONAL_FIELDS,
        }
    if opportunity_type not in OPPORTUNITY_TYPES:
        return None
    return {
        'label': OPPORTUNITY_TYPE_LABELS.get(opportunity_type, opportunity_type),
        'fields': OPPORTUNITY_TYPE_FIELDS.get(opportunity_type, []),
        'optional_fields': OPPORTUNITY_TYPE_OPTIONAL_FIELDS.get(opportunity_type, []),
    }

_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_URL_RE = re.compile(r'^https?://[^\s/$.?#][^\s]*$', re.IGNORECASE)
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_DATE_RANGE_SPLIT = re.compile(r'\s*(?:/|\s+to\s+|\s*[–—]\s+|\s+-\s+)\s*', re.IGNORECASE)


def _is_empty(value):
    return value in (None, '', [], {})


def _field_label(field):
    return OPPORTUNITY_FIELD_METADATA.get(field, {}).get(
        'label', field.replace('_', ' ').title()
    )


def _field_value(field, payload, details):
    """Resolve a schema field: details_json first, then the parent record."""
    metadata = OPPORTUNITY_FIELD_METADATA.get(field, {})
    path = metadata.get('path', field)
    if not _is_empty(details.get(field)):
        return details.get(field)
    if not _is_empty(payload.get(path)):
        return payload.get(path)
    if path != field and not _is_empty(payload.get(field)):
        return payload.get(field)
    if field in details:
        return details.get(field)
    return payload.get(path, payload.get(field))


def _parse_iso_date(value):
    """Return 'YYYY-MM-DD' when the value is a date, else None."""
    text = str(value or '').strip()[:10]
    if not _DATE_RE.match(text):
        return None
    try:
        datetime.strptime(text, '%Y-%m-%d')
    except ValueError:
        return None
    return text


def _parse_date_range(value):
    """Split a date-range field into (start, end) ISO strings (end may be '')."""
    if isinstance(value, (list, tuple)) and value:
        start = _parse_iso_date(value[0])
        end = _parse_iso_date(value[1]) if len(value) > 1 else ''
        return (start, end) if start else None
    parts = [part for part in _DATE_RANGE_SPLIT.split(str(value or '').strip()) if part]
    if not parts:
        return None
    start = _parse_iso_date(parts[0])
    if not start:
        return None
    end = _parse_iso_date(parts[1]) if len(parts) > 1 else ''
    if len(parts) > 1 and not end:
        return None
    return (start, end)


def _validate_field_value(field, value, metadata, errors, warnings):
    """Check one value against its field metadata; return the normalised value.

    Format problems on required or optional fields become field errors. Values
    outside a known option list for multi-value fields become warnings so that
    legacy free-text records keep saving.
    """
    label = metadata.get('label', field.replace('_', ' ').title())
    input_type = metadata.get('input', 'text')
    options = metadata.get('options') or []

    if input_type in ('number', 'currency'):
        try:
            number = float(value)
        except (TypeError, ValueError):
            errors[field] = f'{label} must be a number.'
            return value
        if metadata.get('min') is not None and number < metadata['min']:
            errors[field] = f'{label} must be at least {metadata["min"]}.'
            return value
        if metadata.get('max') is not None and number > metadata['max']:
            errors[field] = f'{label} must be at most {metadata["max"]}.'
            return value
        return int(number) if float(number).is_integer() else number

    if input_type == 'select':
        if options and str(value) not in options:
            errors[field] = f'{label} must be one of: {", ".join(str(o) for o in options)}.'
        return value

    if input_type == 'multi_select':
        items = value if isinstance(value, list) else str(value).split(',')
        items = [str(item).strip() for item in items if str(item).strip()]
        if options:
            unknown = [item for item in items if item not in options]
            if unknown:
                warnings.append({
                    'fields': [field],
                    'message': (
                        f'{label} contains values outside the known list '
                        f'({", ".join(options)}): {", ".join(unknown)}.'
                    ),
                })
        return items

    if input_type == 'date':
        if not _parse_iso_date(value):
            errors[field] = f'{label} must be a date in YYYY-MM-DD format.'
        return value

    if input_type == 'date_range':
        if _parse_date_range(value) is None:
            errors[field] = f'{label} must be dates in YYYY-MM-DD to YYYY-MM-DD format.'
        return value

    if input_type == 'url':
        if not _URL_RE.match(str(value).strip()):
            errors[field] = f'{label} must be a full http(s) URL (https://…).'
        return value

    if input_type == 'email':
        if not _EMAIL_RE.match(str(value).strip()):
            errors[field] = f'{label} must be a valid email address.'
        return value

    if input_type == 'boolean':
        if isinstance(value, bool):
            return value
        normalised = str(value).strip().lower()
        if normalised in ('true', 'yes', '1'):
            return True
        if normalised in ('false', 'no', '0'):
            return False
        errors[field] = f'{label} must be yes or no.'
        return value

    if input_type == 'tags':
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            return [item.strip() for item in value.split(',') if item.strip()]
        errors[field] = f'{label} must be a list of values.'
        return value

    return value


def cross_field_warnings(payload, details):
    """Deterministic contradiction checks across fields (non-blocking)."""
    warnings = []
    details = details if isinstance(details, dict) else {}
    deadline = (
        payload.get('application_deadline')
        or payload.get('deadline')
        or details.get('deadline')
        or details.get('application_deadline')
    )
    deadline_date = _parse_iso_date(deadline)
    start_date = _parse_iso_date(details.get('start_date'))
    if deadline_date and start_date and deadline_date < start_date:
        warnings.append({
            'fields': ['deadline', 'start_date'],
            'message': (
                f'The application deadline ({deadline_date}) is before the '
                f'start date ({start_date}). Check both dates.'
            ),
        })
    today = datetime.utcnow().date().isoformat()
    if deadline_date and deadline_date < today:
        warnings.append({
            'fields': ['deadline'],
            'message': f'The application deadline ({deadline_date}) is in the past.',
        })
    date_range = _parse_date_range(details.get('event_dates'))
    if date_range and date_range[1] and date_range[1] < date_range[0]:
        warnings.append({
            'fields': ['event_dates'],
            'message': (
                f'The event end date ({date_range[1]}) is before the start date '
                f'({date_range[0]}).'
            ),
        })
    compensation = payload.get('compensation') or {}
    try:
        if compensation.get('min') and compensation.get('max'):
            if float(compensation['min']) > float(compensation['max']):
                warnings.append({
                    'fields': ['compensation'],
                    'message': 'The minimum amount is higher than the maximum.',
                })
    except (TypeError, ValueError):
        pass
    return warnings


def validate_opportunity_payload(payload, opportunity_type, kind=KIND_JOB):
    """Validate the shared and category-specific fields for an opportunity.

    Returns ``errors`` (field -> message), the normalised ``details`` dict and
    non-blocking ``warnings`` (contradictions the reviewer should see).
    Raises nothing; callers decide whether to reject or save as draft.
    """
    errors = {}
    warnings = []
    details = payload.get('details') or {}
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            errors['details'] = 'Details must be valid JSON.'
            details = {}
    if not isinstance(details, dict):
        errors['details'] = 'Details must be an object.'
        details = {}

    if not _text(payload.get('title')):
        errors['title'] = 'Title is required.'
    if not _text(payload.get('description')):
        errors['description'] = 'Description is required.'

    schema = category_field_schema(opportunity_type)
    if schema is None:
        errors['opportunity_type'] = 'Unknown opportunity type.'

    required_fields = (schema or {}).get('fields', [])
    optional_fields = (schema or {}).get('optional_fields', [])
    all_fields = list(required_fields) + [f for f in optional_fields if f not in required_fields]

    # Job drafts may be saved while category details are still incomplete; the
    # composer tracks the missing fields and publishing enforces them. Explicit
    # calls without a draft status (and scholarship drafts, which always require
    # a deadline) keep the full required-field check.
    enforce_required = not (
        kind == KIND_JOB and payload.get('status') == 'draft'
    )
    if enforce_required:
        for field in required_fields:
            value = _field_value(field, payload, details)
            if not _is_empty(value):
                continue
            # Deadline is represented on the parent record for scholarships.
            if field == 'application_deadline' and payload.get('application_deadline'):
                continue
            if field == 'deadline' and (payload.get('application_deadline') or payload.get('expires_at')):
                continue
            errors[field] = f'{_field_label(field)} is required for {schema["label"]}.'

    # Format checks and normalisation for every schema field with a value.
    for field in all_fields:
        metadata = OPPORTUNITY_FIELD_METADATA.get(field)
        if metadata is None:
            continue
        raw_details_value = details.get(field)
        value = _field_value(field, payload, details)
        if _is_empty(value):
            continue
        normalised = _validate_field_value(field, value, metadata, errors, warnings)
        if not _is_empty(raw_details_value) and normalised is not raw_details_value:
            details[field] = normalised

    if opportunity_type == 'full_time_job' and payload.get('employment_type') == 'internship':
        errors['employment_type'] = 'Use the internship opportunity type instead.'

    if kind == KIND_JOB and opportunity_type == 'scholarship':
        errors['opportunity_kind'] = 'Scholarships must be created through the scholarship endpoint.'

    # Cross-field sanity: ranges and contradictions.
    for field in ('rate_min', 'rate_max'):
        if details.get(field) is not None and details.get(field) != '':
            try:
                float(details[field])
            except (TypeError, ValueError):
                errors[field] = 'Must be a number.'
    if details.get('rate_min') not in (None, '') and details.get('rate_max') not in (None, ''):
        try:
            if float(details['rate_min']) > float(details['rate_max']):
                errors['rate_max'] = 'Maximum rate must be greater than the minimum.'
        except (TypeError, ValueError):
            pass

    date_range = _parse_date_range(details.get('event_dates'))
    if date_range and date_range[1] and date_range[1] < date_range[0]:
        errors['event_dates'] = 'The event end date cannot be before the start date.'

    compensation = payload.get('compensation') or {}
    try:
        if compensation.get('min') and compensation.get('max'):
            if float(compensation['min']) > float(compensation['max']):
                errors['compensation.max'] = 'Maximum amount must be greater than or equal to the minimum.'
    except (TypeError, ValueError):
        pass

    # A published opportunity must not already be past its deadline.
    if payload.get('status') == 'published':
        deadline_value = (
            payload.get('application_deadline')
            or payload.get('deadline')
            or details.get('deadline')
            or details.get('application_deadline')
        )
        deadline_date = _parse_iso_date(deadline_value)
        today = datetime.utcnow().date().isoformat()
        if deadline_date and deadline_date < today:
            errors['deadline'] = f'The application deadline ({deadline_date}) has already passed.'

    warnings.extend(
        warning for warning in cross_field_warnings(payload, details)
        if not any(field in errors for field in warning['fields'])
    )
    return {'errors': errors, 'details': details, 'warnings': warnings}


# ---------------------------------------------------------------------------
# Unified serialisation
# ---------------------------------------------------------------------------

def _job_apply_info(job):
    return {
        'mode': job.application_type or 'internal',
        'url': job.application_url,
        'email': job.application_email,
        'instructions': job.application_instructions,
        'requires_resume': bool(job.requires_resume),
        'requires_cover_letter': bool(job.requires_cover_letter),
        'requires_portfolio': bool(job.requires_portfolio),
    }


def _scholarship_apply_info(scholarship):
    return {
        'mode': scholarship.application_type or 'external',
        'url': scholarship.application_url,
        'email': scholarship.application_email,
        'instructions': scholarship.application_instructions,
        'required_documents': json_load(scholarship.required_documents, []),
        'requires_transcript': bool(scholarship.requires_transcript),
        'requires_recommendation_letters': bool(scholarship.requires_recommendation_letters),
        'num_recommendation_letters': scholarship.num_recommendation_letters,
        'requires_essay': bool(scholarship.requires_essay),
        'essay_topics': json_load(scholarship.essay_topics, []),
        'requires_portfolio': bool(scholarship.requires_portfolio),
    }


def serialize_job(job, match=None, saved=False):
    company = job.to_dict().get('company') or {}
    details = json_load(job.details_json, {})
    opportunity_type = job.opportunity_type or 'full_time_job'
    deadline = job.application_deadline or job.expires_at
    return {
        'kind': KIND_JOB,
        'ref_id': job.id,
        'id': f'job:{job.id}',
        'opportunity_type': opportunity_type,
        'opportunity_type_label': OPPORTUNITY_TYPE_LABELS.get(opportunity_type, 'Opportunity'),
        'title': job.title,
        'slug': job.slug,
        'summary': job.summary,
        'description': job.description,
        'employment_type': job.employment_type,
        'experience_level': job.experience_level,
        'organization': {
            'name': company.get('name'),
            'logo_url': company.get('logo_url'),
            'website': company.get('website'),
            'is_verified': bool(company.get('is_verified')),
            'is_external': bool(company.get('is_external')),
            'id': company.get('id'),
        },
        'location': {
            'city': job.city,
            'country': job.country,
            'type': job.location_type,
            'is_remote': bool(job.is_remote or job.location_type == 'remote'),
            'display': job.get_location_display() or 'Location not specified',
        },
        'compensation': {
            'min': job.salary_min,
            'max': job.salary_max,
            'currency': job.salary_currency,
            'period': job.salary_period,
            'display': job.get_salary_range(),
        },
        'deadline': deadline.isoformat() if deadline else None,
        'days_until_deadline': job.days_until_expiry(),
        'posted_at': (job.published_at or job.created_at).isoformat() if (job.published_at or job.created_at) else None,
        'source': {
            'name': company.get('name') or job.external_company_name or 'AfriTech Bridge',
            'url': job.source_url,
            'is_external': job.job_source == 'external',
            'verified': bool(job.verified_source),
        },
        'requirements': {
            'skills': parse_string_list(job.required_skills),
            'preferred_skills': parse_string_list(job.preferred_skills),
            'years_experience_min': job.years_experience_min,
            'years_experience_max': job.years_experience_max,
            'education_level': job.education_requirement,
            'experience_level': job.experience_level,
        },
        'details': details,
        'apply': _job_apply_info(job),
        'url': f'/discover/job/{job.id}',
        # Lifecycle. Without these the management lists cannot tell a draft from
        # a published listing and every row renders as "Draft".
        'status': job.status or 'draft',
        'is_active': bool(job.is_active),
        'published_at': job.published_at.isoformat() if job.published_at else None,
        'expires_at': job.expires_at.isoformat() if job.expires_at else None,
        'saved': bool(saved),
        'match': match,
    }


# Scholarship columns that mirror a category field. They are merged into the
# serialised `details` object (without ever overriding an explicit
# details_json entry) so the unified composer, the detail page and the
# structured discovery filters all read the same shape.
SCHOLARSHIP_DETAIL_COLUMNS = (
    'study_level', 'field_of_study', 'funding_type', 'min_gpa', 'max_age',
    'duration_years', 'renewable',
)


def serialize_scholarship(scholarship, match=None, saved=False):
    details = json_load(getattr(scholarship, 'details_json', None), {})
    if not isinstance(details, dict):
        details = {}
    for key in SCHOLARSHIP_DETAIL_COLUMNS:
        if details.get(key) not in (None, '', [], {}):
            continue
        value = getattr(scholarship, key, None)
        if value not in (None, '', [], {}):
            details[key] = value
    opportunity_type = scholarship_opportunity_type(scholarship)
    return {
        'kind': KIND_SCHOLARSHIP,
        'ref_id': scholarship.id,
        'id': f'scholarship:{scholarship.id}',
        'opportunity_type': opportunity_type,
        'opportunity_type_label': OPPORTUNITY_TYPE_LABELS.get(opportunity_type, 'Scholarship'),
        'title': scholarship.title,
        'slug': scholarship.slug,
        'summary': scholarship.summary,
        'description': scholarship.description,
        'organization': {
            'name': scholarship.external_organization_name or 'Scholarship provider',
            'logo_url': scholarship.external_organization_logo,
            'website': scholarship.external_organization_website,
            'is_verified': False,
            'is_external': scholarship.scholarship_source == 'external',
            'id': scholarship.organization_id,
        },
        'location': {
            'city': scholarship.city,
            'country': scholarship.country,
            'type': scholarship.location_type,
            'is_remote': False,
            'display': scholarship.get_location_display(),
        },
        'compensation': {
            'min': scholarship.amount_min,
            'max': scholarship.amount_max,
            'currency': scholarship.currency,
            'period': 'total',
            'display': scholarship.get_amount_range(),
        },
        'deadline': scholarship.application_deadline.isoformat() if scholarship.application_deadline else None,
        'days_until_deadline': scholarship.days_until_deadline() if scholarship.application_deadline else None,
        'posted_at': (scholarship.published_at or scholarship.created_at).isoformat() if (scholarship.published_at or scholarship.created_at) else None,
        'source': {
            'name': scholarship.external_organization_name or 'Scholarship provider',
            'url': scholarship.source_url,
            'is_external': scholarship.scholarship_source == 'external',
            'verified': False,
        },
        'requirements': {
            'min_gpa': scholarship.min_gpa,
            'max_age': scholarship.max_age,
            'study_level': scholarship.study_level,
            'field_of_study': scholarship.field_of_study,
            'nationality_requirements': json_load(scholarship.nationality_requirements, []),
            'gender_requirements': scholarship.gender_requirements,
            'other_requirements': scholarship.other_requirements,
            'eligibility_summary': scholarship.get_eligibility_summary(),
        },
        'details': details,
        'apply': _scholarship_apply_info(scholarship),
        'url': f'/discover/scholarship/{scholarship.id}',
        # See serialize_job: management lists need the lifecycle state.
        'status': scholarship.status or 'draft',
        'is_active': bool(scholarship.is_active),
        'published_at': scholarship.published_at.isoformat() if scholarship.published_at else None,
        'saved': bool(saved),
        'match': match,
    }


def serialize_job_with_match(job, match=None, saved=False):
    data = serialize_job(job)
    data['match'] = match
    data['saved'] = bool(saved)
    return data


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

SORT_MODES = ('newest', 'deadline', 'compensation')


def _like(value, pattern):
    return value.ilike(f'%{pattern}%') if hasattr(value, 'ilike') else None


def _filter_jobs(query, args):
    q = _text(args.get('q'))
    if q:
        like = f'%{q}%'
        query = query.filter(or_(
            Job.title.ilike(like),
            Job.summary.ilike(like),
            Job.description.ilike(like),
        ))
    types = [t for t in (args.get('types') or '').split(',') if t]
    if types:
        query = query.filter(Job.opportunity_type.in_(types))
    remote = args.get('remote')
    if remote in ('true', '1'):
        query = query.filter(or_(Job.is_remote.is_(True), Job.location_type == 'remote'))
    country = _text(args.get('country'))
    if country:
        query = query.filter(Job.country.ilike(f'%{country}%'))
    return query


def _filter_scholarships(query, args):
    """Text/country filtering for scholarships.

    Type filtering happens after serialisation (see ``scholarship_opportunity_type``)
    because a scholarship's category is derived from its free-form
    ``scholarship_type`` string, which cannot be filtered reliably in SQL for
    every taxonomy value.
    """
    q = _text(args.get('q'))
    if q:
        like = f'%{q}%'
        query = query.filter(or_(
            Scholarship.title.ilike(like),
            Scholarship.summary.ilike(like),
            Scholarship.description.ilike(like),
        ))
    country = _text(args.get('country'))
    if country:
        query = query.filter(or_(
            Scholarship.country.ilike(f'%{country}%'),
            Scholarship.location_type == 'any',
        ))
    return query


# Category-specific filters exposed by the Discover sidebar. Each one matches a
# structured value on the serialised item (parent column or details_json) so a
# filter means the same thing in the API, the UI and the tests.
STRUCTURED_FILTERS = (
    'employment_type', 'experience_level', 'study_level', 'funding_type',
    'work_mode', 'delivery_format', 'event_category', 'event_format',
    'procurement_category', 'partnership_type', 'award_category',
    'target_stage', 'individual_or_team',
)

# How a scholarship's taxonomy maps onto the employment filters candidates use.
SCHOLARSHIP_EMPLOYMENT_TYPE = {
    'internship': 'internship',
    'apprenticeship': 'contract',
    'graduate_program': 'full-time',
}


def _matches_scalar(wanted, value):
    if value in (None, '', [], {}):
        return False
    if isinstance(value, (list, tuple)):
        return any(_matches_scalar(wanted, item) for item in value)
    if isinstance(value, bool):
        return str(value).lower() == str(wanted).lower()
    actual = str(value).strip().lower()
    wanted = str(wanted).strip().lower()
    if actual == wanted:
        return True
    # Free-text fields (e.g. "graduate, phd") hold several values.
    return wanted in {part.strip() for part in re.split(r'[,;/|]', actual)}


def _item_structured_value(item, name):
    """Read one structured filter value from a serialised opportunity."""
    if name == 'employment_type':
        if item.get('employment_type'):
            return item['employment_type']
        if item.get('kind') == KIND_SCHOLARSHIP:
            return SCHOLARSHIP_EMPLOYMENT_TYPE.get(item.get('opportunity_type'))
        return None
    if name == 'experience_level':
        return (item.get('requirements') or {}).get('experience_level')
    details = item.get('details') or {}
    if name in details:
        return details[name]
    # Scholarships keep these on the parent record; the serializer mirrors the
    # well-known ones into `details`, but fall back to `requirements` too.
    requirements = item.get('requirements') or {}
    return requirements.get(name)


def matches_structured_filters(item, args):
    """True when the item satisfies every category filter present in ``args``."""
    for name in STRUCTURED_FILTERS:
        wanted = _text(args.get(name))
        if not wanted:
            continue
        if not _matches_scalar(wanted, _item_structured_value(item, name)):
            return False
    return True


def discover_opportunities(args, user=None):
    """Union jobs and scholarships into a single paginated discovery result."""
    page = max(1, int(args.get('page') or 1))
    per_page = min(50, max(1, int(args.get('per_page') or 12)))
    kind_filter = _text(args.get('kind')) or 'all'
    types = [t for t in (args.get('types') or '').split(',') if t]
    deadline_days = args.get('deadline_days')
    deadline_cutoff = None
    if deadline_days not in (None, '', 'any'):
        try:
            deadline_cutoff = datetime.utcnow() + timedelta(days=int(deadline_days))
        except (TypeError, ValueError):
            deadline_cutoff = None

    items = []
    now = datetime.utcnow()

    include_jobs = kind_filter in ('all', KIND_JOB)
    include_scholarships = kind_filter in ('all', KIND_SCHOLARSHIP)
    # A scholarship can carry a mapped category (fellowship, grant, training …)
    # as well as the plain "scholarship" value, so decide inclusion from the
    # whole requested set instead of a fixed whitelist.
    scholarship_types = {t for t in types if t == KIND_SCHOLARSHIP or t in SCHOLARSHIP_TYPE_MAP}
    if types and not scholarship_types and kind_filter == 'all':
        include_scholarships = False
    if types and all(t == KIND_SCHOLARSHIP for t in types):
        include_jobs = False

    if include_jobs:
        q = Job.query.filter(
            Job.is_active.is_(True),
            Job.status == 'published',
            or_(Job.expires_at.is_(None), Job.expires_at > now),
        )
        q = _filter_jobs(q, args)
        if deadline_cutoff:
            q = q.filter(or_(
                Job.application_deadline.is_(None),
                Job.application_deadline <= deadline_cutoff,
                Job.expires_at <= deadline_cutoff,
            ))
        for job in q.limit(500).all():
            items.append(serialize_job(job))

    if include_scholarships:
        s = Scholarship.query.filter(
            Scholarship.is_active.is_(True),
            Scholarship.status == 'published',
            Scholarship.application_deadline > now,
        )
        s = _filter_scholarships(s, args)
        if deadline_cutoff:
            s = s.filter(Scholarship.application_deadline <= deadline_cutoff)
        for scholarship in s.limit(500).all():
            item = serialize_scholarship(scholarship)
            if types and item['opportunity_type'] not in types:
                continue
            items.append(item)

    if types and kind_filter in (KIND_JOB, KIND_SCHOLARSHIP):
        items = [i for i in items if i['opportunity_type'] in types]
    # Category-specific structured filters (employment type, study level,
    # funding coverage, event format …) apply to both kinds.
    items = [i for i in items if matches_structured_filters(i, args)]

    matches = {}
    saved_keys = set()
    if user is not None:
        match_rows = OpportunityMatch.query.filter_by(user_id=user.id).all()
        matches = {(m.opportunity_kind, m.opportunity_ref_id): m.to_dict() for m in match_rows}
        saved_keys = saved_opportunity_keys(user.id)
        for item in items:
            key = (item['kind'], item['ref_id'])
            item['match'] = matches.get(key)
            item['saved'] = key in saved_keys

    sort = _text(args.get('sort')) or ('newest' if user is None else 'relevance')
    if sort == 'deadline':
        items.sort(key=lambda i: i.get('days_until_deadline') if i.get('days_until_deadline') is not None else 10 ** 6)
    elif sort == 'compensation':
        items.sort(key=lambda i: (i.get('compensation') or {}).get('max') or 0, reverse=True)
    elif sort == 'relevance' and user is not None:
        items.sort(key=lambda i: (
            (i.get('match') or {}).get('score') or 0,
            (i.get('match') or {}).get('eligibility_status') == 'eligible',
        ), reverse=True)
    else:
        items.sort(key=lambda i: i.get('posted_at') or '', reverse=True)

    total = len(items)
    start = (page - 1) * per_page
    page_items = items[start:start + per_page]
    facets = {}
    for item in items:
        facets[item['opportunity_type']] = facets.get(item['opportunity_type'], 0) + 1

    return {
        'items': page_items,
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'pages': max(1, math.ceil(total / per_page)),
        },
        'facets': facets,
        'sort': sort,
    }


# ---------------------------------------------------------------------------
# Detail lookup and saving
# ---------------------------------------------------------------------------

def user_can_manage_opportunity(user, kind, record):
    """Whether ``user`` may manage ``record`` (and preview it while non-public).

    Mirrors the ownership rules used by the opportunity authoring endpoints:
    admins manage everything, employers also manage their company's records,
    and other privileged roles manage what they posted themselves.
    """
    if not user or record is None:
        return False
    role = getattr(user, 'role', None)
    if role == 'admin':
        return True
    if getattr(record, 'posted_by', None) == getattr(user, 'id', None):
        return True
    if role == 'employer':
        profile = EmployerProfile.query.filter_by(user_id=user.id).first()
        company_id = profile.company_id if profile else None
        if not company_id:
            return False
        if kind == KIND_JOB:
            return getattr(record, 'company_id', None) == company_id
        if kind == KIND_SCHOLARSHIP:
            return getattr(record, 'organization_id', None) == company_id
    return False


def get_opportunity(kind, ref_id, user=None):
    if kind == KIND_JOB:
        job = db.session.get(Job, ref_id)
        if not job:
            return None, None
        is_open = job_is_open(job)
        if not is_open and not user_can_manage_opportunity(user, KIND_JOB, job):
            return None, None
        data = serialize_job(job)
        data['is_open'] = is_open
        return job, data
    if kind == KIND_SCHOLARSHIP:
        scholarship = db.session.get(Scholarship, ref_id)
        if not scholarship:
            return None, None
        is_open = scholarship_is_open(scholarship)
        if not is_open and not user_can_manage_opportunity(user, KIND_SCHOLARSHIP, scholarship):
            return None, None
        data = serialize_scholarship(scholarship)
        data['is_open'] = is_open
        return scholarship, data
    return None, None


def saved_opportunity_keys(user_id):
    keys = set()
    for bookmark in JobBookmark.query.filter_by(user_id=user_id).all():
        keys.add((KIND_JOB, bookmark.job_id))
    for bookmark in ScholarshipBookmark.query.filter_by(user_id=user_id).all():
        keys.add((KIND_SCHOLARSHIP, bookmark.scholarship_id))
    return keys


def list_saved_opportunities(user):
    data = discover_saved(user)
    return data


def discover_saved(user):
    items = []
    for bookmark in JobBookmark.query.filter_by(user_id=user.id).order_by(JobBookmark.created_at.desc()).all():
        job = db.session.get(Job, bookmark.job_id)
        if job and job_is_open(job):
            item = serialize_job(job, saved=True)
            item['saved_at'] = bookmark.created_at.isoformat() if bookmark.created_at else None
            items.append(item)
    for bookmark in ScholarshipBookmark.query.filter_by(user_id=user.id).order_by(ScholarshipBookmark.created_at.desc()).all():
        scholarship = db.session.get(Scholarship, bookmark.scholarship_id)
        if scholarship and scholarship_is_open(scholarship):
            item = serialize_scholarship(scholarship, saved=True)
            item['saved_at'] = bookmark.created_at.isoformat() if bookmark.created_at else None
            items.append(item)
    return {'items': items, 'total': len(items)}


def save_opportunity(user, kind, ref_id):
    if kind == KIND_JOB:
        if not db.session.get(Job, ref_id):
            return None
        existing = JobBookmark.query.filter_by(user_id=user.id, job_id=ref_id).first()
        if not existing:
            db.session.add(JobBookmark(user_id=user.id, job_id=ref_id))
    elif kind == KIND_SCHOLARSHIP:
        if not db.session.get(Scholarship, ref_id):
            return None
        existing = ScholarshipBookmark.query.filter_by(user_id=user.id, scholarship_id=ref_id).first()
        if not existing:
            db.session.add(ScholarshipBookmark(user_id=user.id, scholarship_id=ref_id))
    else:
        return None
    db.session.commit()
    return True


def unsave_opportunity(user, kind, ref_id):
    if kind == KIND_JOB:
        JobBookmark.query.filter_by(user_id=user.id, job_id=ref_id).delete()
    elif kind == KIND_SCHOLARSHIP:
        ScholarshipBookmark.query.filter_by(user_id=user.id, scholarship_id=ref_id).delete()
    else:
        return None
    db.session.commit()
    return True


# ---------------------------------------------------------------------------
# Preferences, audit, reporting
# ---------------------------------------------------------------------------

def get_or_create_preferences(user):
    preferences = CandidateCareerPreference.query.filter_by(user_id=user.id).first()
    if not preferences:
        preferences = CandidateCareerPreference(user_id=user.id)
        db.session.add(preferences)
        db.session.commit()
    return preferences


def record_audit(actor_id, action, entity_type=None, entity_id=None, metadata=None, ip_address=None):
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata_json=json_dump(metadata or {}),
        ip_address=ip_address,
    )
    db.session.add(entry)
    db.session.commit()
    return entry


def create_report(user, kind, ref_id, reason, details=None):
    if kind not in OPPORTUNITY_KINDS:
        return None
    report = OpportunityReport(
        reporter_id=user.id,
        opportunity_kind=kind,
        opportunity_ref_id=ref_id,
        reason=reason,
        details=details,
    )
    db.session.add(report)
    db.session.commit()
    return report


def profile_skill_set(profile):
    skills = set()
    for value in (profile.skills, profile.technical_skills, profile.soft_skills):
        parsed = json_load(value, [])
        if isinstance(parsed, str):
            parsed = [parsed]
        for item in parsed or []:
            token = re.sub(r'[^a-z0-9+#.]', ' ', str(item).lower()).strip()
            if token:
                skills.add(token)
    return skills
