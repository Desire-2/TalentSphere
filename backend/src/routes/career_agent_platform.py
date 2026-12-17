"""AI career agent API: conversations, grounded replies and confirmations."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from src.models.opportunity_platform import Conversation
from src.models.user import db
from src.routes.auth import role_required, token_required
from src.routes.cv_builder import limiter as agent_limiter
from src.services.agent_service import (
    agent_capabilities,
    confirm_action,
    create_conversation,
    get_conversation,
    handle_message,
    list_conversations,
)
from src.services.opportunity_service import json_dump, record_audit

agent_bp = Blueprint('career_agent_platform', __name__, url_prefix='/api/career/agent')


def _error(message, status=400, **extra):
    payload = {'success': False, 'message': message}
    payload.update(extra)
    return jsonify(payload), status


@agent_bp.route('/capabilities', methods=['GET'])
@token_required
def capabilities(current_user):
    return jsonify({'success': True, **agent_capabilities()})


@agent_bp.route('/conversations', methods=['GET'])
@token_required
@role_required('job_seeker', 'admin')
def conversations(current_user):
    return jsonify({'success': True, **list_conversations(current_user)})


@agent_bp.route('/conversations', methods=['POST'])
@token_required
@role_required('job_seeker', 'admin')
def start_conversation(current_user):
    body = request.get_json(silent=True) or {}
    conversation = create_conversation(
        current_user,
        title=body.get('title'),
        context=body.get('context') or {},
    )
    return jsonify({'success': True, 'conversation': conversation.to_dict()}), 201


@agent_bp.route('/conversations/<int:conversation_id>', methods=['GET'])
@token_required
def conversation_detail(current_user, conversation_id):
    data = get_conversation(current_user, conversation_id)
    if not data:
        return _error('Conversation not found.', 404)
    return jsonify({'success': True, 'conversation': data})


@agent_bp.route('/conversations/<int:conversation_id>', methods=['DELETE'])
@token_required
def archive_conversation(current_user, conversation_id):
    conversation = Conversation.query.filter_by(id=conversation_id, user_id=current_user.id).first()
    if not conversation:
        return _error('Conversation not found.', 404)
    conversation.is_archived = True
    db.session.commit()
    return jsonify({'success': True})


@agent_bp.route('/conversations/<int:conversation_id>/messages', methods=['POST'])
@token_required
@role_required('job_seeker', 'admin')
@agent_limiter.limit('30 per hour')
def send_message(current_user, conversation_id):
    conversation = Conversation.query.filter_by(id=conversation_id, user_id=current_user.id).first()
    if not conversation:
        return _error('Conversation not found.', 404)
    body = request.get_json(silent=True) or {}
    if body.get('context'):
        current = conversation.context
        try:
            import json
            merged = json.loads(current) if current else {}
        except ValueError:
            merged = {}
        merged.update(body['context'])
        conversation.context = json_dump(merged)
        db.session.commit()
    try:
        result = handle_message(current_user, conversation, body.get('message') or body.get('content'))
    except ValueError as exc:
        return _error(str(exc), 422)
    except Exception as exc:
        print(f'[Agent] message failed: {exc}')
        return _error('The agent could not complete that request. Please try again.', 500)
    return jsonify({'success': True, **result})


@agent_bp.route('/actions/<int:action_id>/confirm', methods=['POST'])
@token_required
def action_decision(current_user, action_id):
    body = request.get_json(silent=True) or {}
    decision = body.get('decision')
    try:
        action = confirm_action(current_user, action_id, decision)
    except LookupError:
        return _error('Action not found.', 404)
    except ValueError as exc:
        return _error(str(exc), 422)
    record_audit(current_user.id, f'agent.action_{decision}', 'agent_action', action_id,
                 {'type': action.get('action_type'), 'status': action.get('status')})
    return jsonify({'success': True, 'action': action})
