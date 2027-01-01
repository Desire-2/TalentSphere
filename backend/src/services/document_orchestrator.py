"""Document Orchestrator

High-level service that coordinates the complete document generation pipeline:
Evidence Profile → Job Analysis → Content Strategy → CV Writer → Cover Letter Writer
→ Enhanced Renderer → Approval Workflow
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import uuid

from src.services.candidate_evidence import (
    CandidateEvidenceProfile,
    build_candidate_evidence_profile,
)
from src.services.job_requirements import JobAnalysis, analyze_job_requirements
from src.services.content_strategy import ContentStrategy, create_content_strategy
from src.services.cv_writer import generate_cv
from src.services.cover_letter_writer import generate_cover_letter
from src.services.enhanced_renderer import render_document, RenderedDocument
from src.services.approval_workflow import (
    ApprovalWorkflowManager,
    WorkflowState,
    WorkflowStage,
)
from src.models.user import (
    User,
    JobSeekerProfile,
)
from src.models.profile_extensions import (
    WorkExperience,
    Education,
    Certification,
    Project,
)


@dataclass
class GenerationRequest:
    """Request to generate documents."""
    user_id: int
    job_id: Optional[int] = None
    job_text: Optional[str] = None
    job_metadata: Optional[Dict] = None
    cv_upload_data: Optional[Dict] = None
    template_preference: Optional[str] = None
    tone: str = "professional"
    include_cover_letter: bool = True
    skip_questions: bool = False
    auto_approve: bool = False


@dataclass
class GenerationResult:
    """Result of document generation."""
    workflow_id: str
    stage: str
    cv_content: Optional[Dict] = None
    cover_letter_content: Optional[Dict] = None
    cv_pdf: Optional[bytes] = None
    cv_docx: Optional[bytes] = None
    cl_pdf: Optional[bytes] = None
    cl_docx: Optional[bytes] = None
    questions: List[Dict] = None
    changes: List[Dict] = None
    workflow_state: Optional[Dict] = None


class DocumentOrchestrator:
    """Orchestrates the complete document generation pipeline."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        self.workflow_manager = None

    def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationResult:
        """Execute the complete generation pipeline."""

        # 1. Load user data
        user = User.query.get(self.user_id)
        if not user:
            raise ValueError("User not found")

        profile = JobSeekerProfile.query.filter_by(user_id=self.user_id).first()
        if not profile:
            raise ValueError("Job seeker profile not found")

        experiences = WorkExperience.query.filter_by(user_id=self.user_id).all()
        educations = Education.query.filter_by(user_id=self.user_id).all()
        certifications = Certification.query.filter_by(user_id=self.user_id).all()
        projects = Project.query.filter_by(user_id=self.user_id).all()

        # 2. Build evidence profile
        job_metadata = request.job_metadata or {}
        if request.job_id:
            # Load job from DB
            pass
        elif request.job_text:
            job_metadata = {"description": request.job_text}

        job_analysis = None
        if request.job_text or request.job_id:
            job_analysis = analyze_job_requirements(
                job_text=request.job_text or "",
                job_metadata=job_metadata,
            )

        evidence_profile = build_candidate_evidence_profile(
            user_id=self.user_id,
            user=user,
            profile=profile,
            experiences=experiences,
            educations=educations,
            certifications=certifications,
            projects=projects,
            cv_upload_data=request.cv_upload_data,
            target_job=job_analysis.__dict__ if job_analysis else None,
        )

        # 3. Create content strategy
        preferences = {}
        if request.template_preference:
            preferences["preferred_template_key"] = request.template_preference

        strategy = create_content_strategy(evidence_profile, job_analysis, preferences)

        # 4. Initialize approval workflow
        workflow_manager = ApprovalWorkflowManager(self.user_id)
        workflow_manager.workflow_state = workflow_manager.start_workflow(
            evidence_profile=evidence_profile,
            job_analysis=job_analysis,
        )
        workflow_manager.workflow_state.content_strategy_id = str(uuid.uuid4())

        # 5. Generate questions if not skipping
        questions = []
        if not request.skip_questions:
            questions = workflow_manager.generate_questions(
                evidence_profile=evidence_profile,
                job_analysis=job_analysis,
                strategy=strategy,
            )
            questions_data = [q.__dict__ for q in questions]

            if questions and not request.auto_approve:
                # Return early for user to answer
                return GenerationResult(
                    workflow_id=workflow_manager.workflow_state.workflow_id,
                    stage=WorkflowStage.QUESTIONS.value,
                    questions=questions_data,
                    workflow_state=workflow_manager.get_workflow_summary(),
                )

        # 6. Generate documents
        cv_content = generate_cv(
            strategy=strategy,
            evidence=evidence_profile,
            job=job_analysis,
        )

        cover_letter_content = None
        if request.include_cover_letter and job_analysis:
            cover_letter_content = generate_cover_letter(
                strategy=strategy,
                evidence=evidence_profile,
                job=job_analysis,
                tone="professional",
            )

        # 7. Compute changes if existing document
        changes = []
        # Would compute diff with existing CV if provided

        # 8. Render documents
        cv_pdf = render_document(
            document_type="RESUME",
            content=cv_content,
            settings={"template_key": strategy.template_key},
            title=f"CV - {evidence_profile.identity.get('name', 'Candidate')}",
            format="pdf",
            profession=strategy.professional_positioning.one_liner,
            seniority="mid",
        ).payload

        cv_docx = render_document(
            document_type="RESUME",
            content=cv_content,
            settings={"template_key": strategy.template_key},
            title=f"CV - {evidence_profile.identity.get('name', 'Candidate')}",
            format="docx",
            profession=strategy.professional_positioning.one_liner,
            seniority="mid",
        ).payload

        cl_pdf = None
        cl_docx = None
        if cover_letter_content:
            cl_pdf = render_document(
                document_type="COVER_LETTER",
                content=cover_letter_content,
                settings={"template_key": strategy.template_key},
                title=f"Cover Letter - {evidence_profile.identity.get('name', 'Candidate')}",
                format="pdf",
                profession=strategy.professional_positioning.one_liner,
                seniority="mid",
            ).payload

            cl_docx = render_document(
                document_type="COVER_LETTER",
                content=cover_letter_content,
                settings={"template_key": strategy.template_key},
                title=f"Cover Letter - {evidence_profile.identity.get('name', 'Candidate')}",
                format="docx",
                profession=strategy.professional_positioning.one_liner,
                seniority="mid",
            ).payload

        # 9. If auto_approve, finalize
        if request.auto_approve:
            # Would save to DB
            pass

        return GenerationResult(
            workflow_id=str(uuid.uuid4()),
            stage=WorkflowStage.PREVIEW.value,
            cv_content=cv_content,
            cover_letter_content=cover_letter_content,
            cv_pdf=cv_pdf,
            cv_docx=cv_docx,
            cl_pdf=cl_pdf,
            cl_docx=cl_docx,
            questions=[],
            changes=[],
            workflow_state={
                "stage": WorkflowStage.PREVIEW.value,
                "cv_generated": True,
                "cover_letter_generated": cover_letter_content is not None,
            },
        )

    def submit_answers(self, workflow_id: str, answers: Dict[str, str]) -> Dict:
        """Submit answers to clarification questions."""
        # Would load workflow state and continue
        pass

    def approve_changes(self, workflow_id: str, change_ids: List[str]) -> Dict:
        """Accept specific changes."""
        pass

    def reject_changes(self, workflow_id: str, change_ids: List[str]) -> Dict:
        """Reject specific changes."""
        pass

    def finalize(self, workflow_id: str) -> Dict:
        """Finalize approval and save documents."""
        pass


def generate_documents(
    user_id: int,
    job_text: Optional[str] = None,
    job_metadata: Optional[Dict] = None,
    cv_upload_data: Optional[Dict] = None,
    template_preference: Optional[str] = None,
    tone: str = "professional",
    include_cover_letter: bool = True,
    skip_questions: bool = False,
    auto_approve: bool = False,
) -> GenerationResult:
    """Convenience function for document generation."""
    orchestrator = DocumentOrchestrator(user_id)
    request = GenerationRequest(
        user_id=user_id,
        job_text=job_text,
        job_metadata=job_metadata,
        cv_upload_data=cv_upload_data,
        template_preference=template_preference,
        tone=tone,
        include_cover_letter=include_cover_letter,
        skip_questions=skip_questions,
        auto_approve=auto_approve,
    )
    return orchestrator.generate(request)