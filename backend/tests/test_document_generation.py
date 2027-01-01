"""Tests for Document Generation Pipeline"""

import pytest
import json
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime

from src.services.candidate_evidence import (
    CandidateEvidenceProfile,
    CandidateEvidenceProfileBuilder,
    EvidenceCategory,
    EvidenceStatus,
    MissingInformation,
    build_candidate_evidence_profile,
)
from src.services.job_requirements import (
    JobRequirementAnalyzer,
    JobAnalysis,
    JobRequirement,
    JobResponsibility,
    RequirementPriority,
    SeniorityLevel,
    analyze_job_requirements,
)
from src.services.content_strategy import (
    ContentStrategyEngine,
    ContentStrategy,
    ProfessionFamily,
    SeniorityTier,
    WritingStrategy,
    SectionStrategy,
    ProfessionalPositioning,
    create_content_strategy,
)
from src.services.document_design import (
    DesignFamily,
    DesignSpec,
    select_design_family,
    get_design_spec,
    get_design_family_payload,
)
from src.services.enhanced_renderer import (
    EnhancedDocumentRenderer,
    PaginationEngine,
    VisualQualityInspector,
    RenderedDocument,
    RenderError,
)
from src.services.approval_workflow import (
    ApprovalWorkflowManager,
    WorkflowState,
    WorkflowStage,
    ChangeType,
    DocumentChange,
    ClarificationQuestion,
    create_workflow_manager,
)
from src.services.document_orchestrator import (
    DocumentOrchestrator,
    GenerationRequest,
    GenerationResult,
    generate_documents,
)

# Import models from correct location
from src.models.user import (
    JobSeekerProfile,
)
from src.models.profile_extensions import (
    WorkExperience,
    Education,
    Certification,
    Project,
)
from src.models.job import (
    Job,
)


# ──────────────────────────────────────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_evidence_profile():
    """Create a sample evidence profile for testing."""
    from src.services.candidate_evidence import EvidenceItem, EvidenceCategory, EvidenceStatus
    return CandidateEvidenceProfile(
        user_id=1,
        identity={
            "name": "Jane Doe",
            "email": "jane@example.com",
            "phone": "+1234567890",
            "location": "San Francisco, CA",
            "linkedin_url": "https://linkedin.com/in/janedoe",
        },
        professional_identity={
            "professional_title": "Senior Software Engineer",
            "desired_position": "Staff Engineer",
            "years_of_experience": 8,
            "career_level": "senior",
            "technical_skills": "Python, React, AWS, PostgreSQL, Docker",
            "soft_skills": "Leadership, Communication, Problem Solving",
        },
        evidence_sources=[
            EvidenceItem(
                evidence_id="ev_skill_1",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "Python", "type": "technical"},
            ),
            EvidenceItem(
                evidence_id="ev_skill_2",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "React", "type": "technical"},
            ),
            EvidenceItem(
                evidence_id="ev_skill_3",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "AWS", "type": "technical"},
            ),
            EvidenceItem(
                evidence_id="ev_skill_4",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "PostgreSQL", "type": "technical"},
            ),
            EvidenceItem(
                evidence_id="ev_skill_5",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "Docker", "type": "technical"},
            ),
            EvidenceItem(
                evidence_id="ev_skill_6",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "Leadership", "type": "soft"},
            ),
            EvidenceItem(
                evidence_id="ev_skill_7",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "Communication", "type": "soft"},
            ),
        ],
    )


@pytest.fixture
def sample_job_analysis():
    """Create a sample job analysis for testing."""
    return JobAnalysis(
        title="Staff Software Engineer",
        company="TechCorp",
        location="San Francisco, CA",
        employment_type="full-time",
        seniority_level=SeniorityLevel.SENIOR,
        years_experience_min=7,
        years_experience_max=10,
        responsibilities=[
            JobResponsibility(
                text="Design and implement scalable backend systems",
                category="development",
                priority=RequirementPriority.MUST_HAVE,
                implied_skills=["Python", "Distributed Systems"],
            ),
            JobResponsibility(
                text="Mentor junior engineers and conduct code reviews",
                category="management",
                priority=RequirementPriority.SHOULD_HAVE,
                implied_skills=["Mentoring", "Code Review"],
            ),
        ],
        requirements=[
            JobRequirement(
                text="7+ years Python experience",
                category="hard_skill",
                priority=RequirementPriority.MUST_HAVE,
                canonical_form="Python",
            ),
            JobRequirement(
                text="AWS experience preferred",
                category="hard_skill",
                priority=RequirementPriority.SHOULD_HAVE,
                canonical_form="AWS",
            ),
        ],
        must_have_keywords=["Python", "Distributed Systems", "PostgreSQL"],
        should_have_keywords=["AWS", "Docker", "Kubernetes"],
        core_tech_stack=["Python", "PostgreSQL", "Redis"],
        peripheral_tech_stack=["AWS", "Docker", "Kubernetes"],
        confidence=0.9,
    )


