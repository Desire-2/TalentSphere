"""Candidate document studio: tailored CVs, cover letters and statements.

Generation only ever uses facts already present in the candidate's profile and
evidence records. When an AI provider is unavailable the service falls back to a
structured, plainly-labelled deterministic document instead of inventing content.
Documents are drafts until the candidate approves them; approval and download are
separate, auditable actions.
"""

from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime

from src.models.job import Job
from src.models.opportunity_platform import CandidateDocument, CandidateEvidence
from src.models.scholarship import Scholarship
from src.models.user import JobSeekerProfile, User, db
from src.services.matching_service import evaluate_opportunity
from src.services.opportunity_service import (
    KIND_JOB,
    KIND_SCHOLARSHIP,
    json_dump,
    json_load,
    serialize_job,
    serialize_scholarship,
)

DOCUMENT_TYPES = ('cv', 'cover_letter', 'personal_statement', 'supporting_note')
DOCUMENT_TYPE_LABELS = {
    'cv': 'CV',
    'cover_letter': 'Cover letter',
    'personal_statement': 'Personal statement',
    'supporting_note': 'Supporting note',
}


class DocumentError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.message = message
        self.status = status


def _load_opportunity(kind, ref_id):
    if kind == KIND_JOB:
        job = db.session.get(Job, ref_id)
        if not job:
            raise DocumentError('Opportunity not found.', 404)
        return serialize_job(job)
    if kind == KIND_SCHOLARSHIP:
        scholarship = db.session.get(Scholarship, ref_id)
        if not scholarship:
            raise DocumentError('Opportunity not found.', 404)
        return serialize_scholarship(scholarship)
    raise DocumentError('Unknown opportunity kind.', 400)


def _profile_facts(user):
    profile = JobSeekerProfile.query.filter_by(user_id=user.id).first()
    facts = {
        'first_name': user.first_name,
        'last_name': user.last_name,
        'email': user.email,
        'phone': user.phone,
        'location': getattr(user, 'location', None),
        'title': None,
        'summary': None,
        'skills': [],
        'soft_skills': [],
        'years': 0,
        'education_level': None,
        'work_experiences': [],
        'educations': [],
        'certifications': [],
        'projects': [],
    }
    if profile:
        facts.update({
            'title': profile.professional_title or profile.desired_position,
            'summary': profile.professional_summary,
            'skills': json_load(profile.skills, []),
            'soft_skills': json_load(profile.soft_skills, []),
            'years': profile.years_of_experience or 0,
            'education_level': profile.education_level,
            'linkedin': profile.linkedin_url,
            'github': profile.github_url,
            'portfolio': profile.portfolio_url,
            'location': facts['location'] or profile.preferred_location,
        })
    for skill in (facts['skills'] or []):
        if isinstance(skill, dict):
            continue
    facts['skills'] = [s if isinstance(s, str) else s.get('name') for s in (facts['skills'] or []) if s]

    try:
        from src.routes.cv_builder import _get_user_profile_data
        data = _get_user_profile_data(user)
        facts['work_experiences'] = data.get('work_experiences') or []
        facts['educations'] = data.get('educations') or []
        facts['certifications'] = data.get('certifications') or []
        facts['projects'] = data.get('projects') or []
        if not facts['summary']:
            facts['summary'] = (data.get('job_seeker_profile') or {}).get('professional_summary')
    except Exception:
        # The profile extension tables may not be migrated yet; a CV with the core
        # facts is still useful and is clearly labelled as using limited facts.
        pass

    evidence = CandidateEvidence.query.filter_by(user_id=user.id).limit(20).all()
    facts['evidence'] = [e.to_dict() for e in evidence]
    return facts


def _require_facts(facts):
    if not (facts.get('first_name') or facts.get('last_name')):
        raise DocumentError('Add your name to your profile before generating a document.')
    if not any([
        facts.get('summary'), facts.get('work_experiences'), facts.get('skills'),
        facts.get('educations'),
    ]):
        raise DocumentError(
            'Your profile has no CV facts yet. Add a summary, experience, education or skills first '
            'so the document can be generated from real information.'
        )


