"""Candidate document studio API: drafts, approval, preview and download."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request

from src.models.opportunity_platform import CandidateDocument
from src.routes.auth import token_required
from src.routes.cv_builder import limiter as generation_limiter
from src.services.document_service import (
    DocumentError,
    approve_document,
    archive_document,
    check_document_truthfulness,
    download_payload,
    generate_document,
    list_documents,
    update_document,
)
from src.services.opportunity_service import record_audit

documents_bp = Blueprint('career_documents', __name__, url_prefix='/api/career/documents')


def _error(message, status=400, **extra):
    payload = {'success': False, 'message': message}
    payload.update(extra)
    return jsonify(payload), status


def _handle(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except DocumentError as exc:
        return _error(exc.message, exc.status)
    except ValueError as exc:
        return _error(str(exc), 422)


@documents_bp.route('', methods=['GET'])
@token_required
def index(current_user):
    kind = request.args.get('kind')
    ref_id = request.args.get('ref_id', type=int)
    data = list_documents(
        current_user,
        document_type=request.args.get('document_type'),
        kind=kind,
        ref_id=ref_id,
    )
    return jsonify({'success': True, **data})


@documents_bp.route('/generate', methods=['POST'])
@token_required
@generation_limiter.limit('12 per hour; 40 per day')
def generate(current_user):
    body = request.get_json(silent=True) or {}
    document_type = body.get('document_type')
    kind = body.get('kind')
    ref_id = body.get('ref_id')
    if kind and not ref_id:
        return _error('ref_id is required when a target opportunity is given.')
    result = _handle(
        generate_document,
        current_user,
        document_type,
        kind,
        int(ref_id) if ref_id else None,
        body.get('style', 'professional'),
        body.get('tone'),
        bool(body.get('use_ai', True)),
    )
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    record_audit(
        current_user.id, 'document.generated', 'candidate_document', result['id'],
        {'type': document_type, 'kind': kind, 'ref_id': ref_id, 'provider': result.get('ai_provider')},
    )
    return jsonify({'success': True, 'document': result}), 201


@documents_bp.route('/<int:document_id>', methods=['GET'])
@token_required
def show(current_user, document_id):
    document = CandidateDocument.query.filter_by(id=document_id, user_id=current_user.id).first()
    if not document:
        return _error('Document not found.', 404)
    data = document.to_dict()
    data['pdf_available'] = bool(document.file_url)
    data['warnings'] = check_document_truthfulness(document, current_user)
    return jsonify({'success': True, 'document': data})


@documents_bp.route('/<int:document_id>', methods=['PUT'])
@token_required
def update(current_user, document_id):
    body = request.get_json(silent=True) or {}
    result = _handle(update_document, current_user, document_id, body)
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    record_audit(current_user.id, 'document.edited', 'candidate_document', document_id)
    return jsonify({'success': True, 'document': result})


@documents_bp.route('/<int:document_id>/approve', methods=['POST'])
@token_required
def approve(current_user, document_id):
    result = _handle(approve_document, current_user, document_id)
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    record_audit(current_user.id, 'document.approved', 'candidate_document', document_id)
    return jsonify({'success': True, 'document': result})


@documents_bp.route('/<int:document_id>', methods=['DELETE'])
@token_required
def archive(current_user, document_id):
    result = _handle(archive_document, current_user, document_id)
    if isinstance(result, tuple) and hasattr(result[0], 'status_code'):
        return result
    record_audit(current_user.id, 'document.archived', 'candidate_document', document_id)
    return jsonify({'success': True, 'document': result})


@documents_bp.route('/<int:document_id>/preview', methods=['GET'])
@token_required
def preview(current_user, document_id):
    document = CandidateDocument.query.filter_by(id=document_id, user_id=current_user.id).first()
    if not document:
        return _error('Document not found.', 404)
    html = document.content_html or '<p>This document has no rendered content.</p>'
    page = (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<style>{_preview_css()}</style></head><body>{html}</body></html>'
    )
    return Response(page, mimetype='text/html')


@documents_bp.route('/<int:document_id>/download', methods=['GET'])
@token_required
def download(current_user, document_id):
    document = CandidateDocument.query.filter_by(id=document_id, user_id=current_user.id).first()
    if not document:
        return _error('Document not found.', 404)
    kind, payload = download_payload(document)
    safe_title = ''.join(ch for ch in document.title if ch.isalnum() or ch in ' -_').strip() or 'document'
    if kind == 'pdf':
        with open(payload, 'rb') as handle:
            data = handle.read()
        return Response(
            data,
            mimetype='application/pdf',
            headers={'Content-Disposition': f'attachment; filename="{safe_title}.pdf"'},
        )
    return jsonify({
        'success': True,
        'format': 'html',
        'message': 'PDF rendering is unavailable in this environment; the HTML preview is returned.',
        'html': payload,
    })


def _preview_css():
    from src.services.document_service import DOCUMENT_CSS
    return DOCUMENT_CSS + 'body{padding:24px;max-width:820px;margin:0 auto;background:#fff;}'
