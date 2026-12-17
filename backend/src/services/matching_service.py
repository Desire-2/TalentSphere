"""Deterministic, explainable opportunity matching.

The score is a transparent weighted sum; eligibility is evaluated separately and
can never be raised by a strong relevance score. Every stored match records the
criteria version, the per-criterion evidence and the missing mandatory
requirements so a candidate can understand (and challenge) the result.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

from src.models.job import Job, OPPORTUNITY_TYPE_LABELS
from src.models.opportunity_platform import CandidateCareerPreference, OpportunityMatch
from src.models.scholarship import Scholarship
from src.models.user import JobSeekerProfile, db
from src.services.opportunity_service import (
    KIND_JOB,
    KIND_SCHOLARSHIP,
    job_is_open,
    json_dump,
    json_load,
    profile_skill_set,
    scholarship_is_open,
    scholarship_opportunity_type,
    serialize_job,
    serialize_scholarship,
)

SCORING_VERSION = 'v1.0'

CRITERIA = (
    {'key': 'skills', 'label': 'Skills overlap', 'weight': 40,
     'description': 'Share of the opportunity’s required skills that appear in your profile.'},
    {'key': 'role', 'label': 'Role and field alignment', 'weight': 20,
     'description': 'Similarity between your target role and the opportunity title and summary.'},
    {'key': 'experience', 'label': 'Experience alignment', 'weight': 15,
     'description': 'How your years of experience compare with the stated requirement.'},
    {'key': 'location', 'label': 'Location and work mode', 'weight': 10,
     'description': 'Match between your preferred locations/work modes and the opportunity.'},
    {'key': 'compensation', 'label': 'Compensation fit', 'weight': 10,
     'description': 'Whether the listed compensation meets your stated minimum.'},
    {'key': 'recency', 'label': 'Freshness', 'weight': 5,
     'description': 'Newer listings score higher because they are more likely to still be active.'},
)

WEIGHTS = {c['key']: c['weight'] for c in CRITERIA}

EDUCATION_ORDER = {
    'high_school': 1,
    'secondary': 1,
    'diploma': 2,
    'associate': 2,
    'bachelor': 3,
    'undergraduate': 3,
    'master': 4,
    'postgraduate': 4,
    'mba': 4,
    'phd': 5,
    'doctorate': 5,
}

STOPWORDS = {
    'the', 'and', 'for', 'with', 'a', 'an', 'of', 'in', 'to', 'on', 'at', 'is',
    'are', 'as', 'or', 'be', 'by', 'from', 'this', 'that', 'will', 'you', 'your',
    'we', 'our', 'role', 'job', 'work', 'team', 'new', 'all', 'who', 'their',
}


def _tokens(value):
    words = re.findall(r'[a-z0-9+#.]+', (value or '').lower())
    return {w for w in words if len(w) > 1 and w not in STOPWORDS}


def _normalise_skill(value):
    return re.sub(r'[^a-z0-9+#.]', ' ', str(value).lower()).strip()


def _job_required_skills(job):
    parsed = json_load(job.required_skills, [])
    if isinstance(parsed, str):
        parsed = [parsed]
    return [str(s) for s in (parsed or []) if str(s).strip()]


def _candidate_skills(profile):
    return profile_skill_set(profile)


def _preference_json(preferences, field, fallback=None):
    if preferences is None:
        return fallback or []
    value = getattr(preferences, field, None)
    return json_load(value, fallback or [])


def _candidate_headline(profile, preferences):
    parts = []
    if profile:
        parts.extend([profile.desired_position, profile.professional_title])
    if preferences:
        parts.extend(_preference_json(preferences, 'target_roles'))
    return ' '.join(str(p) for p in parts if p)


def _candidate_country(profile, preferences):
    countries = _preference_json(preferences, 'preferred_countries')
    if countries:
        return countries[0]
    if profile and profile.preferred_location:
        return profile.preferred_location.split(',')[-1].strip()
    return None


def _candidate_languages(profile):
    parsed = json_load(profile.languages, []) if profile and profile.languages else []
    if isinstance(parsed, str):
        parsed = [parsed]
    return {str(p).lower() for p in (parsed or [])}


def _education_level(value):
    if not value:
        return None
    text = str(value).lower().replace('-', '_').replace(' ', '_')
    for key, rank in EDUCATION_ORDER.items():
        if key in text:
            return rank
    return None


# ---------------------------------------------------------------------------
# Eligibility
# ---------------------------------------------------------------------------

def evaluate_eligibility(profile, preferences, opportunity):
    """Return ``(status, reasons, missing)`` for mandatory criteria only."""
    reasons = []
    missing = []
    unknown = []

    deadline = opportunity.get('deadline')
    if deadline:
        try:
            parsed = datetime.fromisoformat(deadline.replace('Z', '+00:00')).replace(tzinfo=None)
            if parsed <= datetime.utcnow():
                missing.append('The application deadline has passed.')
                return 'ineligible', reasons, missing
        except ValueError:
            pass

    kind = opportunity['kind']
    requirements = opportunity.get('requirements') or {}
    details = opportunity.get('details') or {}

    if kind == KIND_JOB:
        required_years = requirements.get('years_experience_min')
        candidate_years = (profile.years_of_experience if profile else None) or 0
        if required_years:
            if candidate_years < required_years:
                gap = required_years - candidate_years
                label = f'Requires {required_years}+ years of experience; your profile shows {candidate_years}.'
                if gap >= 2:
                    missing.append(label)
                else:
                    unknown.append(label)
            else:
                reasons.append(f'Experience requirement met ({candidate_years} vs {required_years}+ years).')

        requirement_level = _education_level(requirements.get('education_level'))
        candidate_level = _education_level(profile.education_level if profile else None)
        if requirement_level:
            if candidate_level is None:
                unknown.append(
                    f'Requires {requirements.get("education_level")}; add your education level to confirm eligibility.'
                )
            elif candidate_level < requirement_level:
                missing.append(
                    f'Requires {requirements.get("education_level")}; your profile shows '
                    f'{profile.education_level or "an unlisted level"}.'
                )
            else:
                reasons.append('Education requirement met.')

        required_languages = details.get('required_languages') or []
        if required_languages:
            candidate_languages = _candidate_languages(profile)
            missing_languages = [
                lang for lang in required_languages
                if str(lang).lower() not in candidate_languages
            ]
            if missing_languages:
                unknown.append(f'Language requirement to confirm: {", ".join(map(str, missing_languages))}.')
            else:
                reasons.append('Language requirements met.')

    if kind == KIND_SCHOLARSHIP:
        nationality = requirements.get('nationality_requirements') or []
        country = _candidate_country(profile, preferences)
        if nationality:
            normalised = {str(n).strip().lower() for n in nationality}
            if 'any' in normalised or 'all' in normalised:
                reasons.append('Open to all nationalities.')
            elif country and country.lower() in normalised:
                reasons.append(f'Nationality requirement met ({country}).')
            elif country:
                missing.append(f'Restricted to: {", ".join(map(str, nationality))}.')
            else:
                unknown.append('Add your country to confirm nationality eligibility.')

        if requirements.get('max_age'):
            unknown.append(f'Maximum age is {requirements["max_age"]}; add your date of birth to confirm.')
        if requirements.get('min_gpa'):
            unknown.append(f'Minimum GPA is {requirements["min_gpa"]}; add your GPA to confirm.')

        study_level = requirements.get('study_level')
        education = (profile.education_level if profile else None) or ''
        if study_level and education:
            levels = [s for s in str(study_level).lower().replace(';', ',').split(',') if s.strip()]
            if levels and not any(_education_level(education) == _education_level(level) for level in levels):
                # Study level mismatch is a soft signal for funding, not an automatic rejection.
                unknown.append(f'Study level preference is {study_level}; confirm this programme accepts your level.')
            else:
                reasons.append('Study level matches the scholarship.')

    if missing:
        status = 'ineligible'
    elif unknown:
        status = 'needs_confirmation'
    else:
        status = 'eligible'
    return status, reasons, missing + unknown


# ---------------------------------------------------------------------------
# Relevance
# ---------------------------------------------------------------------------

def _skills_score(profile, opportunity):
    required = [_normalise_skill(s) for s in (opportunity.get('requirements', {}).get('skills') or [])]
    required = [s for s in required if s]
    candidate = _candidate_skills(profile) if profile else set()
    if not required:
        return 0.5, 'No specific skills were listed, so skills are scored neutrally.'
    matched = [s for s in required if s in candidate or any(s in c or c in s for c in candidate)]
    ratio = len(set(matched)) / len(set(required))
    if matched:
        evidence = f'Matched {len(set(matched))} of {len(set(required))} required skills: {", ".join(sorted(set(matched))[:8])}.'
    else:
        evidence = 'None of the listed required skills were found in your profile.'
    return ratio, evidence


def _role_score(profile, preferences, opportunity):
    target = _tokens(_candidate_headline(profile, preferences))
    listing = _tokens(f"{opportunity.get('title', '')} {opportunity.get('summary', '')}")
    if not target:
        return 0.4, 'Add a target role to your profile to improve this signal.'
    if not listing:
        return 0.0, 'The opportunity has no title or summary to compare.'
    overlap = target & listing
    ratio = min(1.0, len(overlap) / max(1, min(len(target), 8)))
    if overlap:
        return ratio, f'Shared role language: {", ".join(sorted(overlap)[:6])}.'
    return 0.0, 'No overlap between your target role and this listing.'


def _experience_score(profile, opportunity):
    required = opportunity.get('requirements', {}).get('years_experience_min')
    candidate = (profile.years_of_experience if profile else None) or 0
    if not required:
        return 0.6, 'No minimum experience was listed.'
    if candidate >= required:
        surplus = candidate - required
        return 1.0 if surplus <= 6 else 0.8, f'{candidate} years against a {required}+ year requirement.'
    ratio = max(0.0, 1 - (required - candidate) / max(1, required))
    return ratio, f'{candidate} years against a {required}+ year requirement.'


def _location_score(profile, preferences, opportunity):
    location = opportunity.get('location') or {}
    work_modes = {str(m).lower() for m in _preference_json(preferences, 'work_modes')}
    if location.get('is_remote'):
        if not work_modes or 'remote' in work_modes or 'hybrid' in work_modes:
            return 1.0, 'Remote opportunity and you have not excluded remote work.'
        return 0.2, 'Remote opportunity, but remote work is not in your preferences.'
    preferred = _preference_json(preferences, 'preferred_locations')
    if profile and profile.preferred_location:
        preferred.append(profile.preferred_location)
    if not preferred:
        return 0.6, 'No location preference set; scored neutrally.'
    haystack = ' '.join(
        str(x) for x in [location.get('city'), location.get('country'), location.get('display')] if x
    ).lower()
    for place in preferred:
        token = str(place).lower().split(',')[0].strip()
        if token and token in haystack:
            return 1.0, f'Matches your preferred location ({place}).'
    return 0.1, 'Outside your stated location preferences.'


def _compensation_score(profile, preferences, opportunity):
    pay = opportunity.get('compensation') or {}
    target = None
    if preferences and preferences.min_compensation:
        target = preferences.min_compensation
    elif profile and profile.desired_salary_min:
        target = profile.desired_salary_min
    if not target:
        return 0.6, 'No minimum compensation set; scored neutrally.'
    offer = pay.get('max') or pay.get('min')
    if not offer:
        return 0.4, 'Compensation is not disclosed.'
    if str(pay.get('currency') or '').upper() != str(getattr(preferences, 'currency', None) or (profile.salary_currency if profile else '') or '').upper():
        return 0.5, 'Currency differs from your preference, so compensation was compared cautiously.'
    if offer >= target:
        return 1.0, f'Listed pay meets your minimum ({offer:,}).'
    ratio = max(0.0, offer / target)
    return ratio, f'Listed pay is below your stated minimum ({offer:,} vs {target:,}).'


def _recency_score(opportunity):
    posted = opportunity.get('posted_at')
    if not posted:
        return 0.3, 'Posting date is unknown.'
    try:
        when = datetime.fromisoformat(posted.replace('Z', '+00:00')).replace(tzinfo=None)
    except ValueError:
        return 0.3, 'Posting date could not be read.'
    days = max(0, (datetime.utcnow() - when).days)
    if days <= 7:
        return 1.0, 'Posted in the last week.'
    if days <= 30:
        return 0.7, f'Posted {days} days ago.'
    if days <= 90:
        return 0.4, f'Posted {days} days ago.'
    return 0.1, f'Posted {days} days ago.'


def score_opportunity(profile, preferences, opportunity):
    breakdown = []
    weighted_total = 0.0

    scorers = {
        'skills': lambda: _skills_score(profile, opportunity),
        'role': lambda: _role_score(profile, preferences, opportunity),
        'experience': lambda: _experience_score(profile, opportunity),
        'location': lambda: _location_score(profile, preferences, opportunity),
        'compensation': lambda: _compensation_score(profile, preferences, opportunity),
        'recency': lambda: _recency_score(opportunity),
    }

    for criterion in CRITERIA:
        ratio, evidence = scorers[criterion['key']]()
        ratio = max(0.0, min(1.0, ratio))
        points = round(ratio * criterion['weight'], 1)
        weighted_total += points
        breakdown.append({
            'key': criterion['key'],
            'label': criterion['label'],
            'weight': criterion['weight'],
            'ratio': round(ratio, 3),
            'points': points,
            'evidence': evidence,
        })

    eligibility, reasons, missing = evaluate_eligibility(profile, preferences, opportunity)
    score = int(round(weighted_total))
    strengths = [b['evidence'] for b in sorted(breakdown, key=lambda x: x['points'], reverse=True) if b['points'] > 0][:3]
    improvement = _improvement_actions(breakdown, missing)

    if eligibility == 'ineligible':
        recommendation = 'not_eligible'
        explanation = (
            'You do not currently meet the mandatory requirements for this opportunity. '
            'The relevance score is shown for context only and this role is not recommended.'
        )
    elif score >= 70:
        recommendation = 'strong'
        explanation = 'Strong alignment across skills, role and practical constraints.'
    elif score >= 45:
        recommendation = 'possible'
        explanation = 'Reasonable alignment, with some gaps worth addressing before applying.'
    else:
        recommendation = 'stretch'
        explanation = 'Limited alignment today. Consider the suggested improvements before investing time.'

    return {
        'score': score,
        'relevance_score': score,
        'eligibility_status': eligibility,
        'eligibility_reasons': reasons,
        'missing_requirements': missing,
        'breakdown': {
            'version': SCORING_VERSION,
            'criteria': breakdown,
            'raw_total': round(weighted_total, 2),
        },
        'strengths': strengths,
        'explanation': explanation,
        'improvement_actions': improvement,
        'recommendation': recommendation,
        'scoring_version': SCORING_VERSION,
    }


def _improvement_actions(breakdown, missing):
    actions = []
    for item in breakdown:
        if item['ratio'] >= 0.75:
            continue
        if item['key'] == 'skills':
            actions.append('Add or evidence the missing skills in your profile, or start a short course to close the gap.')
        elif item['key'] == 'role':
            actions.append('Make your target role and headline more specific so matching can compare like with like.')
        elif item['key'] == 'experience':
            actions.append('Strengthen the experience section with measurable outcomes, or target roles at your current level.')
        elif item['key'] == 'location':
            actions.append('Update your preferred locations or work modes if you are open to this opportunity.')
        elif item['key'] == 'compensation':
            actions.append('Adjust your minimum compensation or prioritise roles that publish pay.')
        elif item['key'] == 'recency':
            actions.append('Check the opportunity source for a newer posting.')
    if any('deadline' in m.lower() for m in missing):
        actions.append('This opportunity is closed; save a search instead so new matches reach you.')
    return actions[:4]


# ---------------------------------------------------------------------------
# Persistence and recommendation
# ---------------------------------------------------------------------------

def _match_payload(scores):
    return {
        'score': scores['score'],
        'relevance_score': scores['relevance_score'],
        'eligibility_status': scores['eligibility_status'],
        'eligibility_reasons': json_dump(scores['eligibility_reasons']),
        'breakdown': json_dump(scores['breakdown']),
        'missing_requirements': json_dump(scores['missing_requirements']),
        'strengths': json_dump(scores['strengths']),
        'explanation': scores['explanation'],
        'improvement_actions': json_dump(scores['improvement_actions']),
        'scoring_version': scores['scoring_version'],
        'evaluated_at': datetime.utcnow(),
    }


def evaluate_opportunity(user, kind, ref_id, opportunity=None):
    profile = JobSeekerProfile.query.filter_by(user_id=user.id).first()
    preferences = CandidateCareerPreference.query.filter_by(user_id=user.id).first()

    if opportunity is None:
        if kind == KIND_JOB:
            job = db.session.get(Job, ref_id)
            if not job or not job_is_open(job):
                return None
            opportunity = serialize_job(job)
        elif kind == KIND_SCHOLARSHIP:
            scholarship = db.session.get(Scholarship, ref_id)
            if not scholarship or not scholarship_is_open(scholarship):
                return None
            opportunity = serialize_scholarship(scholarship)
        else:
            return None

    scores = score_opportunity(profile, preferences, opportunity)
    payload = _match_payload(scores)

    row = OpportunityMatch.query.filter_by(
        user_id=user.id, opportunity_kind=kind, opportunity_ref_id=ref_id,
    ).first()
    if not row:
        row = OpportunityMatch(
            user_id=user.id, opportunity_kind=kind, opportunity_ref_id=ref_id,
        )
        db.session.add(row)
    for key, value in payload.items():
        setattr(row, key, value)
    db.session.commit()

    result = row.to_dict()
    result['recommendation'] = scores['recommendation']
    result['opportunity'] = opportunity
    return result


def evaluate_all_for_user(user, limit=60, persist=True):
    profile = JobSeekerProfile.query.filter_by(user_id=user.id).first()
    preferences = CandidateCareerPreference.query.filter_by(user_id=user.id).first()
    results = []

    for job in Job.query.filter(Job.is_active.is_(True), Job.status == 'published').limit(400).all():
        if not job_is_open(job):
            continue
        opportunity = serialize_job(job)
        scores = score_opportunity(profile, preferences, opportunity)
        results.append((scores, opportunity))

    for scholarship in Scholarship.query.filter(
        Scholarship.is_active.is_(True), Scholarship.status == 'published',
    ).limit(200).all():
        if not scholarship_is_open(scholarship):
            continue
        opportunity = serialize_scholarship(scholarship)
        scores = score_opportunity(profile, preferences, opportunity)
        results.append((scores, opportunity))

    results.sort(key=lambda pair: (
        pair[0]['eligibility_status'] == 'eligible',
        pair[0]['score'],
    ), reverse=True)

    items = []
    for scores, opportunity in results[:limit]:
        if persist:
            payload = _match_payload(scores)
            row = OpportunityMatch.query.filter_by(
                user_id=user.id,
                opportunity_kind=opportunity['kind'],
                opportunity_ref_id=opportunity['ref_id'],
            ).first()
            if not row:
                row = OpportunityMatch(
                    user_id=user.id,
                    opportunity_kind=opportunity['kind'],
                    opportunity_ref_id=opportunity['ref_id'],
                )
                db.session.add(row)
            for key, value in payload.items():
                setattr(row, key, value)
        item = dict(opportunity)
        item['match'] = {
            'score': scores['score'],
            'eligibility_status': scores['eligibility_status'],
            'eligibility_reasons': scores['eligibility_reasons'],
            'missing_requirements': scores['missing_requirements'],
            'breakdown': scores['breakdown'],
            'strengths': scores['strengths'],
            'explanation': scores['explanation'],
            'improvement_actions': scores['improvement_actions'],
            'recommendation': scores['recommendation'],
            'scoring_version': scores['scoring_version'],
        }
        items.append(item)

    if persist:
        db.session.commit()

    eligible = [i for i in items if i['match']['eligibility_status'] != 'ineligible']
    return {
        'items': items,
        'recommended': eligible,
        'criteria_version': SCORING_VERSION,
        'total_evaluated': len(results),
        'ineligible_excluded': len(results) - len(eligible),
    }


def breakdown_from_row(row):
    return json_load(row.breakdown, {})


def criteria_document():
    return {
        'version': SCORING_VERSION,
        'criteria': list(CRITERIA),
        'eligibility_rules': [
            'A passed deadline is always ineligible.',
            'A two-or-more year experience shortfall is ineligible; a one-year shortfall needs confirmation.',
            'An education level below the stated requirement is ineligible.',
            'Missing nationality eligibility for a scholarship is ineligible.',
            'Unknown personal data produces needs_confirmation, never a silent pass.',
            'Relevance never overrides eligibility and no score guarantees selection.',
        ],
        'labels': {
            'eligible': 'Meets the mandatory requirements we can check.',
            'needs_confirmation': 'Some mandatory requirements could not be verified from your profile.',
            'ineligible': 'Does not currently meet at least one mandatory requirement.',
        },
    }