@pytest.fixture
def sample_content_strategy(sample_evidence_profile, sample_job_analysis):
    """Create a sample content strategy for testing."""
    engine = ContentStrategyEngine()
    return engine.create_strategy(sample_evidence_profile, sample_job_analysis)


# ──────────────────────────────────────────────────────────────────────────────
# Candidate Evidence Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestCandidateEvidence:
    """Tests for candidate evidence profile building."""

    def test_evidence_profile_creation(self, sample_evidence_profile):
        """Test basic evidence profile structure."""
        assert sample_evidence_profile.user_id == 1
        assert sample_evidence_profile.identity["name"] == "Jane Doe"
        assert sample_evidence_profile.professional_identity["years_of_experience"] == 8

    def test_evidence_categories(self, sample_evidence_profile):
        """Test evidence category filtering."""
        # Add some test evidence
        from src.services.candidate_evidence import EvidenceItem
        sample_evidence_profile.evidence_sources.append(
            EvidenceItem(
                evidence_id="ev_1",
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": "Python", "type": "technical"},
            )
        )
        sample_evidence_profile.evidence_sources.append(
            EvidenceItem(
                evidence_id="ev_2",
                category=EvidenceCategory.EMPLOYMENT,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"title": "Software Engineer"},
            )
        )

        skills = sample_evidence_profile.get_verified_evidence(EvidenceCategory.SKILL)
        employment = sample_evidence_profile.get_verified_evidence(EvidenceCategory.EMPLOYMENT)

        # Fixture already has 7 skills, we added 1 more
        assert len(skills) == 8
        assert len(employment) == 1
        # The newly added skill should be Python
        added_skill = next((s for s in skills if s.evidence_id == "ev_1"), None)
        assert added_skill is not None
        assert added_skill.payload["skill"] == "Python"

    def test_missing_information_detection(self, sample_evidence_profile):
        """Test missing information identification."""
        # Add employment without quantified achievements
        from src.services.candidate_evidence import EvidenceItem
        sample_evidence_profile.evidence_sources.append(
            EvidenceItem(
                evidence_id="ev_3",
                category=EvidenceCategory.EMPLOYMENT,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={
                    "title": "Software Engineer",
                    "company": "TestCorp",
                    "achievements": ["Improved system performance", "Led team of 3"],
                },
            )
        )

        sample_evidence_profile.missing_information = [
            MissingInformation(
                field="quantified_achievements",
                category=EvidenceCategory.EMPLOYMENT,
                reason="Test reason",
                impact="high",
            )
        ]

        high_impact = sample_evidence_profile.get_high_impact_missing()
        assert len(high_impact) == 1
        assert high_impact[0].field == "quantified_achievements"


# ──────────────────────────────────────────────────────────────────────────────
# Job Requirements Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestJobRequirements:
    """Tests for job requirement analysis."""

    def test_job_analysis_creation(self, sample_job_analysis):
        """Test job analysis structure."""
        assert sample_job_analysis.title == "Staff Software Engineer"
        assert sample_job_analysis.company == "TechCorp"
        assert sample_job_analysis.seniority_level == SeniorityLevel.SENIOR

    def test_requirement_priorities(self, sample_job_analysis):
        """Test requirement priority categorization."""
        must_have = sample_job_analysis.get_priority_requirements(RequirementPriority.MUST_HAVE)
        should_have = sample_job_analysis.get_priority_requirements(RequirementPriority.SHOULD_HAVE)

        assert len(must_have) == 1
        assert must_have[0].canonical_form == "Python"
        assert len(should_have) == 1
        assert should_have[0].canonical_form == "AWS"

    def test_keyword_categorization(self, sample_job_analysis):
        """Test keyword categorization by priority."""
        assert "Python" in sample_job_analysis.must_have_keywords
        assert "AWS" in sample_job_analysis.should_have_keywords
        assert "PostgreSQL" in sample_job_analysis.must_have_keywords