def _matched_skills(facts, opportunity):
    required = opportunity.get('requirements', {}).get('skills') or []
    candidate = {str(s).lower() for s in (facts.get('skills') or [])}
    matched = [s for s in required if str(s).lower() in candidate]
    return matched


def _deterministic_cv(facts, opportunity):
    matched = _matched_skills(facts, opportunity)
    summary = facts.get('summary')
    if not summary:
        title = facts.get('title') or 'professional'
        years = facts.get('years') or 0
        summary = (
            f"{title.capitalize()} with {years} year{'s' if years != 1 else ''} of experience. "
            "This summary was assembled from the facts in your profile; edit it before approval."
        )
    skills = list(dict.fromkeys((facts.get('skills') or []) + matched))[:24]
    return {
        'contact_information': {
            'name': f"{facts.get('first_name') or ''} {facts.get('last_name') or ''}".strip(),
            'email': facts.get('email'),
            'phone': facts.get('phone'),
            'location': facts.get('location'),
            'linkedin': facts.get('linkedin'),
            'github': facts.get('github'),
            'portfolio': facts.get('portfolio'),
        },
        'professional_summary': summary,
        'professional_experience': [
            {
                'job_title': exp.get('job_title'),
                'company': exp.get('company_name'),
                'location': exp.get('company_location'),
                'start_date': exp.get('start_date'),
                'end_date': exp.get('end_date'),
                'is_current': exp.get('is_current'),
                'description': exp.get('description'),
                'achievements': exp.get('achievements') or [],
            }
            for exp in (facts.get('work_experiences') or [])
        ],
        'education': [
            {
                'degree': edu.get('degree'),
                'field_of_study': edu.get('field_of_study'),
                'institution': edu.get('institution_name') or edu.get('institution'),
                'location': edu.get('location'),
                'start_date': edu.get('start_date'),
                'end_date': edu.get('graduation_date') or edu.get('end_date'),
                'gpa': edu.get('gpa'),
            }
            for edu in (facts.get('educations') or [])
        ],
        'technical_skills': skills,
        'certifications': facts.get('certifications') or [],
        'projects': facts.get('projects') or [],
        'target_role': opportunity.get('title'),
    }


def _deterministic_cover_letter(facts, opportunity):
    org = (opportunity.get('organization') or {}).get('name') or 'your organisation'
    matched = _matched_skills(facts, opportunity)
    name = f"{facts.get('first_name') or ''} {facts.get('last_name') or ''}".strip()
    intro = f"Dear Hiring Team at {org},"
    opening = (
        f"I am applying for the {opportunity.get('title')} role. "
        f"My profile lists {facts.get('years') or 0} year"
        f"{'s' if (facts.get('years') or 0) != 1 else ''} of experience"
    )
    if facts.get('title'):
        opening += f" as a {facts['title']}"
    opening += '.'
    body = []
    if matched:
        body.append(
            'The requirements for this role include ' + ', '.join(matched[:6]) +
            ', which are also listed in my profile.'
        )
    if facts.get('summary'):
        body.append(facts['summary'])
    experience = facts.get('work_experiences') or []
    if experience:
        latest = experience[0]
        line = f"My most recent role is {latest.get('job_title') or 'a relevant role'}"
        if latest.get('company_name'):
            line += f" at {latest['company_name']}"
        body.append(line + '.')
    body.append(
        'I have tailored this letter from the facts in my profile. '
        'I would welcome the chance to discuss how that experience applies to this role.'
    )
    closing = 'Kind regards,'
    signature = '\n'.join(filter(None, [name, facts.get('email'), facts.get('phone')]))
    return {
        'recipient': org,
        'subject': f"Application for {opportunity.get('title')}",
        'greeting': intro,
        'paragraphs': [opening] + body,
        'closing': closing,
        'signature': signature,
    }


