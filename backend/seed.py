#!/usr/bin/env python
"""
Seed the database with sample data for development/testing.

Usage (from backend/):
  python3 seed.py            # seed if seed users already exist, skip
  python3 seed.py --force    # wipe relevant seed data and re-seed
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

from dotenv import load_dotenv
from flask import Flask

# Ensure backend root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

load_dotenv()


def create_seed_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-seed-secret")

    database_url = os.getenv("DATABASE_URL")
    if database_url:
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)
        app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    else:
        db_path = os.path.join(os.path.dirname(__file__), "database", "app.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 600,
    }
    return app


app = create_seed_app()

# Import models after app + db are bound (import full set so relationships resolve)
from src.models.user import db, User, JobSeekerProfile, EmployerProfile  # noqa: E402
from src.models.company import Company, CompanyBenefit, CompanyTeamMember  # noqa: E402
from src.models.job import Job, JobCategory, JobBookmark, JobAlert, JobShare  # noqa: E402
from src.models.scholarship import (  # noqa: E402
    Scholarship,
    ScholarshipCategory,
    ScholarshipApplication,
    ScholarshipBookmark,
    ScholarshipAlert,
)
# Side-effect imports to register models referenced by relationships
import src.models.application  # noqa: F401,E402
import src.models.notification  # noqa: F401,E402
import src.models.notification_preferences  # noqa: F401,E402
import src.models.ads  # noqa: F401,E402
import src.models.opportunity_platform  # noqa: F401,E402

db.init_app(app)


def clear_seed_data():
    Job.query.filter(Job.slug.like("seed-%")).delete(synchronize_session=False)
    Scholarship.query.filter(Scholarship.slug.like("seed-%")).delete(synchronize_session=False)
    JobCategory.query.filter(JobCategory.slug.like("seed-%")).delete(synchronize_session=False)
    ScholarshipCategory.query.filter(ScholarshipCategory.slug.like("seed-%")).delete(synchronize_session=False)
    CompanyBenefit.query.filter(
        CompanyBenefit.company_id.in_(
            db.session.query(Company.id).filter(Company.slug.like("seed-%"))
        )
    ).delete(synchronize_session=False)
    EmployerProfile.query.filter(
        EmployerProfile.user_id.in_(
            db.session.query(User.id).filter(User.email.like("%@seed.talentsphere.dev"))
        )
    ).delete(synchronize_session=False)
    JobSeekerProfile.query.filter(
        JobSeekerProfile.user_id.in_(
            db.session.query(User.id).filter(User.email.like("%@seed.talentsphere.dev"))
        )
    ).delete(synchronize_session=False)
    Company.query.filter(Company.slug.like("seed-%")).delete(synchronize_session=False)
    User.query.filter(User.email.like("%@seed.talentsphere.dev")).delete(synchronize_session=False)
    db.session.commit()
    print("🧹 Cleared existing seed data.")


def seed():
    with app.app_context():
        db.create_all()

        existing_seed_users = User.query.filter(User.email.like("%@seed.talentsphere.dev")).count()
        if existing_seed_users > 0:
            print(f"ℹ️  Found {existing_seed_users} seed users already present. Use --force to re-seed.")
            return

        now = datetime.utcnow()

        admin = User(
            email="admin@seed.talentsphere.dev",
            role="admin",
            first_name="Amina",
            last_name="Diallo",
            phone="+221770000001",
            location="Dakar, Senegal",
            bio="Platform administrator (seed account).",
            is_active=True,
            is_verified=True,
        )
        admin.set_password("SeedPass123!")

        employer_user = User(
            email="employer@seed.talentsphere.dev",
            role="employer",
            first_name="Kwame",
            last_name="Mensah",
            phone="+233240000002",
            location="Accra, Ghana",
            bio="Hiring manager (seed account).",
            is_active=True,
            is_verified=True,
        )
        employer_user.set_password("SeedPass123!")

        seeker_user = User(
            email="seeker@seed.talentsphere.dev",
            role="job_seeker",
            first_name="Zara",
            last_name="Okafor",
            phone="+234800000003",
            location="Lagos, Nigeria",
            bio="Aspiring software engineer looking for opportunities across Africa.",
            is_active=True,
            is_verified=True,
        )
        seeker_user.set_password("SeedPass123!")

        db.session.add_all([admin, employer_user, seeker_user])
        db.session.flush()

        seeker_profile = JobSeekerProfile(
            user_id=seeker_user.id,
            professional_title="Junior Software Engineer",
            professional_summary="Motivated developer with experience in web applications, APIs, and data-driven products.",
            career_level="entry",
            desired_position="Software Engineer",
            desired_salary_min=15000,
            desired_salary_max=30000,
            salary_currency="USD",
            preferred_location="Lagos, Nigeria",
            preferred_locations=json.dumps(["Lagos, Nigeria", "Accra, Ghana", "Remote"]),
            job_type_preference="full-time",
            job_types=json.dumps(["full-time", "remote"]),
            availability="2-weeks",
            willing_to_relocate=True,
            years_of_experience=1,
            technical_skills=json.dumps(["Python", "JavaScript", "React", "Flask", "SQL"]),
            soft_skills=json.dumps(["Communication", "Teamwork", "Problem solving"]),
            education_level="bachelor",
            profile_visibility="public",
            open_to_opportunities=True,
        )
        db.session.add(seeker_profile)

        company = Company(
            name="SeedTech Africa",
            slug="seed-seedtech-africa",
            description="SeedTech Africa builds digital products that help African businesses grow. (Seed company)",
            tagline="Building Africa's digital future",
            website="https://example.com/seedtech",
            email="hello@seedtech.africa",
            phone="+233240000010",
            city="Accra",
            country="Ghana",
            industry="Information Technology",
            company_size="11-50",
            founded_year=2021,
            company_type="startup",
            is_verified=True,
            is_active=True,
        )
        db.session.add(company)
        db.session.flush()

        employer_profile = EmployerProfile(
            user_id=employer_user.id,
            company_id=company.id,
            job_title="Talent Lead",
            department="People",
            hiring_authority=True,
            work_email=employer_user.email,
        )
        db.session.add(employer_profile)

        benefit = CompanyBenefit(
            company_id=company.id,
            title="Flexible Remote Work",
            description="Work from anywhere with flexible hours.",
            category="time-off",
            is_highlighted=True,
            display_order=1,
        )
        db.session.add(benefit)

        cat_tech = JobCategory(
            name="Technology",
            slug="seed-technology",
            description="Software, data, IT and engineering roles.",
            icon="code",
            color="#1F9C86",
            is_active=True,
            display_order=1,
        )
        cat_design = JobCategory(
            name="Design",
            slug="seed-design",
            description="Product, UX/UI and visual design roles.",
            icon="palette",
            color="#F07C2E",
            is_active=True,
            display_order=2,
        )
        db.session.add_all([cat_tech, cat_design])
        db.session.flush()

        job1 = Job(
            company_id=company.id,
            category_id=cat_tech.id,
            posted_by=employer_user.id,
            job_source="internal",
            opportunity_type="full_time_job",
            title="Frontend Developer (React)",
            slug="seed-frontend-developer-react",
            summary="Build modern web experiences for African users using React and TypeScript.",
            description=(
                "We are looking for a Frontend Developer to join our product team. "
                "You will build responsive, accessible web applications and collaborate with designers and backend engineers."
            ),
            employment_type="full-time",
            experience_level="mid",
            education_requirement="Bachelor's degree or equivalent experience",
            location_type="hybrid",
            city="Accra",
            country="Ghana",
            is_remote=False,
            salary_min=20000,
            salary_max=35000,
            salary_currency="USD",
            salary_period="yearly",
            salary_negotiable=True,
            show_salary=True,
            required_skills=json.dumps(["React", "JavaScript", "CSS", "REST APIs"]),
            preferred_skills=json.dumps(["TypeScript", "Next.js", "Tailwind CSS"]),
            years_experience_min=2,
            years_experience_max=5,
            application_type="internal",
            status="published",
            is_active=True,
            is_featured=True,
            published_at=now - timedelta(days=2),
            expires_at=now + timedelta(days=30),
        )
        job2 = Job(
            company_id=company.id,
            category_id=cat_design.id,
            posted_by=employer_user.id,
            job_source="internal",
            opportunity_type="remote_job",
            title="Product Designer (Remote)",
            slug="seed-product-designer-remote",
            summary="Design intuitive product experiences for web and mobile platforms.",
            description=(
                "As a Product Designer, you will own the end-to-end design process: research, wireframes, "
                "prototypes, and high-fidelity UI. Work closely with PMs and engineers."
            ),
            employment_type="contract",
            experience_level="mid",
            location_type="remote",
            is_remote=True,
            remote_policy="Fully remote within Africa time zones (UTC-1 to UTC+3).",
            salary_min=18000,
            salary_max=28000,
            salary_currency="USD",
            salary_period="yearly",
            salary_negotiable=False,
            show_salary=True,
            required_skills=json.dumps(["Figma", "User research", "Prototyping"]),
            preferred_skills=json.dumps(["Design systems", "Accessibility"]),
            years_experience_min=2,
            application_type="internal",
            status="published",
            is_active=True,
            is_featured=False,
            published_at=now - timedelta(days=1),
            expires_at=now + timedelta(days=45),
        )
        db.session.add_all([job1, job2])
        db.session.flush()

        sch_cat_undergrad = ScholarshipCategory(
            name="Undergraduate",
            slug="seed-undergraduate",
            description="Scholarships for bachelor's degree studies.",
            icon="graduation-cap",
            color="#3ECFB2",
            is_active=True,
            display_order=1,
        )
        sch_cat_postgrad = ScholarshipCategory(
            name="Postgraduate",
            slug="seed-postgraduate",
            description="Scholarships for master's and PhD studies.",
            icon="book-open",
            color="#0B1C3A",
            is_active=True,
            display_order=2,
        )
        db.session.add_all([sch_cat_undergrad, sch_cat_postgrad])
        db.session.flush()

        scholarship1 = Scholarship(
            category_id=sch_cat_undergrad.id,
            posted_by=admin.id,
            scholarship_source="internal",
            title="AfriTech Bridge Future Leaders Scholarship",
            slug="seed-afritech-bridge-future-leaders",
            summary="Support for outstanding African students pursuing undergraduate degrees in STEM.",
            description=(
                "This scholarship supports talented African students who demonstrate academic excellence "
                "and leadership potential in science, technology, engineering, or mathematics."
            ),
            scholarship_type="merit-based",
            study_level="undergraduate",
            field_of_study="STEM",
            location_type="any",
            amount_min=2000,
            amount_max=5000,
            currency="USD",
            funding_type="partial",
            renewable=True,
            duration_years=1,
            min_gpa=3.2,
            application_deadline=now + timedelta(days=60),
            application_type="external",
            application_url="https://example.com/scholarships/future-leaders",
            requires_transcript=True,
            requires_recommendation_letters=True,
            num_recommendation_letters=2,
            requires_essay=True,
            status="published",
            is_active=True,
            is_featured=True,
            published_at=now - timedelta(days=5),
        )
        scholarship2 = Scholarship(
            category_id=sch_cat_postgrad.id,
            posted_by=admin.id,
            scholarship_source="internal",
            title="Pan-African Graduate Research Grant",
            slug="seed-pan-african-graduate-research-grant",
            summary="Funding for postgraduate research projects addressing African development challenges.",
            description=(
                "A grant for master's and doctoral candidates conducting research that contributes to "
                "sustainable development across Africa."
            ),
            scholarship_type="research",
            study_level="graduate,phd",
            field_of_study="Research & Innovation",
            location_type="specific-country",
            country="Kenya",
            amount_min=5000,
            amount_max=15000,
            currency="USD",
            funding_type="partial",
            renewable=False,
            duration_years=2,
            min_gpa=3.5,
            max_age=35,
            application_deadline=now + timedelta(days=90),
            application_type="external",
            application_url="https://example.com/scholarships/research-grant",
            requires_transcript=True,
            requires_recommendation_letters=True,
            num_recommendation_letters=3,
            requires_essay=True,
            status="published",
            is_active=True,
            is_featured=False,
            published_at=now - timedelta(days=3),
        )
        db.session.add_all([scholarship1, scholarship2])

        db.session.commit()

        print("✅ Seed data created successfully!")
        print("")
        print("Seed accounts (password for all: SeedPass123!):")
        print("  Admin:    admin@seed.talentsphere.dev")
        print("  Employer: employer@seed.talentsphere.dev  (company: SeedTech Africa)")
        print("  Seeker:   seeker@seed.talentsphere.dev")
        print("")
        print("Created:")
        print("  - Companies: 1 (SeedTech Africa)")
        print("  - Job categories: 2, Jobs: 2")
        print("  - Scholarship categories: 2, Scholarships: 2")


def main():
    parser = argparse.ArgumentParser(description="Seed TalentSphere database with sample data.")
    parser.add_argument("--force", action="store_true", help="Clear existing seed data and re-seed.")
    args = parser.parse_args()

    with app.app_context():
        if args.force:
            clear_seed_data()
        seed()


if __name__ == "__main__":
    main()
