"""Human Approval Workflow for Document Generation

Ensures the user remains in control of their professional documents.
Implements: Draft → Strategy Review → Questions → Generation → Preview → Explain → Approve → Export
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from src.models.resume_intelligence import ResumeDocument, ResumeDocumentVersion
from src.models.user import db
from src.services.candidate_evidence import CandidateEvidenceProfile
from src.services.content_strategy import ContentStrategy
from src.services.job_requirements import JobAnalysis


class WorkflowStage(str, Enum):
    """Stages of the document approval workflow."""
    DRAFT = "draft"
    STRATEGY_REVIEW = "strategy_review"
    QUESTIONS = "questions"
    GENERATION = "generation"
    PREVIEW = "preview"
    EXPLAIN = "explain"
    APPROVE = "approve"
    EXPORT = "export"
    COMPLETED = "completed"
    REJECTED = "rejected"


class ChangeType(str, Enum):
    """Types of changes in a document."""
    CONTENT_ADDED = "content_added"
    CONTENT_MODIFIED = "content_modified"
    CONTENT_REMOVED = "content_removed"
    REORDERED = "reordered"
    REPHRASED = "rephrased"
    METRIC_ADDED = "metric_added"
    KEYWORD_ADDED = "keyword_added"
    SECTION_ADDED = "section_added"
    TEMPLATE_CHANGED = "template_changed"


@dataclass
class DocumentChange:
    """A single change between document versions."""
    change_type: ChangeType
    section: str
    field: str
    old_value: Any
    new_value: Any
    evidence_id: Optional[str] = None
    rationale: str = ""
    accepted: Optional[bool] = None  # None = pending, True = accepted, False = rejected
    change_id: str = field(default_factory=lambda: str(uuid4())[:8])


@dataclass
class ClarificationQuestion:
    """A question to the user before generation."""
    question: str
    context: str
    field: str
    evidence_ids: List[str] = field(default_factory=list)
    impact: str = "high"  # high, medium, low
    suggested_options: List[str] = field(default_factory=list)
    answer: Optional[str] = None
    skipped: bool = False
    question_id: str = field(default_factory=lambda: str(uuid4())[:8])


@dataclass
class WorkflowState:
    """Current state of a document approval workflow."""
    user_id: int
    workflow_id: str = field(default_factory=lambda: str(uuid4()))
    document_id: Optional[int] = None
    stage: WorkflowStage = WorkflowStage.DRAFT

    # Inputs
    evidence_profile_id: Optional[str] = None
    job_analysis_id: Optional[int] = None
    content_strategy_id: Optional[str] = None

    # Generated content
    generated_cv: Optional[Dict] = None
    generated_cover_letter: Optional[Dict] = None

    # Questions and answers
    questions: List[ClarificationQuestion] = field(default_factory=list)
    answers: Dict[str, str] = field(default_factory=dict)

    # Changes and approvals
    changes: List[DocumentChange] = field(default_factory=list)
    approved_changes: List[str] = field(default_factory=list)  # change_ids
    rejected_changes: List[str] = field(default_factory=list)

    # Final approved documents
    approved_cv_id: Optional[int] = None
    approved_cover_letter_id: Optional[int] = None

    # Metadata
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    completed_at: Optional[str] = None


class ApprovalWorkflowManager:
    """Manages the document approval workflow."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        self.workflow_state: Optional[WorkflowState] = None

    def start_workflow(
        self,
        evidence_profile: CandidateEvidenceProfile,
        job_analysis: Optional[JobAnalysis] = None,
        existing_document_id: Optional[int] = None,
    ) -> WorkflowState:
        """Initialize a new workflow."""
        self.workflow_state = WorkflowState(
            user_id=self.user_id,
            document_id=existing_document_id,
            stage=WorkflowStage.STRATEGY_REVIEW,
        )

        # Store evidence profile (in practice, would save to DB/cache)
        self.workflow_state.evidence_profile_id = f"ev_{uuid4().hex[:12]}"

        if job_analysis:
            self.workflow_state.job_analysis_id = id(job_analysis)  # Simplified

        return self.workflow_state

    def create_content_strategy(
        self,
        evidence_profile: CandidateEvidenceProfile,
        job_analysis: Optional[JobAnalysis] = None,
        preferences: Optional[Dict] = None,
    ) -> ContentStrategy:
        """Create content strategy (typically called from Strategy Review stage)."""
        from src.services.content_strategy import create_content_strategy

        strategy = create_content_strategy(evidence_profile, job_analysis, preferences)
        self.workflow_state.content_strategy_id = f"cs_{uuid4().hex[:12]}"
        self.workflow_state.stage = WorkflowStage.QUESTIONS
        return strategy

    def generate_questions(
        self,
        evidence_profile: CandidateEvidenceProfile,
        job_analysis: Optional[JobAnalysis],
        strategy: ContentStrategy,
    ) -> List[ClarificationQuestion]:
        """Generate targeted clarification questions based on gaps."""
        questions = []

        # High-impact missing information
        for missing in evidence_profile.get_high_impact_missing():
            if missing.impact == "high":
                for sq in missing.suggested_questions:
                    questions.append(ClarificationQuestion(
                        question=sq,
                        context=missing.reason,
                        field=missing.field,
                        evidence_ids=missing.related_evidence_ids,
                        impact="high",
                    ))

        # Job-specific gaps
        if job_analysis:
            candidate_skills = set()
            for e in evidence_profile.get_verified_evidence():
                if e.payload.get("skill"):
                    candidate_skills.add(e.payload["skill"].lower())

            missing_must = [s for s in job_analysis.must_have_keywords if s.lower() not in candidate_skills]
            if missing_must:
                questions.append(ClarificationQuestion(
                    question=f"Do you have experience with any of these required skills: {', '.join(missing_must[:5])}?",
                    context=f"Job requires {len(missing_must)} skills not in your profile",
                    field="job_skill_gaps",
                    impact="high",
                    suggested_options=["Yes, I have experience", "Partial experience", "No experience"],
                ))

        self.workflow_state.questions = questions
        return questions

    def submit_answers(self, answers: Dict[str, str]) -> WorkflowState:
        """Submit answers to clarification questions."""
        if not self.workflow_state:
            raise ValueError("No active workflow")

        self.workflow_state.answers = answers

        # Mark answered questions
        for q in self.workflow_state.questions:
            if q.question_id in answers:
                q.answer = answers[q.question_id]
            elif q.field in answers:
                q.answer = answers[q.field]

        self.workflow_state.stage = WorkflowStage.GENERATION
        return self.workflow_state

    def generate_documents(
        self,
        evidence_profile: CandidateEvidenceProfile,
        job_analysis: Optional[JobAnalysis],
        strategy: ContentStrategy,
    ) -> Dict[str, Any]:
        """Generate CV and cover letter."""
        from src.services.cv_writer import generate_cv
        from src.services.cover_letter_writer import generate_cover_letter

        self.workflow_state.stage = WorkflowStage.GENERATION

        cv = generate_cv(strategy, evidence_profile, job_analysis)
        self.workflow_state.generated_cv = cv

        if self.workflow_state.stage != WorkflowStage.REJECTED:
            cover_letter = generate_cover_letter(strategy, evidence_profile, job_analysis)
            self.workflow_state.generated_cover_letter = cover_letter

        self.workflow_state.stage = WorkflowStage.PREVIEW
        return {"cv": cv, "cover_letter": cover_letter}

    def compute_changes(
        self,
        original_cv: Optional[Dict],
        generated_cv: Dict,
    ) -> List[DocumentChange]:
        """Compute diff between original and generated CV."""
        changes = []

        if not original_cv:
            # All content is new
            for section, value in generated_cv.items():
                if section in ("professional_summary", "professional_experience", "technical_skills", "education", "projects", "certifications"):
                    changes.append(DocumentChange(
                        change_type=ChangeType.CONTENT_ADDED,
                        section=section,
                        field="full_section",
                        old_value=None,
                        new_value=value,
                        rationale="New section generated from evidence profile",
                    ))
            return changes

        # Compare sections
        sections_to_compare = [
            "professional_summary", "professional_experience", "technical_skills",
            "education", "projects", "certifications", "core_competencies"
        ]

        for section in sections_to_compare:
            old = original_cv.get(section)
            new = generated_cv.get(section)

            if old != new:
                if old is None:
                    changes.append(DocumentChange(
                        change_type=ChangeType.CONTENT_ADDED,
                        section=section,
                        field="full_section",
                        old_value=old,
                        new_value=new,
                        rationale=f"New {section} generated from evidence",
                    ))
                elif new is None:
                    changes.append(DocumentChange(
                        change_type=ChangeType.CONTENT_REMOVED,
                        section=section,
                        field="full_section",
                        old_value=old,
                        new_value=new,
                        rationale=f"{section} removed - no supporting evidence",
                    ))
                else:
                    changes.append(DocumentChange(
                        change_type=ChangeType.CONTENT_MODIFIED,
                        section=section,
                        field="full_section",
                        old_value=old,
                        new_value=new,
                        rationale="Content regenerated with job-specific tailoring",
                    ))

        self.workflow_state.changes = changes
        return changes

    def explain_changes(self, changes: List[DocumentChange]) -> List[Dict]:
        """Generate human-readable explanations for changes."""
        explanations = []

        for change in changes:
            exp = {
                "change_id": change.change_id,
                "type": change.change_type.value,
                "section": change.section,
                "description": self._describe_change(change),
                "rationale": change.rationale,
                "evidence_id": change.evidence_id,
            }
            explanations.append(exp)

        return explanations

    def _describe_change(self, change: DocumentChange) -> str:
        """Generate human-readable description of a change."""
        if change.change_type == ChangeType.CONTENT_ADDED:
            return f"Added new {change.section.replace('_', ' ')} based on your evidence profile"
        elif change.change_type == ChangeType.CONTENT_REMOVED:
            return f"Removed {change.section.replace('_', ' ')} — no supporting evidence found"
        elif change.change_type == ChangeType.CONTENT_MODIFIED:
            return f"Rewrote {change.section.replace('_', ' ')} with job-specific tailoring"
        elif change.change_type == ChangeType.REORDERED:
            return f"Reordered {change.section.replace('_', ' ')} by relevance to target job"
        elif change.change_type == ChangeType.REPHRASED:
            return f"Rephrased {change.section.replace('_', ' ')} for clarity and impact"
        elif change.change_type == ChangeType.METRIC_ADDED:
            return f"Added quantified metric to {change.section.replace('_', ' ')}"
        elif change.change_type == ChangeType.KEYWORD_ADDED:
            return f"Integrated job keyword '{change.field}' into {change.section.replace('_', ' ')}"
        return f"Modified {change.section.replace('_', ' ')}"

    def accept_changes(self, change_ids: List[str]) -> WorkflowState:
        """Accept specific changes."""
        self.workflow_state.approved_changes.extend(change_ids)
        for change in self.workflow_state.changes:
            if change.change_id in change_ids:
                change.accepted = True
        return self.workflow_state

    def reject_changes(self, change_ids: List[str]) -> WorkflowState:
        """Reject specific changes."""
        self.workflow_state.rejected_changes.extend(change_ids)
        for change in self.workflow_state.changes:
            if change.change_id in change_ids:
                change.accepted = False
        return self.workflow_state

    def accept_all_changes(self) -> WorkflowState:
        """Accept all proposed changes."""
        for change in self.workflow_state.changes:
            change.accepted = True
            self.workflow_state.approved_changes.append(change.change_id)
        return self.workflow_state

    def finalize_approval(self) -> WorkflowState:
        """Finalize the approval and save documents."""
        if not self.workflow_state:
            raise ValueError("No active workflow")

        self.workflow_state.stage = WorkflowStage.APPROVE

        # Save approved CV as new document version
        if self.workflow_state.generated_cv:
            from src.services.resume_intelligence.documents import create_document
            # This would integrate with the document service
            pass

        self.workflow_state.stage = WorkflowStage.COMPLETED
        self.workflow_state.completed_at = datetime.utcnow().isoformat()
        return self.workflow_state

    def get_workflow_summary(self) -> Dict:
        """Get a summary of the current workflow state."""
        if not self.workflow_state:
            return {"error": "No active workflow"}

        return {
            "workflow_id": self.workflow_state.workflow_id,
            "stage": self.workflow_state.stage.value,
            "questions_pending": len([q for q in self.workflow_state.questions if not q.answer and not q.skipped]),
            "questions_answered": len([q for q in self.workflow_state.questions if q.answer]),
            "changes_proposed": len(self.workflow_state.changes),
            "changes_accepted": len(self.workflow_state.approved_changes),
            "changes_rejected": len(self.workflow_state.rejected_changes),
            "cv_generated": self.workflow_state.generated_cv is not None,
            "cover_letter_generated": self.workflow_state.generated_cover_letter is not None,
            "completed": self.workflow_state.stage == WorkflowStage.COMPLETED,
        }


def create_workflow_manager(user_id: int) -> ApprovalWorkflowManager:
    """Factory function."""
    return ApprovalWorkflowManager(user_id)