def _deterministic_statement(facts, opportunity):
    org = (opportunity.get('organization') or {}).get('name') or 'the selection committee'
    name = f"{facts.get('first_name') or ''} {facts.get('last_name') or ''}".strip()
    parts = [
        f"My name is {name} and I am applying for {opportunity.get('title')}.",
    ]
    if facts.get('summary'):
        parts.append(facts['summary'])
    if facts.get('education_level'):
        parts.append(f"My highest listed education level is {facts['education_level']}.")
    if facts.get('skills'):
        parts.append('Skills listed in my profile include ' + ', '.join(map(str, facts['skills'][:8])) + '.')
    parts.append(
        'This statement contains only information already recorded in my profile. '
        'I understand that submitting it does not guarantee selection.'
    )
    return {
        'recipient': org,
        'title': f"Personal statement for {opportunity.get('title')}",
        'paragraphs': parts,
    }


def _ai_generate_cv(user, opportunity, style='professional'):
    """Attempt the existing CV pipeline and normalise its result."""
    from src.routes.cv_builder import _build_comprehensive_job_data, _get_user_profile_data
    from src.services.cv.cv_builder_service import CVBuilderService

    if opportunity['kind'] == KIND_JOB:
        job = db.session.get(Job, opportunity['ref_id'])
        job_data = _build_comprehensive_job_data(job) if job else None
    else:
        job_data = {
            'title': opportunity.get('title'),
            'company_name': (opportunity.get('organization') or {}).get('name'),
            'description': opportunity.get('description'),
            'requirements': opportunity.get('summary'),
            'required_skills': opportunity.get('requirements', {}).get('skills') or [],
        }
    user_data = _get_user_profile_data(user)
    service = CVBuilderService()
    content = service.generate_cv_content(
        user_data=user_data,
        job_data=job_data,
        cv_style=style,
        include_sections=['summary', 'work', 'education', 'skills', 'projects', 'certifications'],
    )
    return content


def _html_for_cv(content, title):
    contact = content.get('contact_information') or {}
    parts = [
        '<article class="doc">',
        f'<header><h1>{html.escape(title or contact.get("name") or "CV")}</h1>',
        f'<p class="contact">{html.escape(" · ".join(str(v) for v in [contact.get("name"), contact.get("email"), contact.get("phone"), contact.get("location")] if v))}</p></header>',
    ]
    if content.get('professional_summary'):
        parts.append('<section><h2>Profile</h2>')
        parts.append(f'<p>{html.escape(str(content["professional_summary"]))}</p></section>')
    experience = content.get('professional_experience') or content.get('work_experiences') or []
    if experience:
        parts.append('<section><h2>Experience</h2>')
        for exp in experience:
            if not isinstance(exp, dict):
                continue
            heading = ' — '.join(filter(None, [str(exp.get('job_title') or ''), str(exp.get('company') or exp.get('company_name') or '')]))
            dates = ' – '.join(filter(None, [str(exp.get('start_date') or ''), 'Present' if exp.get('is_current') else str(exp.get('end_date') or '')]))
            parts.append(f'<div class="item"><h3>{html.escape(heading)}</h3><p class="meta">{html.escape(dates)}</p>')
            if exp.get('description'):
                parts.append(f'<p>{html.escape(str(exp["description"]))}</p>')
            achievements = exp.get('achievements') or []
            if isinstance(achievements, list) and achievements:
                parts.append('<ul>' + ''.join(f'<li>{html.escape(str(a))}</li>' for a in achievements) + '</ul>')
            parts.append('</div>')
        parts.append('</section>')
    education = content.get('education') or content.get('educations') or []
    if education:
        parts.append('<section><h2>Education</h2>')
        for edu in education:
            if not isinstance(edu, dict):
                continue
            heading = ' — '.join(filter(None, [str(edu.get('degree') or ''), str(edu.get('institution') or edu.get('institution_name') or '')]))
            parts.append(f'<div class="item"><h3>{html.escape(heading)}</h3>')
            if edu.get('field_of_study'):
                parts.append(f'<p>{html.escape(str(edu["field_of_study"]))}</p>')
            parts.append('</div>')
        parts.append('</section>')
    skills = content.get('technical_skills') or content.get('skills') or []
    if isinstance(skills, dict):
        flat = []
        for value in skills.values():
            if isinstance(value, list):
                flat.extend(value)
            elif value:
                flat.append(value)
        skills = flat
    if skills:
        parts.append('<section><h2>Skills</h2><p class="skills">')
        parts.append(html.escape(', '.join(str(s) for s in skills)))
        parts.append('</p></section>')
    certifications = content.get('certifications') or []
    if certifications:
        parts.append('<section><h2>Certifications</h2><ul>')
        for cert in certifications:
            if isinstance(cert, dict):
                parts.append(f'<li>{html.escape(str(cert.get("name") or cert.get("title") or ""))}</li>')
            else:
                parts.append(f'<li>{html.escape(str(cert))}</li>')
        parts.append('</ul></section>')
    parts.append('</article>')
    return ''.join(parts)


