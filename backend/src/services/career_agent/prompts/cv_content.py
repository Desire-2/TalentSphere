from .common import BREVITY_RULES, build_json_prompt


def build_cv_content_prompt(candidate, job, strategy):
    return build_json_prompt(
        task=(
            "Write a recruiter-ready CV using only source-backed evidence. Every entry and "
            "bullet must carry evidence_ids. Vary sentence structure naturally.\n"
            f"{BREVITY_RULES}\n"
            "Hard length budget — count the words before you answer:\n"
            "- Fit the strategy's length: one_page = at most 500 body words, two_pages = at "
            "most 750, two_plus_pages = at most 900. Never exceed the ceiling.\n"
            "- Professional summary: at most 2 sentences (about 25 words).\n"
            "- Bullets: at most 4 per entry on the most relevant recent role, at most 3 on "
            "other roles, at most 2 on older or loosely related entries; each bullet at most "
            "25 words.\n"
            "- Entry text: at most 30 words, and leave it empty when the bullets already say it.\n"
            "- At most 6 sections, only ones that serve the target job.\n"
            "STRUCTURE AND SECTION RULES:\n"
            "- Use only these section types, in this order when relevant: summary, experience, "
            "education, technical_skills, soft_skills, skills, projects, certifications, "
            "languages, volunteer, publications, awards, memberships, additional.\n"
            "- Use each section type at most once. Use the standard title for that type "
            "(Professional Summary, Work Experience, Education, Technical Skills, Soft Skills, "
            "Skills, Projects, Certifications, Languages, Volunteer Experience, Publications, "
            "Awards, Professional Memberships, Additional Information).\n"
            "- Do not invent custom or extra sections such as 'Teaching and Facilitation "
            "Experience', 'Community and Field Experience', or 'Community Engagement and "
            "Volunteer Experience'. Put all paid, teaching, facilitation, field, and community "
            "roles in experience (or volunteer only for genuinely unpaid volunteering).\n"
            "- Place every role, degree, certification, and project in exactly one section and "
            "once only. Never repeat the same entry across sections or duplicate a section.\n"
            "- Keep fields plain: headings, subheadings, dates, and locations contain only "
            "their own text. Dates contain only the date range; put the employer in "
            "subheading and the location in location.\n"
            "- Never put literal bullet, checkmark, or PDF artifacts (such as •, ✓, ✔, or "
            "(cid:127)) in any field. Every accomplishment goes in its own bullets[].text "
            "without a leading symbol. Never embed section headings inside entry text.\n"
            "Follow the strategy's prioritized_evidence_ids first and never use its "
            "omitted_evidence_ids."
        ),
        payload={"candidate": candidate, "job_analysis": job, "strategy": strategy},
        schema={"header": {"name": "string", "professional_title": "string", "email": "string", "phone": "string", "location": "string", "links": ["string"]}, "sections": [{"id": "string", "type": "string", "title": "string", "entries": [{"id": "string", "heading": "string", "subheading": "string", "dates": "string", "location": "string", "text": "string", "bullets": [{"id": "string", "text": "string", "evidence_ids": ["string"]}], "evidence_ids": ["string"]}]}]},
    )
