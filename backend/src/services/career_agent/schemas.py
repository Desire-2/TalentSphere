"""Small, dependency-free validators for untrusted AI and editor payloads."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from src.services.resume_intelligence.text import (
    bullet_key,
    bullets_are_duplicates,
    canonical_section_title,
    canonical_section_type,
    entries_are_duplicates,
    looks_like_location,
    looks_like_location_fragment,
    sanitize_text,
    split_dates_meta,
    split_location_meta,
    split_text_fragments,
    strip_dangling_month,
)


class SchemaValidationError(ValueError):
    """Raised when an AI or API payload cannot safely enter the pipeline."""


def json_object(value: Any, *, name: str = "payload") -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(f"{name} is not valid JSON") from exc
        if isinstance(parsed, dict):
            return parsed
    raise SchemaValidationError(f"{name} must be a JSON object")


def clean_text(value: Any, *, maximum: int = 8000) -> str:
    if value is None:
        return ""
    return sanitize_text(value)[:maximum]


def clean_list(value: Any, *, maximum_items: int = 100, item_maximum: int = 500) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        values = re.split(r"[,;\n]", value)
    elif isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        values = value
    else:
        return []
    seen = set()
    result = []
    for item in values:
        cleaned = clean_text(item, maximum=item_maximum)
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
        if len(result) >= maximum_items:
            break
    return result


def clean_mapping(value: Any, *, allowed_keys: Iterable[str], maximum_text: int = 8000) -> Dict[str, Any]:
    source = value if isinstance(value, Mapping) else {}
    output: Dict[str, Any] = {}
    for key in allowed_keys:
        entry = source.get(key)
        if isinstance(entry, str):
            output[key] = clean_text(entry, maximum=maximum_text)
        elif isinstance(entry, list):
            output[key] = clean_list(entry)
        elif isinstance(entry, (int, float, bool)) or entry is None:
            output[key] = entry
    return output


def extract_json_from_model_text(text: str) -> Dict[str, Any]:
    """Extract one JSON object without trusting model prose or markdown fences."""
    text = (text or "").strip()
    if not text:
        raise SchemaValidationError("AI returned an empty response")
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json_object(text, name="AI response")
    except SchemaValidationError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        return json_object(text[start : end + 1], name="AI response")


def validate_job_analysis(value: Any) -> Dict[str, Any]:
    raw = json_object(value, name="job analysis")
    requirements = raw.get("requirements") if isinstance(raw.get("requirements"), list) else []
    safe_requirements = []
    for item in requirements[:80]:
        if not isinstance(item, Mapping):
            continue
        text = clean_text(item.get("text"), maximum=600)
        if not text:
            continue
        priority = clean_text(item.get("priority"), maximum=20).upper()
        if priority not in {"REQUIRED", "PREFERRED", "IMPORTANT", "OPTIONAL"}:
            priority = "IMPORTANT"
        safe_requirements.append({
            "text": text,
            "priority": priority,
            "category": clean_text(item.get("category"), maximum=80) or "general",
            "keywords": clean_list(item.get("keywords"), maximum_items=15, item_maximum=80),
        })
    return {
        "job_title": clean_text(raw.get("job_title"), maximum=300),
        "employer": clean_text(raw.get("employer"), maximum=300),
        "location": clean_text(raw.get("location"), maximum=300),
        "employment_type": clean_text(raw.get("employment_type"), maximum=100),
        "requirements": safe_requirements,
        "top_skills": clean_list(raw.get("top_skills"), maximum_items=15, item_maximum=100),
        "responsibilities": clean_list(raw.get("responsibilities"), maximum_items=20, item_maximum=600),
        "ats_keywords": clean_list(raw.get("ats_keywords"), maximum_items=40, item_maximum=100),
        "recruiter_priorities": clean_list(raw.get("recruiter_priorities"), maximum_items=10, item_maximum=300),
        "application_requirements": clean_list(raw.get("application_requirements"), maximum_items=15, item_maximum=300),
        "warnings": clean_list(raw.get("warnings"), maximum_items=20, item_maximum=300),
    }


def validate_strategy(value: Any) -> Dict[str, Any]:
    raw = json_object(value, name="CV strategy")
    structure = clean_text(raw.get("structure"), maximum=50).lower()
    if structure not in {"chronological", "hybrid", "functional"}:
        structure = "chronological"
    length = clean_text(raw.get("length"), maximum=30).lower()
    if length not in {"one_page", "two_pages", "two_plus_pages"}:
        length = "one_page"
    return {
        "target_professional_title": clean_text(raw.get("target_professional_title"), maximum=180),
        "value_proposition": clean_text(raw.get("value_proposition"), maximum=500),
        "structure": structure,
        "length": length,
        "template_key": clean_text(raw.get("template_key"), maximum=80),
        "section_order": clean_list(raw.get("section_order"), maximum_items=20, item_maximum=60),
        "prioritized_evidence_ids": clean_list(raw.get("prioritized_evidence_ids"), maximum_items=80, item_maximum=30),
        "omitted_evidence_ids": clean_list(raw.get("omitted_evidence_ids"), maximum_items=80, item_maximum=30),
        "keyword_placement": clean_list(raw.get("keyword_placement"), maximum_items=30, item_maximum=250),
        "reasoning": clean_text(raw.get("reasoning"), maximum=1000),
    }


def _validate_evidence_ids(value: Any, allowed_ids: set[str]) -> List[str]:
    return [item for item in clean_list(value, maximum_items=30, item_maximum=30) if item in allowed_ids]


def _field_with_extras(value: Any, maximum: int, extras: List[str]) -> str:
    fragments = split_text_fragments(value, split_newlines=False)
    if not fragments:
        return ""
    extras.extend(fragments[1:])
    return clean_text(fragments[0], maximum=maximum)


def _merge_validated_entries(primary: Dict[str, Any], other: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(primary)
    for field in ("heading", "subheading", "dates", "location"):
        left = merged.get(field) or ""
        right = other.get(field) or ""
        if not left and right:
            merged[field] = right
        elif right and len(right) > len(left):
            left_norm, right_norm = left.casefold(), right.casefold()
            if left_norm in right_norm or right_norm in left_norm:
                merged[field] = right
    left_text = merged.get("text") or ""
    right_text = other.get("text") or ""
    if not left_text and right_text:
        merged["text"] = right_text
    elif right_text and len(right_text) > len(left_text):
        if not left_text or left_text.casefold() in right_text.casefold() or right_text.casefold() in left_text.casefold():
            merged["text"] = right_text
    bullets: List[Dict[str, Any]] = []
    for bullet in list(merged.get("bullets") or []) + list(other.get("bullets") or []):
        text = clean_text(bullet.get("text"), maximum=300)
        if not text:
            continue
        match_index = next(
            (index for index, existing in enumerate(bullets) if bullets_are_duplicates(existing.get("text"), text)),
            None,
        )
        if match_index is None:
            item = dict(bullet)
            item["text"] = text
            bullets.append(item)
            if len(bullets) >= 6:
                break
        elif len(bullet_key(text)) > len(bullet_key(bullets[match_index].get("text") or "")):
            bullets[match_index] = {**bullets[match_index], "text": text}
    merged["bullets"] = bullets
    merged["evidence_ids"] = list(dict.fromkeys(
        list(merged.get("evidence_ids") or []) + list(other.get("evidence_ids") or [])
    ))[:30]
    return merged


def _dedupe_validated_entries(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    for entry in entries:
        match_index = next(
            (index for index, existing in enumerate(result) if entries_are_duplicates(existing, entry)),
            None,
        )
        if match_index is None:
            result.append(entry)
        else:
            result[match_index] = _merge_validated_entries(result[match_index], entry)
        if len(result) >= 30:
            break
    return result


def _prefers_volunteer_section(entry: Mapping[str, Any]) -> bool:
    heading = clean_text(entry.get("heading"), maximum=300).casefold()
    return any(word in heading for word in ("volunteer", "commission", "community service"))


def _dedupe_validated_experience_volunteer(sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    experience = next((section for section in sections if section.get("type") == "experience"), None)
    volunteer = next((section for section in sections if section.get("type") == "volunteer"), None)
    if not experience or not volunteer:
        return sections
    kept_experience: List[Dict[str, Any]] = []
    volunteer_entries = list(volunteer.get("entries") or [])
    for entry in experience.get("entries") or []:
        match_index = next(
            (index for index, existing in enumerate(volunteer_entries) if entries_are_duplicates(existing, entry)),
            None,
        )
        if match_index is None:
            kept_experience.append(entry)
        elif _prefers_volunteer_section(entry):
            volunteer_entries[match_index] = _merge_validated_entries(volunteer_entries[match_index], entry)
        else:
            removed = volunteer_entries.pop(match_index)
            kept_experience.append(_merge_validated_entries(entry, removed))
    experience["entries"] = kept_experience
    volunteer["entries"] = volunteer_entries
    if not volunteer_entries:
        return [section for section in sections if section is not volunteer]
    return sections


def validate_document_content(value: Any, *, allowed_evidence_ids: Iterable[str], document_type: str) -> Dict[str, Any]:
    """Validate a structured editable document and require source citations."""
    raw = json_object(value, name=f"{document_type} content")
    allowed = set(allowed_evidence_ids)
    header = raw.get("header") if isinstance(raw.get("header"), Mapping) else {}
    safe_header = {
        "name": clean_text(header.get("name"), maximum=180),
        "professional_title": clean_text(header.get("professional_title"), maximum=180),
        "email": clean_text(header.get("email"), maximum=160),
        "phone": clean_text(header.get("phone"), maximum=60),
        "location": clean_text(header.get("location"), maximum=180),
        "links": clean_list(header.get("links"), maximum_items=8, item_maximum=300),
    }
    if document_type == "COVER_LETTER":
        body = raw.get("body") if isinstance(raw.get("body"), Mapping) else {}
        paragraphs = []
        for item in body.get("paragraphs", [])[:5] if isinstance(body.get("paragraphs"), list) else []:
            if not isinstance(item, Mapping):
                continue
            text = clean_text(item.get("text"), maximum=700)
            citations = _validate_evidence_ids(item.get("evidence_ids"), allowed)
            if text and citations:
                paragraphs.append({"id": clean_text(item.get("id"), maximum=80), "text": text, "evidence_ids": citations})
        return {
            "document_type": "COVER_LETTER",
            "header": safe_header,
            "recipient": clean_mapping(raw.get("recipient"), allowed_keys=["company", "role", "address", "salutation"], maximum_text=300),
            "subject": clean_text(raw.get("subject"), maximum=300),
            "body": {"paragraphs": paragraphs, "closing": clean_text(body.get("closing"), maximum=500)},
        }

    merged_sections: List[Dict[str, Any]] = []
    section_index: Dict[str, Dict[str, Any]] = {}
    raw_sections = raw.get("sections") if isinstance(raw.get("sections"), list) else []
    for section in raw_sections[:30]:
        if not isinstance(section, Mapping):
            continue
        title_fragments = split_text_fragments(section.get("title"), split_newlines=False)
        raw_title = clean_text(title_fragments[0], maximum=120) if title_fragments else ""
        raw_type = clean_text(section.get("type"), maximum=60)
        if not raw_title and not raw_type:
            continue
        section_type = canonical_section_type(raw_type, raw_title, allow_custom=False)
        title = canonical_section_title(section_type, raw_title)
        entries: List[Dict[str, Any]] = []
        for entry in section.get("entries", [])[:30] if isinstance(section.get("entries"), list) else []:
            if not isinstance(entry, Mapping):
                continue
            citations = _validate_evidence_ids(entry.get("evidence_ids"), allowed)
            # Empty citation lists are never allowed for AI-generated entries.
            if not citations:
                continue
            extra_bullets: List[str] = []
            heading = _field_with_extras(entry.get("heading"), 300, extra_bullets)
            subheading = strip_dangling_month(_field_with_extras(entry.get("subheading"), 300, extra_bullets))
            raw_dates = _field_with_extras(entry.get("dates"), 300, extra_bullets)
            location = _field_with_extras(entry.get("location"), 180, extra_bullets)
            if location:
                primary_location, embedded_location = split_location_meta(location)
                if embedded_location:
                    location = clean_text(embedded_location, maximum=180)
                else:
                    location = primary_location
            dates, date_meta = split_dates_meta(raw_dates, max_dates=80, max_meta=300)
            if date_meta:
                if looks_like_location(date_meta):
                    if not location:
                        location = clean_text(date_meta, maximum=180)
                    elif date_meta.casefold() not in location.casefold():
                        location = clean_text(f"{location} · {date_meta}", maximum=180)
                elif not subheading:
                    subheading = clean_text(date_meta, maximum=300)
                elif date_meta.casefold() not in subheading.casefold():
                    subheading = clean_text(f"{subheading} · {date_meta}", maximum=300)
            if heading and not subheading and "|" in heading:
                left, _, right = heading.partition("|")
                if left.strip() and right.strip() and len(left.strip()) <= 140 and len(right.strip()) <= 200:
                    heading = clean_text(left, maximum=300)
                    subheading = clean_text(right, maximum=300)
            if subheading:
                primary_subheading, embedded_location = split_location_meta(subheading)
                if embedded_location:
                    subheading = primary_subheading
                    if not location:
                        location = clean_text(embedded_location, maximum=180)
            text_fragments = split_text_fragments(entry.get("text"), split_newlines=False)
            if len(text_fragments) > 1:
                extra_bullets.extend(text_fragments)
                entry_text = ""
            elif text_fragments:
                entry_text = clean_text(text_fragments[0], maximum=480)
            else:
                entry_text = ""

            bullets: List[Dict[str, Any]] = []

            def add_bullet(candidate: Any, bullet_ids: List[str], bullet_id: Any = "") -> None:
                nonlocal location
                if len(bullets) >= 6:
                    return
                for fragment in split_text_fragments(candidate):
                    if len(bullets) >= 6:
                        break
                    bullet_text = clean_text(fragment, maximum=300)
                    if not bullet_text:
                        continue
                    if looks_like_location_fragment(bullet_text):
                        if not location:
                            location = clean_text(bullet_text, maximum=180)
                        continue
                    if not bullet_ids:
                        continue
                    suffix = f"-{len(bullets) + 1}" if bullets and bullet_id else ""
                    bullets.append({
                        "id": clean_text(f"{bullet_id}{suffix}" if bullet_id else "", maximum=80),
                        "text": bullet_text,
                        "evidence_ids": bullet_ids,
                    })

            raw_bullets = entry.get("bullets", []) if isinstance(entry.get("bullets"), list) else []
            for bullet in raw_bullets[:20]:
                if isinstance(bullet, Mapping):
                    bullet_ids = _validate_evidence_ids(bullet.get("evidence_ids") or citations, allowed)
                    bullet_id = clean_text(bullet.get("id"), maximum=70)
                    add_bullet(bullet.get("text"), bullet_ids, bullet_id)
                else:
                    add_bullet(bullet, citations)
            for fragment in extra_bullets:
                add_bullet(fragment, citations)
            entry_data = {
                "id": clean_text(entry.get("id"), maximum=80),
                "heading": heading,
                "subheading": subheading,
                "dates": dates,
                "location": location,
                "text": entry_text,
                "bullets": bullets,
                "evidence_ids": citations,
            }
            if entry_data["heading"] or entry_data["text"] or bullets:
                entries.append(entry_data)
        if not entries:
            continue
        entries = _dedupe_validated_entries(entries)
        existing = section_index.get(section_type)
        if existing is None:
            new_section = {
                "id": clean_text(section.get("id"), maximum=80),
                "type": section_type,
                "title": title,
                "entries": entries,
            }
            merged_sections.append(new_section)
            section_index[section_type] = new_section
        else:
            existing["entries"] = _dedupe_validated_entries(existing["entries"] + entries)
    sections = _dedupe_validated_experience_volunteer(merged_sections)[:6]
    if not sections:
        raise SchemaValidationError("CV content has no source-backed sections")
    return {"document_type": "CV", "header": safe_header, "sections": sections}


def validate_assist_response(value: Any, *, allowed_evidence_ids: Iterable[str]) -> Dict[str, Any]:
    raw = json_object(value, name="AI writing assistance")
    allowed = set(allowed_evidence_ids)
    alternatives = []
    for alternative in raw.get("alternatives", [])[:5] if isinstance(raw.get("alternatives"), list) else []:
        if not isinstance(alternative, Mapping):
            continue
        text = clean_text(alternative.get("text"), maximum=1200)
        citations = _validate_evidence_ids(alternative.get("evidence_ids"), allowed)
        if text and citations:
            alternatives.append({"text": text, "evidence_ids": citations, "note": clean_text(alternative.get("note"), maximum=300)})
    if not alternatives:
        raise SchemaValidationError("AI assistance returned no source-backed alternatives")
    return {"alternatives": alternatives}