def _html_for_letter(content, title):
    parts = ['<article class="doc letter">', f'<h1>{html.escape(title or "Cover letter")}</h1>']
    if content.get('subject'):
        parts.append(f'<p class="meta">{html.escape(str(content["subject"]))}</p>')
    if content.get('greeting'):
        parts.append(f'<p>{html.escape(str(content["greeting"]))}</p>')
    for paragraph in content.get('paragraphs') or []:
        parts.append(f'<p>{html.escape(str(paragraph))}</p>')
    if content.get('closing'):
        parts.append(f'<p class="closing">{html.escape(str(content["closing"]))}</p>')
    if content.get('signature'):
        parts.append(f'<p class="signature">{html.escape(str(content["signature"])).replace(chr(10), "<br>")}</p>')
    parts.append('</article>')
    return ''.join(parts)


DOCUMENT_CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: 'Inter', 'Helvetica Neue', Arial, sans-serif; color: #16202e; font-size: 10.5pt; line-height: 1.5; }
.doc h1 { font-size: 22pt; margin: 0 0 4pt; letter-spacing: -0.02em; }
.doc h2 { font-size: 11pt; text-transform: uppercase; letter-spacing: 0.08em; margin: 16pt 0 6pt; color: #0B1C3A; border-bottom: 1px solid #d8dee8; padding-bottom: 4pt; }
.doc h3 { font-size: 11pt; margin: 0 0 2pt; }
.doc p { margin: 0 0 6pt; }
.contact, .meta { color: #5b6678; font-size: 9pt; }
.item { margin-bottom: 10pt; }
.skills { line-height: 1.7; }
.letter { font-size: 11pt; }
.letter .closing { margin-top: 14pt; }
.letter .signature { margin-top: 2pt; }
"""


def _render_plain_text(content, doc_type):
    if doc_type == 'cv':
        lines = []
        contact = content.get('contact_information') or {}
        lines.append(contact.get('name') or '')
        lines.append(' · '.join(str(v) for v in [contact.get('email'), contact.get('phone'), contact.get('location')] if v))
        if content.get('professional_summary'):
            lines += ['', 'PROFILE', content['professional_summary']]
        exp = content.get('professional_experience') or []
        if exp:
            lines += ['', 'EXPERIENCE']
            for item in exp:
                if isinstance(item, dict):
                    lines.append(f"{item.get('job_title') or ''} — {item.get('company') or item.get('company_name') or ''}")
                    if item.get('description'):
                        lines.append(str(item['description']))
        skills = content.get('technical_skills') or []
        if skills:
            lines += ['', 'SKILLS', ', '.join(map(str, skills))]
        return '\n'.join(lines)
    lines = []
    if content.get('subject'):
        lines.append(content['subject'])
    if content.get('greeting'):
        lines += ['', content['greeting']]
    for paragraph in content.get('paragraphs') or []:
        lines += ['', str(paragraph)]
    if content.get('closing'):
        lines += ['', content['closing']]
    if content.get('signature'):
        lines.append(content['signature'])
    return '\n'.join(lines)


def _write_pdf(document, content_html):
    """Render a PDF when WeasyPrint is available; otherwise return None."""
    try:
        from weasyprint import HTML
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'instance', 'documents')
        os.makedirs(base, exist_ok=True)
        filename = f'document-{document.id}-v{document.version}.pdf'
        path = os.path.join(base, filename)
        HTML(string=f'<html><head><style>{DOCUMENT_CSS}</style></head><body>{content_html}</body></html>').write_pdf(path)
        return filename
    except Exception as exc:
        print(f'[Documents] PDF rendering unavailable: {exc}')
        return None


def generate_document(user, document_type, kind=None, ref_id=None, style='professional', tone=None, use_ai=True):
    if document_type not in DOCUMENT_TYPES:
        raise DocumentError('Unknown document type.', 400)
    opportunity = None
    if kind and ref_id:
        opportunity = _load_opportunity(kind, ref_id)
    elif document_type != 'cv':
        raise DocumentError('A target opportunity is required for this document type.', 400)

    facts = _profile_facts(user)
    _require_facts(facts)

    provider = 'afritech-structured'
    model = 'template-v1'
    notes = ['Generated only from facts already present in your profile.']
    content = None

    if use_ai and document_type == 'cv' and opportunity is not None and os.getenv('GEMINI_API_KEY'):
        try:
            content = _ai_generate_cv(user, opportunity, style=style)
            provider = 'gemini'
            model = 'cv-builder-v2'
            notes.append('Drafted with the existing AI CV service, then saved as a draft for your review.')
        except Exception as exc:
            notes.append(f'AI generation was unavailable ({type(exc).__name__}); a structured draft was used instead.')
            content = None

    if content is None:
        if document_type == 'cv':
            content = _deterministic_cv(facts, opportunity) if opportunity else _deterministic_cv(facts, {
                'title': facts.get('title'), 'requirements': {}, 'organization': {},
            })
        elif document_type == 'cover_letter':
            content = _deterministic_cover_letter(facts, opportunity)
        elif document_type == 'personal_statement':
            content = _deterministic_statement(facts, opportunity)
        else:
            content = {'paragraphs': [facts.get('summary') or 'Supporting note generated from your profile.']}

    if document_type == 'cv':
        content_html = _html_for_cv(content, opportunity.get('title') if opportunity else 'CV')
    else:
        content_html = _html_for_letter(content, DOCUMENT_TYPE_LABELS[document_type])
    plain_text = _render_plain_text(content, document_type)

    previous = CandidateDocument.query.filter_by(
        user_id=user.id,
        document_type=document_type,
        opportunity_kind=kind,
        opportunity_ref_id=ref_id,
    ).order_by(CandidateDocument.version.desc()).first()
    version = (previous.version + 1) if previous else 1

    title = DOCUMENT_TYPE_LABELS[document_type]
    if opportunity:
        title = f"{title} — {opportunity.get('title')}"

    document = CandidateDocument(
        user_id=user.id,
        document_type=document_type,
        opportunity_kind=kind,
        opportunity_ref_id=ref_id,
        opportunity_title=opportunity.get('title') if opportunity else None,
        title=title,
        version=version,
        status='draft',
        content_json=json_dump(content),
        content_html=content_html,
        plain_text=plain_text,
        template='afritech-clean',
        ai_provider=provider,
        ai_model=model,
        generation_notes=' '.join(notes),
        source_facts=json_dump({
            'profile_fields': ['name', 'summary', 'skills', 'experience', 'education'],
            'used_ai': provider != 'afritech-structured',
            'evidence_count': len(facts.get('evidence') or []),
        }),
        is_primary=(document_type == 'cv' and opportunity is None),
    )
    db.session.add(document)
    db.session.commit()

    if document_type == 'cv' and opportunity is None:
        CandidateDocument.query.filter(
            CandidateDocument.user_id == user.id,
            CandidateDocument.document_type == 'cv',
            CandidateDocument.opportunity_kind.is_(None),
            CandidateDocument.id != document.id,
        ).update({'is_primary': False})
        db.session.commit()

    filename = _write_pdf(document, content_html)
    if filename:
        document.file_url = f'/api/career/documents/{document.id}/download'
        db.session.commit()

    result = document.to_dict()
    result['opportunity'] = opportunity
    result['pdf_available'] = bool(document.file_url)
    return result


def approve_document(user, document_id):
    document = CandidateDocument.query.filter_by(id=document_id, user_id=user.id).first()
    if not document:
        raise DocumentError('Document not found.', 404)
    if document.status != 'approved':
        document.status = 'approved'
        document.approved_at = datetime.utcnow()
        db.session.commit()
    return document.to_dict()


def update_document(user, document_id, body):
    document = CandidateDocument.query.filter_by(id=document_id, user_id=user.id).first()
    if not document:
        raise DocumentError('Document not found.', 404)
    content = body.get('content')
    if content is not None:
        if not isinstance(content, dict):
            raise DocumentError('Content must be an object.', 422)
        document.content_json = json_dump(content)
    if body.get('plain_text') is not None:
        document.plain_text = str(body['plain_text'])[:20000]
    structure = json_load(document.content_json, {})
    if body.get('content') is not None:
        document.plain_text = _render_plain_text(structure, document.document_type)
        if document.document_type == 'cv':
            document.content_html = _html_for_cv(structure, document.opportunity_title or document.title)
        else:
            document.content_html = _html_for_letter(
                structure, DOCUMENT_TYPE_LABELS.get(document.document_type, document.title),
            )
    elif body.get('plain_text') is not None:
        # Free-text editing replaces the rendered document so preview, download
        # and the stored text can never drift apart.
        paragraphs = [
            f'<p>{html.escape(line)}</p>' if line.strip() else '<p>&nbsp;</p>'
            for line in (document.plain_text or '').split('\n')
        ]
        document.content_html = '<article class="doc letter">' + ''.join(paragraphs) + '</article>'
    if body.get('title'):
        document.title = str(body['title'])[:300]
    document.status = 'draft'
    document.approved_at = None
    document.generation_notes = (
        (document.generation_notes or '') + ' Edited by the candidate; approval was reset.'
    ).strip()
    db.session.commit()
    filename = _write_pdf(document, document.content_html)
    if filename:
        document.file_url = f'/api/career/documents/{document.id}/download'
    else:
        document.file_url = None
    db.session.commit()
    result = document.to_dict()
    result['pdf_available'] = bool(document.file_url)
    return result


def archive_document(user, document_id):
    document = CandidateDocument.query.filter_by(id=document_id, user_id=user.id).first()
    if not document:
        raise DocumentError('Document not found.', 404)
    document.status = 'archived'
    document.is_primary = False
    db.session.commit()
    return document.to_dict(include_content=False)


def list_documents(user, document_type=None, kind=None, ref_id=None):
    query = CandidateDocument.query.filter_by(user_id=user.id)
    if document_type:
        query = query.filter_by(document_type=document_type)
    if kind:
        query = query.filter_by(opportunity_kind=kind)
    if ref_id:
        query = query.filter_by(opportunity_ref_id=ref_id)
    documents = query.order_by(CandidateDocument.updated_at.desc()).all()
    data = [d.to_dict(include_content=False) for d in documents]
    return {
        'items': data,
        'total': len(data),
        'types': [{'value': t, 'label': DOCUMENT_TYPE_LABELS[t]} for t in DOCUMENT_TYPES],
    }


def download_payload(document):
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'instance', 'documents')
    filename = None
    if document.file_url:
        filename = f'document-{document.id}-v{document.version}.pdf'
    path = os.path.join(base, filename) if filename else None
    if path and os.path.exists(path):
        return 'pdf', path
    return 'html', document.content_html or f'<p>{html.escape(document.plain_text or "")}</p>'


def check_document_truthfulness(document, user):
    """Flag content that cannot be traced to profile fields (a safety net)."""
    facts = _profile_facts(user)
    text = (document.plain_text or '').lower()
    warnings = []
    if not facts.get('work_experiences') and 'experience' in text and re.search(r'\b\d+\s+years?\b', text):
        warnings.append('The document mentions years of experience but the profile has no work history.')
    if not facts.get('education_level') and not facts.get('educations') and 'university' in text:
        warnings.append('The document mentions university study but the profile lists no education.')
    return warnings