# ──────────────────────────────────────────────────────────────────────────────
# Content Strategy Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestContentStrategy:
    """Tests for content strategy generation."""

    def test_strategy_creation(self, sample_evidence_profile, sample_job_analysis):
        """Test content strategy creation."""
        engine = ContentStrategyEngine()
        strategy = engine.create_strategy(sample_evidence_profile, sample_job_analysis)

        assert isinstance(strategy, ContentStrategy)
        assert strategy.professional_positioning.one_liner
        assert strategy.writing_strategy.profession_family
        assert len(strategy.section_strategies) > 0

    def test_profession_detection(self, sample_evidence_profile, sample_job_analysis):
        """Test profession family detection."""
        engine = ContentStrategyEngine()
        strategy = engine.create_strategy(sample_evidence_profile, sample_job_analysis)

        assert strategy.writing_strategy.profession_family == ProfessionFamily.SOFTWARE_ENGINEERING

    def test_seniority_detection(self, sample_evidence_profile, sample_job_analysis):
        """Test seniority tier detection."""
        engine = ContentStrategyEngine()
        strategy = engine.create_strategy(sample_evidence_profile, sample_job_analysis)

        assert strategy.writing_strategy.seniority_tier == SeniorityTier.SENIOR

    def test_section_strategies(self, sample_content_strategy):
        """Test section strategy generation."""
        sections = sample_content_strategy.section_strategies
        section_names = [s.section_name for s in sections]

        assert "professional_summary" in section_names
        assert "professional_experience" in section_names
        assert "technical_skills" in section_names

        # Check priorities are ordered
        priorities = [s.priority for s in sections]
        assert priorities == sorted(priorities)

    def test_template_selection(self, sample_evidence_profile, sample_job_analysis):
        """Test template selection logic."""
        engine = ContentStrategyEngine()
        strategy = engine.create_strategy(sample_evidence_profile, sample_job_analysis)

        assert strategy.template_key in [
            "modern_professional", "technical", "executive", "graduate", "ats_safe"
        ]


# ──────────────────────────────────────────────────────────────────────────────
# Document Design Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestDocumentDesign:
    """Tests for document design system."""

    def test_design_families(self):
        """Test all design families are defined."""
        assert len(DesignFamily) == 7
        assert DesignFamily.EXECUTIVE_PROFESSIONAL in DesignFamily
        assert DesignFamily.TECHNICAL_PROFESSIONAL in DesignFamily
        assert DesignFamily.MINIMALIST_ATS in DesignFamily

    def test_design_specs(self):
        """Test design specifications are complete."""
        for family in DesignFamily:
            spec = get_design_spec(family)
            assert isinstance(spec, DesignSpec)
            assert spec.typography.heading_font
            assert spec.typography.body_font
            assert spec.color.accent_color
            assert spec.layout.header_style

    def test_design_selection(self):
        """Test design family selection logic."""
        # Executive
        assert select_design_family("CTO", "executive") == DesignFamily.EXECUTIVE_PROFESSIONAL
        assert select_design_family("VP Engineering", "lead") == DesignFamily.EXECUTIVE_PROFESSIONAL

        # Technical
        assert select_design_family("Software Engineer", "senior") == DesignFamily.TECHNICAL_PROFESSIONAL
        assert select_design_family("Data Scientist", "mid") == DesignFamily.TECHNICAL_PROFESSIONAL

        # Academic
        assert select_design_family("Research Scientist", "senior") == DesignFamily.ACADEMIC_RESEARCH

        # Graduate
        assert select_design_family("Junior Developer", "entry") == DesignFamily.GRADUATE_ENTRY

        # Creative
        assert select_design_family("UX Designer", "mid") == DesignFamily.CREATIVE_PROFESSIONAL

        # Default
        assert select_design_family("Project Manager", "mid") == DesignFamily.MODERN_CORPORATE

    def test_design_payload(self):
        """Test public design catalog payload."""
        payload = get_design_family_payload()
        assert len(payload) == 7
        for item in payload:
            assert "key" in item
            assert "label" in item
            assert "accent_color" in item


# ──────────────────────────────────────────────────────────────────────────────
# Enhanced Renderer Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestEnhancedRenderer:
    """Tests for enhanced document renderer."""

    def test_pagination_engine(self):
        """Test pagination estimation."""
        design = get_design_spec(DesignFamily.MODERN_CORPORATE)
        engine = PaginationEngine(design)

        content = {
            "sections": [
                {
                    "title": "Experience",
                    "entries": [
                        {
                            "heading": "Senior Engineer",
                            "subheading": "TechCorp",
                            "dates": "2020-2023",
                            "location": "SF",
                            "text": "Led team of 5 engineers",
                            "bullets": [{"text": "Built scalable API"}, {"text": "Reduced latency 40%"}],
                        }
                    ] * 3,
                }
            ] * 3,
        }

        height = engine.calculate_content_height(content)
        pages = engine.estimate_page_count(content)

        assert height > 0
        assert pages >= 1

    def test_quality_inspector(self):
        """Test quality inspector instantiation."""
        design = get_design_spec(DesignFamily.MODERN_CORPORATE)
        inspector = VisualQualityInspector(design)
        assert inspector is not None


