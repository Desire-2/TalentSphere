"""Career Agent integration for Resume Intelligence.

Detects resume-specific commands before the legacy agent intent table and runs
the deterministic Resume Intelligence services directly (no AgentAction, no
state change without explicit user action in the studio). Working context
(opportunity, job snapshot, resume document/version, latest match report,
optimization session, accepted recommendations and cover letter) is persisted
in ``ri_agent_contexts`` and mirrored into the conversation context JSON.
"""

from __future__ import annotations

from datetime import datetime
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from src.config.resume_intelligence import RI_DISCLAIMER, RI_ENGINE_VERSION
from src.models.resume_intelligence import (
    ResumeAgentContext,
    ResumeDocument,
    ResumeJobSnapshot,
    ResumeMatchReport,
    ResumeOptimizationProposal,
    ResumeOptimizationSession,
    ResumeUsage,
)
from src.models.user import db

from . import ai as ai_module
from .cover_letter import CoverLetterError, create_cover_letter
from .documents import DocumentError, list_documents
from .job_sources import (
    JobSnapshotError,
    JobSourceError,
    create_opportunity_snapshot,
    get_owned_snapshot,
)
from .matching import MatchReportError, create_match_report, report_payload
from .optimization import (
    OptimizationError,
    create_session,
    generate_proposals,
    session_payload,
)
from .usage import ResumeEntitlementError, ResumeUsageService

RIE_INTENTS = ("resume_match", "resume_optimize", "cover_letter", "resume_rewrite_section")

_WORKSPACE_LINKS = {
    "home": "/career/resume-intelligence",
    "match": "/career/resume-intelligence/match/new",
    "reports": "/career/resume-intelligence",
    "optimize": "/career/resume-intelligence/optimize/new",
    "builder": "/career/resume-intelligence/cv/new",
    "cover_letters": "/career/resume-intelligence/cover-letter/new",
    "documents": "/career/documents",
}

# ---------------------------------------------------------------------------
# Intent detection
# ---------------------------------------------------------------------------
_RESUME_NOUN = r"(?:resume|résumé|cv|curriculum\s+vitae)"
_COVER_LETTER_RE = re.compile(r"\b(?:cover[\s-]*letter|coverletter|motivation\s+letter)\b", re.I)
_COVER_GEN_RE = re.compile(
    r"\b(?:generate|create|draft|build|make|prepare|start|new|open)\b[^.!?\n]{0,40}\b(?:cover[\s-]*letter|motivation\s+letter)\b"
    r"|\b(?:cover[\s-]*letter|motivation\s+letter)\b[^.!?\n]{0,30}\b(?:generator|studio|now|please)\b",
    re.I,
)
_COVER_NEG_RE = re.compile(r"\b(?:review|check|score|rate|critique|feedback)\b", re.I)
_REWRITE_SECTION_RE = re.compile(
    r"\b(?:rewrite|reword|improve|strengthen|shorten|expand|polish|tailor|professionali[sz]e|tighten|edit|enhance)\b"
    r"[^.!?\n]{0,40}\b(?:summary|headline|professional\s+title|bullets?|experience\s+section|work\s+experience|skills\s+section|education\s+section|profile\s+summary)\b"
    r"|\b(?:rewrite|improve|shorten|expand|strengthen|polish|tailor)\s+(?:this|the)\s+(?:summary|headline|bullets?|section|paragraph)\b",
    re.I,
)
_OPTIMIZE_VERBS = r"(?:optimi[sz]e|improve|tailor|strengthen|enhance|revamp|polish|remake|fix|rewrite|upgrade|supercharge|make\s+.+?\s+better)"
_OPTIMIZE_RE = re.compile(
    r"\b" + _OPTIMIZE_VERBS + r"\b[^.!?\n]{0,40}\b" + _RESUME_NOUN + r"\b"
    r"|\b" + _RESUME_NOUN + r"\b[^.!?\n]{0,25}\b(?:optimi[sz]ation|optimi[sz]er|studio|improvement)\b"
    r"|\b(?:optimi[sz]e|tailor)\s+(?:my|the)\s+(?:resume|cv)\b"
    r"|\bmake\s+(?:my|the)\s+(?:resume|cv|résumé)\s+(?:better|stronger|stand\s+out)\b",
    re.I,
)
_MATCH_RE = re.compile(
    r"\b(?:check|match|score|review|analy[sz]e|rate|compare|evaluate|assess|audit|diagnose)\b[^.!?\n]{0,45}\b"
    + _RESUME_NOUN + r"\b"
    r"|\b(?:check|score|review|audit)\b[^.!?\n]{0,30}\bats\b"
    r"|\b" + _RESUME_NOUN + r"\b\s+(?:match|score|report|check|review|analysis|audit)\b"
    r"|\bhow\s+well\b[^.!?\n]{0,45}\b(?:" + _RESUME_NOUN + r"|match)\b"
    r"|\bmatch\s+report\b|\bmatch\s+(?:this|my)\s+(?:resume|cv)\b",
    re.I,
)


