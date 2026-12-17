"""Robust JSON parsing for structured AI responses.

Language models commonly wrap JSON in prose, Markdown fences or ``<think>``
reasoning, and reasoning models can exhaust the token budget halfway through an
object. This module only returns data that was actually present in the response
(it may conservatively close a truncated object); it never invents fields.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

_THINK_RE = re.compile(r'<(think|thinking|reasoning)>.*?</\1>', re.IGNORECASE | re.DOTALL)
_FENCE_RE = re.compile(r'```(?:json)?\s*', re.IGNORECASE)


def clean_response(text: Any) -> str:
    """Remove reasoning blocks and Markdown fences from a model response."""
    if not text:
        return ''
    cleaned = _THINK_RE.sub(' ', str(text))
    cleaned = _FENCE_RE.sub(' ', cleaned)
    return cleaned.strip()


def _object_candidates(text: str) -> List[str]:
    """Return balanced top-level ``{...}`` fragments, including a truncated tail."""
    candidates: List[str] = []
    stack: List[str] = []
    start: Optional[int] = None
    in_string = False
    escaped = False

    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in '{[':
            if char == '{' and not stack:
                start = index
            stack.append(char)
        elif char in '}]':
            if stack and ((char == '}' and stack[-1] == '{') or (char == ']' and stack[-1] == '[')):
                stack.pop()
            if char == '}' and not stack and start is not None:
                candidates.append(text[start : index + 1])
                start = None

    if start is not None:
        candidates.append(text[start:])
    return candidates


def _close_structure(fragment: str) -> str:
    """Close an unterminated string/array/object left by a truncated response."""
    result = fragment.rstrip()
    stack: List[str] = []
    in_string = False
    escaped = False
    for char in result:
        if in_string:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in '{[':
            stack.append(char)
        elif char in '}]' and stack:
            expected = '{' if char == '}' else '['
            if stack[-1] == expected:
                stack.pop()

    if in_string:
        result += '"'
    result = re.sub(r',\s*$', '', result)
    # Drop a dangling "key": with no value at the end of a truncated object.
    result = re.sub(r',?\s*"(?:[^"\\]|\\.)*"\s*:\s*$', '', result)
    for opener in reversed(stack):
        result += '}' if opener == '{' else ']'
    return result


def _as_dict(value: Any) -> Optional[Dict[str, Any]]:
    if isinstance(value, dict):
        return value
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        return value[0]
    return None


def parse_ai_json(response_text: Any) -> Optional[Dict[str, Any]]:
    """Parse the first usable JSON object from a model response, or return None."""
    cleaned = clean_response(response_text)
    if not cleaned:
        return None

    # A well-formed response (including a single-element array) is unambiguous.
    try:
        direct = _as_dict(json.loads(cleaned))
    except (json.JSONDecodeError, ValueError, TypeError):
        direct = None
    if direct:
        return direct

    usable: List[Dict[str, Any]] = []
    for fragment in _object_candidates(cleaned):
        attempts = [fragment]
        try:
            from json_repair import repair_json

            repaired = repair_json(fragment)
            if isinstance(repaired, str):
                attempts.append(repaired)
            else:
                data = _as_dict(repaired)
                if data:
                    usable.append(data)
        except Exception:
            pass
        attempts.append(_close_structure(fragment))
        for attempt in attempts:
            try:
                data = _as_dict(json.loads(attempt))
            except (json.JSONDecodeError, ValueError, TypeError):
                continue
            if data:
                usable.append(data)
                break

    if not usable:
        return None
    # Prefer the most complete object (reasoning echo is usually tiny).
    return max(usable, key=lambda item: len(json.dumps(item, default=str)))