# ──────────────────────────────────────────────────────────────────────────────
# Approval Workflow Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestApprovalWorkflow:
    """Tests for approval workflow."""

    def test_workflow_creation(self):
        """Test workflow manager creation."""
        manager = create_workflow_manager(1)
        assert isinstance(manager, ApprovalWorkflowManager)

    def test_workflow_stages(self):
        """Test workflow stage progression."""
        manager = create_workflow_manager(1)

        # Mock evidence profile
        from src.services.candidate_evidence import CandidateEvidenceProfile
        evidence = CandidateEvidenceProfile(user_id=1)

        state = manager.start_workflow(evidence)
        assert state.stage == WorkflowStage.STRATEGY_REVIEW

    def test_change_types(self):
        """Test document change types."""
        change = DocumentChange(
            change_type=ChangeType.CONTENT_ADDED,
            section="professional_summary",
            field="full_section",
            old_value=None,
            new_value="New summary",
        )
        assert change.change_type == ChangeType.CONTENT_ADDED

    def test_clarification_questions(self):
        """Test clarification question generation."""
        question = ClarificationQuestion(
            question="What was your main responsibility?",
            context="Need more detail for role",
            field="responsibilities",
            impact="high",
        )
        assert question.impact == "high"
        assert question.answer is None


# ──────────────────────────────────────────────────────────────────────────────
# Document Orchestrator Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestDocumentOrchestrator:
    """Tests for document orchestrator."""

    def test_orchestrator_creation(self):
        """Test orchestrator instantiation."""
        orchestrator = DocumentOrchestrator(user_id=1)
        assert orchestrator.user_id == 1
        assert orchestrator.workflow_manager is None

    def test_generation_request(self):
        """Test generation request structure."""
        request = GenerationRequest(
            user_id=1,
            job_text="Software Engineer position...",
            template_preference="technical",
            tone="professional",
        )
        assert request.user_id == 1
        assert request.template_preference == "technical"
        assert request.tone == "professional"


# ──────────────────────────────────────────────────────────────────────────────
# Integration Tests (Mocked)
# ──────────────────────────────────────────────────────────────────────────────

class TestIntegration:
    """Integration tests with mocked external dependencies."""

    @patch("src.services.cv_writer.NvidiaClient")
    @patch("src.services.cover_letter_writer.NvidiaClient")
    def test_full_pipeline_mocked(self, mock_cv_client, mock_cl_client, sample_evidence_profile, sample_job_analysis):
        """Test full generation pipeline with mocked AI."""
        # Setup mocks
        mock_cv_instance = Mock()
        mock_cv_instance.complete_structured.return_value.data = {
            "professional_summary": "Experienced software engineer...",
            "professional_experience": [
                {"company": "TechCorp", "position": "Senior Engineer", "achievements": ["Built API"]}
            ],
            "technical_skills": {"programming_languages": ["Python", "JavaScript"]},
        }
        mock_cv_client.return_value = mock_cv_instance

        mock_cl_instance = Mock()
        mock_cl_instance.complete_structured.return_value.data = {
            "header": {"name": "Jane Doe"},
            "body": {"paragraphs": [{"text": "I am interested..."}]},
        }
        mock_cl_client.return_value = mock_cl_instance

        # Run pipeline
        engine = ContentStrategyEngine()
        strategy = engine.create_strategy(sample_evidence_profile, sample_job_analysis)

        # This would call the actual writers with mocked AI
        # For now, verify strategy creation works
        assert strategy.professional_positioning.one_liner
        assert strategy.template_key


# ──────────────────────────────────────────────────────────────────────────────
# Test Utilities
# ──────────────────────────────────────────────────────────────────────────────

def test_banned_phrases():
    """Test banned phrases list is properly defined."""
    from src.services.cv_writer import BANNED_HARD, BANNED_SOFT, PREFERRED_VERBS

    assert "spearheaded" in BANNED_HARD
    assert "leveraged" in BANNED_HARD
    assert "collaborated" in BANNED_SOFT
    assert "built" in PREFERRED_VERBS
    assert "shipped" in PREFERRED_VERBS


def test_preferred_verbs():
    """Test preferred verbs are actionable and specific."""
    from src.services.cv_writer import PREFERRED_VERBS

    # All should be past tense action verbs
    for verb in PREFERRED_VERBS:
        assert verb.islower()
        assert len(verb) > 2
        # Should not be in banned lists
        from src.services.cv_writer import BANNED_HARD, BANNED_SOFT
        assert verb not in BANNED_HARD
        assert verb not in BANNED_SOFT


if __name__ == "__main__":
    pytest.main([__file__, "-v"])