def detect_section(text: str) -> str:
    lowered = (text or "").lower()
    if re.search(r"\b(summary|profile\s+summary|professional\s+summary|about\s+me)\b", lowered):
        return "summary"
    if re.search(r"\b(headline|professional\s+title|title\s+line)\b", lowered):
        return "headline"
    if re.search(r"\b(experience|work\s+history|employment|bullet|bullets|achievement)\b", lowered):
        return "experience"
    if re.search(r"\b(skills?|technical\s+skills|competenc)\b", lowered):
        return "skills"
    if re.search(r"\beducation\b", lowered):
        return "education"
    if re.search(r"\b(projects?|certifications?)\b", lowered):
        return "projects"
    return "summary"


def detect_intent(text: str, *, has_rie_context: bool = False) -> Optional[str]:
    """Return an RIE intent for resume/cover-letter commands, else None.

    We stay deliberately strict so the legacy Career Agent intents keep
    working. Cover-letter generation only routes here when the user asks to
    generate/create/draft one or already has Resume Intelligence working
    context; a plain legacy "Write a cover letter for this role" continues to
    use the existing confirmation-based document proposal flow.
    """
    message = (text or "").strip()
    if not message:
        return None
    lowered = message.lower()
    if _COVER_LETTER_RE.search(lowered):
        if _COVER_GEN_RE.search(lowered):
            return "cover_letter"
        if has_rie_context and not _COVER_NEG_RE.search(lowered):
            return "cover_letter"
        # Explicitly asking to use the optimized resume / workspace counts as
        # RIE context even in a fresh conversation.
        if re.search(r"\b(?:optimized|optimised|tailored)\s+(?:resume|cv)\b|\bresume\s+intelligence\b|\bmy\s+workspace\b", lowered):
            return "cover_letter"
        return None
    if _REWRITE_SECTION_RE.search(lowered):
        return "resume_rewrite_section"
    if _OPTIMIZE_RE.search(lowered):
        return "resume_optimize"
    if _MATCH_RE.search(lowered):
        return "resume_match"
    return None


# ---------------------------------------------------------------------------
# Context helpers
# ---------------------------------------------------------------------------
_CONTEXT_COLUMNS = (
    "opportunity_kind",
    "opportunity_ref_id",
    "job_snapshot_id",
    "resume_document_id",
    "resume_version_number",
    "match_report_id",
    "optimization_session_id",
    "cover_letter_document_id",
    "last_intent",
)


def _loads(value: Any, default: Any) -> Any:
    if isinstance(value, type(default)):
        return value
    if not value:
        return default
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _conversation_context(conversation) -> dict:
    if conversation is None:
        return {}
    return _loads(getattr(conversation, "context", None), {})


def _mirror_context(conversation, context: ResumeAgentContext) -> None:
    if conversation is None or context is None:
        return
    ctx = _conversation_context(conversation)
    ctx["resume_intelligence"] = context.to_dict()
    conversation.context = json.dumps(ctx, ensure_ascii=False, default=str)


def _section_filter_value(workspace: dict) -> Optional[str]:
    data = workspace.get("data") if isinstance(workspace, dict) else None
    raw = data.get("section_filter") if isinstance(data, dict) else None
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (list, tuple)) and raw:
        return str(raw[0])
    return None


class ResumeAgentService:
    # ---- context ---------------------------------------------------------
    @staticmethod
    def get_context(user_id: int, conversation_id: int = 0) -> Optional[ResumeAgentContext]:
        return ResumeAgentContext.query.filter_by(
            user_id=user_id, conversation_id=int(conversation_id or 0)
        ).first()

    @staticmethod
    def get_or_create_context(user_id: int, conversation_id: int = 0, *, commit: bool = False) -> ResumeAgentContext:
        context = ResumeAgentService.get_context(user_id, conversation_id)
        if context is None:
            context = ResumeAgentContext(user_id=user_id, conversation_id=int(conversation_id or 0))
            db.session.add(context)
            if commit:
                db.session.commit()
            else:
                db.session.flush()
        return context

    @staticmethod
    def update_context(
        user_id: int,
        conversation_id: int = 0,
        *,
        conversation=None,
        accepted_recommendations: Optional[List[dict]] = None,
        working_payload_updates: Optional[dict] = None,
        commit: bool = True,
        **fields,
    ) -> ResumeAgentContext:
        context = ResumeAgentService.get_or_create_context(user_id, conversation_id)
        for key in _CONTEXT_COLUMNS:
            if key in fields and fields[key] is not None:
                setattr(context, key, fields[key])
        if accepted_recommendations is not None:
            context.accepted_recommendations_json = json.dumps(accepted_recommendations, ensure_ascii=False, default=str)
        if working_payload_updates:
            payload = context.get_working_payload()
            payload.update(working_payload_updates)
            context.working_payload_json = json.dumps(payload, ensure_ascii=False, default=str)
        context.updated_at = datetime.utcnow()
        if conversation is None and int(conversation_id or 0) > 0:
            try:
                from src.models.opportunity_platform import Conversation

                conversation = Conversation.query.filter_by(
                    id=int(conversation_id), user_id=user_id
                ).first()
            except Exception:
                conversation = None
        _mirror_context(conversation, context)
        if commit:
            db.session.commit()
        else:
            db.session.flush()
        return context

    @staticmethod
    def context_payload(user_id: int, conversation_id: int = 0) -> dict:
        context = ResumeAgentService.get_context(user_id, conversation_id)
        if context is None:
            return {
                "user_id": user_id,
                "conversation_id": int(conversation_id or 0),
                "opportunity_kind": None,
                "opportunity_ref_id": None,
                "job_snapshot_id": None,
                "resume_document_id": None,
                "resume_version_number": None,
                "match_report_id": None,
                "optimization_session_id": None,
                "cover_letter_document_id": None,
                "accepted_recommendations": [],
                "last_intent": None,
                "working_payload": {},
                "updated_at": None,
            }
        return context.to_dict()

    @staticmethod
    def has_context(user_id: int, conversation) -> bool:
        conversation_id = getattr(conversation, "id", 0) or 0
        if ResumeAgentService.get_context(user_id, conversation_id) is not None:
            return True
        ctx = _conversation_context(conversation)
        return isinstance(ctx.get("resume_intelligence"), dict) and bool(ctx.get("resume_intelligence"))

    # ---- resolution ------------------------------------------------------
    @staticmethod
    def _conversation_rie_context(conversation) -> dict:
        ctx = _conversation_context(conversation)
        rie = ctx.get("resume_intelligence")
        return rie if isinstance(rie, dict) else {}

    @staticmethod
    def resolve_resume(user_id: int, context: Optional[ResumeAgentContext], conversation) -> Optional[ResumeDocument]:
        candidates: List[int] = []
        conv_rie = ResumeAgentService._conversation_rie_context(conversation)
        for value in (
            getattr(context, "resume_document_id", None) if context else None,
            conv_rie.get("resume_document_id"),
            _conversation_context(conversation).get("resume_document_id"),
        ):
            if value:
                try:
                    candidates.append(int(value))
                except (TypeError, ValueError):
                    pass
        seen = set()
        for document_id in candidates:
            if document_id in seen:
                continue
            seen.add(document_id)
            document = ResumeDocument.query.filter_by(
                id=document_id, user_id=user_id, document_type="RESUME"
            ).first()
            if document and document.deleted_at is None:
                return document
        # Fall back to the user's default working context (e.g. a resume they
        # just built or used in the studio), then to the most recently updated
        # active resume in the workspace.
        default_context = ResumeAgentContext.query.filter_by(user_id=user_id, conversation_id=0).first()
        if default_context and default_context.resume_document_id:
            document = ResumeDocument.query.filter_by(
                id=default_context.resume_document_id,
                user_id=user_id,
                document_type="RESUME",
                deleted_at=None,
            ).first()
            if document is not None:
                return document
        return (
            ResumeDocument.query.filter_by(user_id=user_id, document_type="RESUME", deleted_at=None)
            .filter(ResumeDocument.status != "ARCHIVED")
            .order_by(ResumeDocument.updated_at.desc(), ResumeDocument.id.desc())
            .first()
        )

    @staticmethod
    def resolve_job(
        user_id: int, context: Optional[ResumeAgentContext], conversation
    ) -> Tuple[Optional[ResumeJobSnapshot], Optional[str]]:
        """Resolve the job target, preferring conversation-scoped context.

        Priority: conversation snapshot id → conversation opportunity / legacy
        ``last_opportunity`` → user's default working context (set when a job is
        selected in the Resume Intelligence studio). The default context is a
        fallback only; an explicit job in the conversation always wins.
        """
        conv_ctx = _conversation_context(conversation)
        conv_rie = ResumeAgentService._conversation_rie_context(conversation)
        snapshot_ids: List[int] = []
        for value in (
            getattr(context, "job_snapshot_id", None) if context else None,
            conv_rie.get("job_snapshot_id"),
        ):
            if value:
                try:
                    snapshot_ids.append(int(value))
                except (TypeError, ValueError):
                    pass
        for snapshot_id in snapshot_ids:
            snapshot = ResumeJobSnapshot.query.filter_by(id=snapshot_id, user_id=user_id).first()
            if snapshot:
                return snapshot, None

        opportunity_pairs: List[Tuple[str, Any]] = []
        if context and getattr(context, "opportunity_kind", None) and getattr(context, "opportunity_ref_id", None):
            opportunity_pairs.append((context.opportunity_kind, context.opportunity_ref_id))
        if conv_rie.get("opportunity_kind") and conv_rie.get("opportunity_ref_id"):
            opportunity_pairs.append((conv_rie.get("opportunity_kind"), conv_rie.get("opportunity_ref_id")))
        last = conv_ctx.get("last_opportunity")
        if isinstance(last, dict):
            opportunity_pairs.append((last.get("kind"), last.get("ref_id")))
        for kind, ref_id in opportunity_pairs:
            if not kind or not ref_id:
                continue
            try:
                snapshot, _created = create_opportunity_snapshot(
                    user_id, opportunity_kind=str(kind).upper(), opportunity_ref_id=int(ref_id)
                )
                return snapshot, None
            except (JobSourceError, ValueError) as exc:
                return None, f"The referenced opportunity could not be loaded: {exc}"

        default_context = ResumeAgentContext.query.filter_by(user_id=user_id, conversation_id=0).first()
        if default_context and default_context.job_snapshot_id:
            snapshot = ResumeJobSnapshot.query.filter_by(
                id=default_context.job_snapshot_id, user_id=user_id
            ).first()
            if snapshot:
                return snapshot, None
        if (
            default_context
            and default_context.opportunity_kind
            and default_context.opportunity_ref_id
        ):
            try:
                snapshot, _created = create_opportunity_snapshot(
                    user_id,
                    opportunity_kind=str(default_context.opportunity_kind).upper(),
                    opportunity_ref_id=int(default_context.opportunity_ref_id),
                )
                return snapshot, None
            except (JobSourceError, ValueError):
                pass
        return None, None

    @staticmethod
    def _resolve_or_create_session(
        user_id: int,
        context: Optional[ResumeAgentContext],
        document: ResumeDocument,
        snapshot: ResumeJobSnapshot,
        *,
        match_report_id: Optional[int] = None,
    ) -> Tuple[ResumeOptimizationSession, dict]:
        session: Optional[ResumeOptimizationSession] = None
        if context and context.optimization_session_id:
            candidate = ResumeOptimizationSession.query.filter_by(
                id=context.optimization_session_id, user_id=user_id
            ).first()
            if (
                candidate
                and candidate.status == "ACTIVE"
                and candidate.document_id == document.id
                and candidate.job_snapshot_id == snapshot.id
            ):
                session = candidate
        if session is not None:
            existing_report = _loads(session.after_report_json, {})
            return session, existing_report
        linked_report = None
        if match_report_id is not None:
            row = ResumeMatchReport.query.filter_by(id=match_report_id, user_id=user_id).first()
            if row and row.document_id == document.id and row.job_snapshot_id == snapshot.id:
                linked_report = row.id
        session, before = create_session(
            user_id,
            document_id=document.id,
            job_snapshot_id=snapshot.id,
            match_report_id=linked_report,
        )
        return session, before

    # ---- workspace + reply helpers --------------------------------------
    @staticmethod
    def _context_required(missing: List[str], *, text: str, extra: Optional[dict] = None, reply: Optional[str] = None) -> dict:
        data = {
            "missing": missing,
            "links": _WORKSPACE_LINKS,
            **(extra or {}),
        }
        return {
            "intent_workspace": {
                "type": "resume_context_required",
                "title": "Resume Intelligence — what I need from you",
                "data": data,
            },
            "reply": reply or text,
        }

    @staticmethod
    def _entitlement_workspace(exc: ResumeEntitlementError, feature: str) -> dict:
        usage = getattr(exc, "usage", {}) or {}
        return {
            "type": "resume_match_unavailable" if feature == "match_report" else "resume_entitlement_required",
            "title": "Match report limit reached" if feature == "match_report" else "Upgrade for more AI actions",
            "meta": {"feature": feature},
            "data": {
                "feature": feature,
                "message": str(exc),
                "usage": usage,
                "links": _WORKSPACE_LINKS,
            },
        }

    @staticmethod
    def _top_keywords(report: dict, bucket: str, categories: Tuple[str, ...], limit: int = 5) -> List[str]:
        items = [item for item in report.get("keywords", {}).get(bucket, []) if item.get("category") in categories]
        return [str(item.get("keyword")) for item in items if item.get("keyword")][:limit]

    # ---- main handler ----------------------------------------------------
    @classmethod
    def handle(
        cls,
        user,
        conversation,
        text: str,
        *,
        intent: Optional[str] = None,
        conversation_id: Optional[int] = None,
    ) -> dict:
        started = time.perf_counter()
        user_id = int(getattr(user, "id", user))
        conv_id = int(conversation_id if conversation_id is not None else (getattr(conversation, "id", 0) or 0))
        detected = intent or detect_intent(text, has_rie_context=cls.has_context(user_id, conversation))
        if detected not in RIE_INTENTS:
            raise ValueError("Not a Resume Intelligence intent.")
        context = cls.get_or_create_context(user_id, conv_id)
        resume = cls.resolve_resume(user_id, context, conversation)
        snapshot, job_note = cls.resolve_job(user_id, context, conversation)
        section = detect_section(text)
        workspace: dict = {}
        reply = ""
        context_updates: Dict[str, Any] = {"last_intent": detected}

        try:
            if detected == "resume_match":
                if resume is None or snapshot is None:
                    missing = []
                    if resume is None:
                        missing.append("resume")
                    if snapshot is None:
                        missing.append("job")
                    extra: Dict[str, Any] = {"resume_document_id": resume.id if resume else None}
                    if job_note:
                        extra["note"] = job_note
                    if resume is None and snapshot is None:
                        reply = (
                            "I can check your CV against a job for you. Upload or build a resume in Resume Intelligence, "
                            "then tell me which opportunity to check it against (or paste the job description)."
                        )
                    elif resume is None:
                        reply = (
                            f"I have the job '{snapshot.title or 'this job'}'. Upload or build your resume in Resume Intelligence "
                            "and I will run the match check."
                        )
                    else:
                        reply = (
                            f"I have your resume '{resume.title}'. Tell me which opportunity to check it against, "
                            "or paste the job description and I will run the match check."
                        )
                    workspace = {
                        "type": "resume_context_required",
                        "title": "Resume Intelligence — what I need from you",
                        "data": {"missing": missing, "links": _WORKSPACE_LINKS, **extra},
                    }
                elif snapshot.requires_review:
                    reply = (
                        "The job description was extracted from a document or URL and needs a quick review before matching. "
                        "Open it from the prompt below, confirm the text, then ask me again."
                    )
                    workspace = {
                        "type": "resume_context_required",
                        "title": "Confirm the job description first",
                        "data": {
                            "missing": ["job_confirmation"],
                            "job_snapshot_id": snapshot.id,
                            "job_title": snapshot.title,
                            "job_source_type": snapshot.source_type,
                            "links": _WORKSPACE_LINKS,
                        },
                    }
                    context_updates["job_snapshot_id"] = snapshot.id
                else:
                    try:
                        report_row, report = create_match_report(
                            user_id, document_id=resume.id, job_snapshot_id=snapshot.id, consume_quota=True,
                        )
                    except ResumeEntitlementError as exc:
                        workspace = cls._entitlement_workspace(exc, "match_report")
                        reply = (
                            "You have reached the free monthly limit for match reports. "
                            "Deterministic tools such as optimization review, manual edits, exports and versions remain available; "
                            "upgrade for unlimited match reports."
                        )
                    else:
                        payload = report_payload(report_row, include_report=True)
                        workspace = {
                            "type": "resume_match",
                            "title": f"Match report — {snapshot.title or 'your target role'}",
                            "meta": {
                                "match_report_id": report_row.id,
                                "resume_document_id": resume.id,
                                "job_snapshot_id": snapshot.id,
                                "overall_score": (report.get("score") or {}).get("overall", 0),
                                "job_title": snapshot.title,
                                "company_name": snapshot.company,
                            },
                            "data": {
                                "report": payload,
                                "match": payload,
                                "recommendations": (report.get("recommendations") or []),
                                "links": {
                                    **_WORKSPACE_LINKS,
                                    "report": f"/career/resume-intelligence/match/{report_row.id}",
                                    "optimize": f"/career/resume-intelligence/optimize/new?resume={resume.id}&job={snapshot.id}&match={report_row.id}",
                                },
                            },
                        }
                        context_updates.update({
                            "resume_document_id": resume.id,
                            "resume_version_number": int(resume.current_version_number or 0),
                            "job_snapshot_id": snapshot.id,
                            "match_report_id": report_row.id,
                            "opportunity_kind": snapshot.opportunity_kind,
                            "opportunity_ref_id": snapshot.opportunity_ref_id,
                        })
                        overall = report.get("score", {}).get("overall")
                        band_label = report.get("score", {}).get("band_label") or report.get("score", {}).get("band")
                        strong = cls._top_keywords(report, "matched", ("hard_skills", "soft_skills"), 5)
                        missing_kw = cls._top_keywords(report, "missing", ("hard_skills", "soft_skills"), 5)
                        partial_kw = cls._top_keywords(report, "partial", ("hard_skills", "soft_skills"), 4)
                        lines = [
                            f"I ran a deterministic match check ({RI_ENGINE_VERSION}) on '{resume.title}' against "
                            f"'{snapshot.title or 'the job'}" + (f" at {snapshot.company}" if snapshot.company else "") + ".",
                            f"TalentSphere estimate: {overall}/100 — {band_label}.",
                        ]
                        if strong:
                            lines.append("Matched skills: " + ", ".join(strong) + ".")
                        if partial_kw:
                            lines.append("Partial or related matches: " + ", ".join(partial_kw) + ".")
                        if missing_kw:
                            lines.append("Missing or not evidenced: " + ", ".join(missing_kw) + ".")
                        lines.append(
                            "This is a TalentSphere estimate based only on the resume and job text provided — not an employer ATS score. "
                            "Open the report for the breakdown, or ask me to optimize your resume for this job."
                        )
                        reply = "\n".join(lines)

            elif detected in ("resume_optimize", "resume_rewrite_section"):
                if resume is None or snapshot is None:
                    missing = []
                    if resume is None:
                        missing.append("resume")
                    if snapshot is None:
                        missing.append("job")
                    extra = {"resume_document_id": resume.id if resume else None}
                    if job_note:
                        extra["note"] = job_note
                    if resume is None and snapshot is None:
                        reply = (
                            "To optimize your resume I need the resume and the job you are targeting. Upload or build a resume "
                            "in Resume Intelligence, then point me at an opportunity or paste the job description."
                        )
                    elif resume is None:
                        reply = (
                            f"I have the job '{snapshot.title or 'this job'}'. Upload or build your resume in Resume Intelligence "
                            "and I will open a reviewable optimization session."
                        )
                    else:
                        reply = (
                            f"I have your resume '{resume.title}'. Tell me which opportunity you are targeting, "
                            "or paste the job description, and I will prepare reviewable suggestions."
                        )
                    workspace = {
                        "type": "resume_context_required",
                        "title": "Resume Intelligence — what I need from you",
                        "data": {"missing": missing, "links": _WORKSPACE_LINKS, **extra},
                    }
                elif snapshot.requires_review:
                    reply = (
                        "The job description needs a quick review and confirmation before I can optimize against it. "
                        "Open it from the prompt below and confirm the text."
                    )
                    workspace = {
                        "type": "resume_context_required",
                        "title": "Confirm the job description first",
                        "data": {
                            "missing": ["job_confirmation"],
                            "job_snapshot_id": snapshot.id,
                            "job_title": snapshot.title,
                            "job_source_type": snapshot.source_type,
                            "links": _WORKSPACE_LINKS,
                        },
                    }
                    context_updates["job_snapshot_id"] = snapshot.id
                else:
                    # Link the latest matching report when it belongs to the same pair.
                    linked_report = None
                    if context.match_report_id:
                        candidate = ResumeMatchReport.query.filter_by(
                            id=context.match_report_id, user_id=user_id
                        ).first()
                        if candidate and candidate.document_id == resume.id and candidate.job_snapshot_id == snapshot.id:
                            linked_report = candidate.id
                    session, report = cls._resolve_or_create_session(
                        user_id, context, resume, snapshot, match_report_id=linked_report,
                    )
                    sections = None
                    if detected == "resume_rewrite_section":
                        mapping = {
                            "summary": "summary",
                            "headline": "headline",
                            "experience": "experience",
                            "skills": "skills",
                            "education": "education",
                            "projects": "projects",
                        }
                        sections = [mapping.get(section, "summary")]
                        if sections == ["headline"]:
                            # Headline proposals are header-field suggestions.
                            sections = ["header"]
                    proposals_result = generate_proposals(session, sections=sections, use_ai=True)
                    context_updates.update({
                        "resume_document_id": resume.id,
                        "resume_version_number": int(resume.current_version_number or 0),
                        "job_snapshot_id": snapshot.id,
                        "optimization_session_id": session.id,
                        "match_report_id": session.match_report_id,
                        "opportunity_kind": snapshot.opportunity_kind,
                        "opportunity_ref_id": snapshot.opportunity_ref_id,
                    })
                    visible = proposals_result.get("proposals") or []
                    if sections:
                        wanted = sections[0]
                        filtered = []
                        for item in visible:
                            haystack = " ".join([
                                str(item.get("section_id") or ""),
                                str(item.get("section_title") or ""),
                                str((item.get("target") or {}).get("kind") or ""),
                                str((item.get("target") or {}).get("section_type") or ""),
                                str(item.get("proposal_type") or ""),
                                str(item.get("title") or ""),
                            ]).lower()
                            if wanted == "header" and "header" not in haystack:
                                continue
                            if wanted == "summary" and "summary" not in haystack:
                                continue
                            if wanted == "skills" and not any(token in haystack for token in ("skill", "technical")):
                                continue
                            if wanted in ("experience", "education", "projects") and wanted not in haystack and "experience" not in haystack:
                                continue
                            filtered.append(item)
                        visible = filtered
                    payload = session_payload(session, include_proposals=True)
                    payload["proposals"] = visible
                    payload["section_filter"] = sections
                    payload["report"] = _loads(session.after_report_json, {})
                    workspace = {
                        "type": "resume_optimization",
                        "title": f"Optimization session — {snapshot.title or 'your target role'}",
                        "meta": {
                            "session_id": session.id,
                            "match_report_id": session.match_report_id,
                            "resume_document_id": resume.id,
                            "job_snapshot_id": snapshot.id,
                            "job_title": snapshot.title,
                            "company_name": snapshot.company,
                            "current_score": payload.get("after_score") or payload.get("before_score") or 0,
                            "overall_score": payload.get("after_score") or payload.get("before_score") or 0,
                        },
                        "data": {
                            "session": payload,
                            "suggestions": visible,
                            "ai": proposals_result.get("ai"),
                            "section_filter": sections,
                            "links": {
                                **_WORKSPACE_LINKS,
                                "optimize": f"/career/resume-intelligence/optimize/{session.id}",
                            },
                        },
                    }
                    if detected == "resume_rewrite_section":
                        label = (sections or ["summary"])[0]
                        reply = (
                            f"I prepared {len(visible)} reviewable suggestion(s) for the {label} of '{resume.title}' "
                            f"against '{snapshot.title or 'the job'}'. Nothing has changed: accept or reject each suggestion "
                            "in the optimization studio, and your original resume stays untouched."
                        )
                    else:
                        reply = (
                            f"I opened optimization session #{session.id} for '{resume.title}' against "
                            f"'{snapshot.title or 'the job'}'. Current estimate: {payload.get('before_score')}/100. "
                            f"I prepared {len(visible)} reviewable suggestion(s); your original resume is not changed until you "
                            "accept suggestions and commit the optimized copy."
                        )

            elif detected == "cover_letter":
                resume_doc = resume
                session = None
                if context.optimization_session_id:
                    candidate = ResumeOptimizationSession.query.filter_by(
                        id=context.optimization_session_id, user_id=user_id
                    ).first()
                    if candidate and candidate.document_id == (resume_doc.id if resume_doc else None) and candidate.status in ("ACTIVE", "COMMITTED"):
                        session = candidate
                try:
                    created = create_cover_letter(
                        user,
                        resume_document_id=(resume_doc.id if resume_doc and session is None else None),
                        optimization_session_id=(session.id if session else None),
                        job_snapshot_id=(snapshot.id if snapshot is not None else None),
                        use_ai=True,
                    )
                except ResumeEntitlementError as exc:
                    workspace = cls._entitlement_workspace(exc, "cover_letter")
                    reply = (
                        "You have reached the free monthly limit for generated cover letters. "
                        "You can still edit existing letters, restore versions and export documents; upgrade for unlimited generation."
                    )
                except (CoverLetterError, DocumentError, JobSnapshotError) as exc:
                    code = getattr(exc, "code", "COVER_LETTER_ERROR")
                    workspace = {
                        "type": "resume_context_required",
                        "title": "Cover letter — what I need from you",
                        "data": {
                            "missing": ["cover_letter_inputs"],
                            "message": str(exc),
                            "code": code,
                            "links": _WORKSPACE_LINKS,
                        },
                    }
                    reply = f"I could not generate the cover letter: {exc}"
                else:
                    document = created["document"]
                    meta = created.get("metadata") or {}
                    workspace = {
                        "type": "cover_letter",
                        "title": document.get("title") or "Cover letter draft",
                        "meta": {
                            "cover_letter_id": document.get("id"),
                            "resume_document_id": resume_doc.id if resume_doc else None,
                            "job_snapshot_id": snapshot.id if snapshot is not None else None,
                            "job_title": snapshot.title if snapshot is not None else None,
                            "company_name": snapshot.company if snapshot is not None else None,
                        },
                        "data": {
                            "document": document,
                            "metadata": meta,
                            "ai": created.get("ai"),
                            "placeholders": created.get("placeholders") or [],
                            "quota": created.get("quota"),
                            "plain_text": ((document.get("content") or {}).get("body") or {}).get("full_text") or "",
                            "links": {
                                **_WORKSPACE_LINKS,
                                "cover_letter": f"/career/resume-intelligence/cover-letter/{document['id']}",
                            },
                        },
                    }
                    context_updates.update({
                        "cover_letter_document_id": document["id"],
                        "job_snapshot_id": snapshot.id if snapshot is not None else None,
                        "opportunity_kind": snapshot.opportunity_kind if snapshot is not None else None,
                        "opportunity_ref_id": snapshot.opportunity_ref_id if snapshot is not None else None,
                        "resume_document_id": resume_doc.id if resume_doc else None,
                        "optimization_session_id": session.id if session else None,
                    })
                    placeholders = created.get("placeholders") or []
                    sources = meta.get("sources") or {}
                    source_bits = []
                    if session:
                        source_bits.append("your optimized working copy")
                    elif resume_doc:
                        source_bits.append(f"your resume '{resume_doc.title}'")
                    else:
                        source_bits.append("your Talent Passport")
                    if snapshot is not None:
                        source_bits.append(f"the job '{snapshot.title or 'untitled'}'" + (f" at {snapshot.company}" if snapshot.company else ""))
                    reply = (
                        f"I generated '{document['title']}' from {' and '.join(source_bits)} and saved it in your Cover Letters. "
                        f"It has {len((document.get('content') or {}).get('body', {}).get('paragraphs') or [])} paragraphs"
                        + (f" and {len(placeholders)} placeholder(s) to complete: {', '.join(placeholders[:4])}." if placeholders else ".")
                        + (" AI enrichment was not used; the letter is deterministically grounded in your verified facts."
                           if not (created.get("ai") or {}).get("used") else " AI assistance was used and grounding-checked.")
                        + " Open it to edit, adjust the tone, or download PDF/DOCX."
                    )
                    _ = sources

            else:  # pragma: no cover - guarded by RIE_INTENTS validation
                raise ValueError("Unsupported Resume Intelligence intent.")

        except (MatchReportError, OptimizationError, DocumentError, JobSnapshotError, JobSourceError) as exc:
            code = getattr(exc, "code", "RIE_ERROR")
            workspace = {
                "type": "resume_context_required",
                "title": "Resume Intelligence — request failed",
                "data": {"missing": [], "message": str(exc), "code": code, "links": _WORKSPACE_LINKS},
            }
            reply = f"I could not complete that request: {exc}"

        # Persist working context and reply.
        if workspace.get("type") in ("resume_match", "resume_optimization", "cover_letter"):
            context = cls.update_context(
                user_id, conv_id, conversation=conversation, commit=False, **context_updates
            )
        else:
            # Still record whichever resume/job identifiers we resolved so the
            # user does not have to repeat them.
            if resume is not None and not context.resume_document_id:
                context_updates["resume_document_id"] = resume.id
                context_updates["resume_version_number"] = int(resume.current_version_number or 0)
            if snapshot is not None and not context.job_snapshot_id:
                context_updates["job_snapshot_id"] = snapshot.id
                if snapshot.opportunity_kind:
                    context_updates["opportunity_kind"] = snapshot.opportunity_kind
                    context_updates["opportunity_ref_id"] = snapshot.opportunity_ref_id
            context = cls.update_context(
                user_id, conv_id, conversation=conversation, commit=False, **context_updates
            )
        db.session.commit()

        context_payload = context.to_dict()
        payload = {
            "intent": detected,
            "workspace": workspace,
            "criteria_version": "v1.0",
            "features": "resume_intelligence",
            "engine_version": RI_ENGINE_VERSION,
            "context": context_payload,
            "disclaimer": RI_DISCLAIMER,
        }
        return {
            "intent": detected,
            "reply": reply,
            "workspace": workspace,
            "provider": "afritech-rules",
            "model": "resume-intelligence",
            "status": "fallback",
            "context": context_payload,
            "payload": payload,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "section_filter": _section_filter_value(workspace),
        }

    # ---- context sync from studio actions -------------------------------
    @staticmethod
    def sync_contexts_for_session(session: ResumeOptimizationSession) -> None:
        """Keep agent working context aligned with studio actions/commit."""
        try:
            rows = ResumeAgentContext.query.filter_by(user_id=session.user_id).all()
            if not rows:
                return
            accepted_rows = (
                ResumeOptimizationProposal.query.filter_by(session_id=session.id, status="ACCEPTED")
                .order_by(ResumeOptimizationProposal.id.asc())
                .all()
            )
            accepted = [
                {
                    "proposal_id": row.id,
                    "title": row.title,
                    "section_title": row.section_title,
                    "proposal_type": row.proposal_type,
                }
                for row in accepted_rows
            ]
            for context in rows:
                relevant = context.optimization_session_id == session.id or context.conversation_id == 0
                if not relevant:
                    continue
                context.optimization_session_id = session.id
                context.job_snapshot_id = session.job_snapshot_id
                if context.resume_document_id is None:
                    context.resume_document_id = session.document_id
                    if session.document is not None:
                        context.resume_version_number = int(session.document.current_version_number or 0)
                context.accepted_recommendations_json = json.dumps(accepted, ensure_ascii=False)
                payload = context.get_working_payload()
                payload.update({
                    "optimization_before_score": round(float(session.before_score or 0), 1),
                    "optimization_after_score": round(float(session.after_score or 0), 1),
                    "optimization_status": session.status,
                    "optimization_working_revision": int(session.working_revision or 0),
                })
                if session.committed_document_id:
                    payload["optimization_committed_document_id"] = session.committed_document_id
                payload["accepted_recommendations"] = accepted
                context.working_payload_json = json.dumps(payload, ensure_ascii=False, default=str)
                context.updated_at = datetime.utcnow()
                if context.conversation_id:
                    try:
                        from src.models.opportunity_platform import Conversation

                        conversation = Conversation.query.filter_by(
                            id=context.conversation_id, user_id=session.user_id
                        ).first()
                        _mirror_context(conversation, context)
                    except Exception:
                        pass
            db.session.commit()
        except Exception:
            db.session.rollback()

    @staticmethod
    def workspace_summary(user_id: int) -> dict:
        """Compact workspace overview used by the RIE home page."""
        docs = list_documents(user_id)
        resumes = [d for d in docs if d.document_type == "RESUME"]
        letters = [d for d in docs if d.document_type == "COVER_LETTER"]
        reports = (
            ResumeMatchReport.query.filter_by(user_id=user_id)
            .order_by(ResumeMatchReport.created_at.desc(), ResumeMatchReport.id.desc())
            .limit(5)
            .all()
        )
        sessions = (
            ResumeOptimizationSession.query.filter_by(user_id=user_id)
            .order_by(ResumeOptimizationSession.updated_at.desc(), ResumeOptimizationSession.id.desc())
            .limit(5)
            .all()
        )
        snapshots = (
            ResumeJobSnapshot.query.filter_by(user_id=user_id)
            .order_by(ResumeJobSnapshot.created_at.desc(), ResumeJobSnapshot.id.desc())
            .limit(5)
            .all()
        )
        documents = [d.to_summary() for d in docs[:12]]
        match_rows = [report_payload(r, include_report=False) for r in reports]
        job_rows = [s.to_dict(include_text=False) for s in snapshots]
        return {
            "counts": {
                "resumes": len(resumes),
                "cover_letters": len(letters),
                "job_snapshots": ResumeJobSnapshot.query.filter_by(user_id=user_id).count(),
                "match_reports": ResumeMatchReport.query.filter_by(user_id=user_id).count(),
                "optimization_sessions": ResumeOptimizationSession.query.filter_by(user_id=user_id).count(),
            },
            "documents": documents,
            "matches": match_rows,
            "jobs": job_rows,
            "cover_letters": [d for d in documents if d.get("document_type") == "COVER_LETTER"],
            "optimizations": [s.to_summary() for s in sessions],
            "recent_documents": documents,
            "recent_reports": match_rows,
            "recent_sessions": [s.to_summary() for s in sessions],
            "recent_jobs": job_rows,
            "context": ResumeAgentService.context_payload(user_id, 0),
            "usage": ResumeUsageService.summary(user_id),
            "links": _WORKSPACE_LINKS,
        }
