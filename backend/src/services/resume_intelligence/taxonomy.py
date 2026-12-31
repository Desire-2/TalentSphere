"""Original skill, title, degree and phrase taxonomy for Resume Intelligence.

Everything in this module was authored for TalentSphere. Canonical terms are
lowercase; values list recognised aliases (also lowercase). Aliases are
deliberately conservative — unmatched terms must stay unmatched rather than be
guessed from unrelated words.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .text import normalize_phrase


def _skill(*aliases: str) -> List[str]:
    return [normalize_phrase(alias) for alias in aliases if normalize_phrase(alias)]


# Canonical hard skill -> aliases
HARD_SKILLS: Dict[str, List[str]] = {
    # Languages & core programming
    "python": _skill("python3", "python 3"),
    "java": _skill("java 8", "java 11", "java 17"),
    "javascript": _skill("js", "ecmascript", "java script"),
    "typescript": _skill("ts"),
    "c++": _skill("cpp", "c plus plus"),
    "c#": _skill("csharp", "c sharp"),
    "php": _skill("php7", "php8"),
    "ruby": _skill("ruby on rails", "rails"),
    "kotlin": _skill(),
    "swift": _skill("swiftui"),
    "scala": _skill(),
    "rust": _skill(),
    "golang": _skill("go programming", "go language"),
    "r programming": _skill("r language", "rstudio", "r shiny"),
    "matlab": _skill(),
    "bash": _skill("shell scripting", "shell script", "shell"),
    "sql": _skill("structured query language"),
    "html": _skill("html5"),
    "css": _skill("css3"),
    "sass": _skill("scss"),
    # Frontend
    "react": _skill("react.js", "reactjs", "react js"),
    "next.js": _skill("nextjs", "next js"),
    "vue": _skill("vue.js", "vuejs", "vue js"),
    "angular": _skill("angular.js", "angularjs", "angular js"),
    "svelte": _skill("sveltekit"),
    "redux": _skill("redux toolkit", "react redux"),
    "tailwind": _skill("tailwind css", "tailwindcss"),
    "bootstrap": _skill("bootstrap 5"),
    "jquery": _skill(),
    "webpack": _skill(),
    "vite": _skill(),
    "accessibility": _skill("wcag", "a11y", "web accessibility"),
    # Backend / APIs
    "node.js": _skill("nodejs", "node js", "node"),
    "express": _skill("express.js", "expressjs", "express js"),
    "django": _skill("django rest framework", "drf"),
    "flask": _skill(),
    "fastapi": _skill("fast api"),
    "spring boot": _skill("spring", "springboot"),
    "laravel": _skill(),
    "asp.net": _skill(".net", "dotnet", "asp net", "net core"),
    "rest api": _skill("rest apis", "restful api", "restful apis", "rest", "restful", "restful services", "rest api design"),
    "graphql": _skill("apollo graphql"),
    "grpc": _skill("g rpc"),
    "microservices": _skill("micro services", "microservice architecture"),
    "websockets": _skill("web sockets", "socket.io"),
    "message queues": _skill("rabbitmq", "sqs", "celery"),
    # Data / ML
    "machine learning": _skill("ml", "machine-learning"),
    "deep learning": _skill("neural networks", "neural network"),
    "nlp": _skill("natural language processing"),
    "computer vision": _skill("image processing"),
    "data analysis": _skill("data analytics", "data analyzing"),
    "data science": _skill("data scientist"),
    "data engineering": _skill("data pipelines", "data pipeline"),
    "data visualization": _skill("data visualisation", "dashboards", "dashboarding"),
    "pandas": _skill(),
    "numpy": _skill(),
    "scikit-learn": _skill("sklearn", "scikit learn"),
    "tensorflow": _skill(),
    "pytorch": _skill("torch"),
    "keras": _skill(),
    "spark": _skill("apache spark", "pyspark"),
    "hadoop": _skill("apache hadoop"),
    "kafka": _skill("apache kafka"),
    "airflow": _skill("apache airflow"),
    "etl": _skill("etl pipelines", "etl pipeline", "extract transform load", "elt"),
    "data warehousing": _skill("data warehouse", "data warehouses"),
    "data modeling": _skill("data modelling", "dimensional modeling"),
    "statistics": _skill("statistical analysis", "statistical modeling"),
    "a/b testing": _skill("ab testing", "split testing", "experimentation"),
    "tableau": _skill(),
    "power bi": _skill("powerbi", "power-bi"),
    "looker": _skill("looker studio"),
    "excel": _skill("microsoft excel", "ms excel", "advanced excel", "excel spreadsheets"),
    "google analytics": _skill("ga4", "google analytics 4"),
    "dbt": _skill("data build tool"),
    "snowflake": _skill(),
    "bigquery": _skill("big query"),
    "redshift": _skill("amazon redshift"),
    "databricks": _skill(),
    # Databases
    "postgresql": _skill("postgres", "psql", "postgres sql", "postgre sql"),
    "mysql": _skill("mariadb"),
    "sqlite": _skill(),
    "mongodb": _skill("mongo", "mongo db"),
    "redis": _skill(),
    "elasticsearch": _skill("elastic search", "opensearch"),
    "dynamodb": _skill("dynamo db"),
    "oracle database": _skill("oracle db", "oracle sql", "pl/sql", "plsql"),
    "sql server": _skill("mssql", "microsoft sql server", "ms sql"),
    "firebase": _skill("firestore"),
    "supabase": _skill(),
    "cassandra": _skill(),
    # Cloud / DevOps
    "aws": _skill("amazon web services", "amazon aws"),
    "azure": _skill("microsoft azure"),
    "gcp": _skill("google cloud platform", "google cloud"),
    "docker": _skill("containerization", "containerisation", "containers"),
    "kubernetes": _skill("k8s", "kube"),
    "terraform": _skill("infrastructure as code", "iac"),
    "ansible": _skill(),
    "jenkins": _skill(),
    "github actions": _skill("gh actions"),
    "gitlab ci": _skill("gitlab ci/cd", "gitlab-ci"),
    "ci/cd": _skill("cicd", "ci cd", "continuous integration", "continuous delivery", "continuous deployment"),
    "linux": _skill("ubuntu", "unix", "linux administration"),
    "nginx": _skill(),
    "git": _skill("version control", "github", "gitlab", "bitbucket"),
    "prometheus": _skill("grafana", "observability"),
    "monitoring": _skill("logging", "alerting", "application monitoring"),
    "serverless": _skill("aws lambda", "lambda functions", "cloud functions"),
    "devops": _skill("dev ops", "devops practices"),
    "sre": _skill("site reliability engineering", "site reliability"),
    # Security / compliance (technical)
    "cybersecurity": _skill("cyber security", "information security", "infosec"),
    "penetration testing": _skill("penetration testing", "pentesting", "pen testing", "ethical hacking"),
    "vulnerability assessment": _skill("vulnerability management", "vulnerability scanning"),
    "owasp": _skill("owasp top 10"),
    "siem": _skill("splunk", "security operations"),
    "iso 27001": _skill("iso27001"),
    "soc 2": _skill("soc2"),
    "gdpr": _skill("data protection", "data privacy"),
    "encryption": _skill("cryptography"),
    "iam": _skill("identity and access management", "access management"),
    "network security": _skill("firewalls", "firewall"),
    # Mobile
    "react native": _skill("react-native"),
    "flutter": _skill("dart"),
    "android": _skill("android development", "kotlin android"),
    "ios": _skill("ios development"),
    # Testing / QA
    "unit testing": _skill("unit tests", "unit test"),
    "integration testing": _skill("integration tests"),
    "test automation": _skill("automated testing", "test automation frameworks"),
    "selenium": _skill("webdriver"),
    "cypress": _skill(),
    "playwright": _skill(),
    "jest": _skill(),
    "pytest": _skill(),
    "manual testing": _skill("manual qa"),
    "qa": _skill("quality assurance"),
    "tdd": _skill("test driven development", "test-driven development"),
    "api testing": _skill("postman", "soapui"),
    "load testing": _skill("performance testing", "jmeter", "k6"),
    # Design
    "figma": _skill(),
    "sketch": _skill("adobe xd"),
    "photoshop": _skill("adobe photoshop"),
    "illustrator": _skill("adobe illustrator"),
    "ui/ux": _skill("ui ux", "ux design", "ui design", "user experience", "user interface", "ux", "ui"),
    "wireframing": _skill("wireframes", "wireframe"),
    "prototyping": _skill("prototypes", "interactive prototypes"),
    "user research": _skill("usability testing", "user interviews"),
    "design systems": _skill("design system", "component library"),
    "canva": _skill(),
    "indesign": _skill("adobe indesign"),
    # Product / Project / Business tools
    "agile": _skill("agile methodologies", "agile methodology"),
    "scrum": _skill("scrum master", "sprint planning"),
    "kanban": _skill(),
    "jira": _skill("atlassian jira"),
    "confluence": _skill(),
    "trello": _skill(),
    "asana": _skill(),
    "product management": _skill("product manager", "product strategy"),
    "product roadmap": _skill("product roadmapping", "roadmapping", "roadmap"),
    "user stories": _skill("user story", "acceptance criteria"),
    "project management": _skill("project planning", "project coordination"),
    "pmp": _skill("project management professional"),
    "prince2": _skill("prince 2"),
    "risk management": _skill("risk assessment", "risk mitigation"),
    "budgeting": _skill("budget management", "budget planning"),
    "vendor management": _skill("third party management", "supplier management"),
    "change management": _skill("organizational change"),
    "business analysis": _skill("business analyst", "requirements gathering", "requirements analysis"),
    "sap": _skill("sap erp", "sap s/4hana"),
    "erp": _skill("enterprise resource planning"),
    "crm": _skill("customer relationship management"),
    "salesforce": _skill("salesforce crm"),
    "hubspot": _skill(),
    "zoho": _skill("zoho crm"),
    "quickbooks": _skill(),
    # Marketing / Sales
    "seo": _skill("search engine optimization", "search engine optimisation"),
    "sem": _skill("search engine marketing"),
    "google ads": _skill("adwords", "google adwords", "ppc", "pay per click"),
    "meta ads": _skill("facebook ads", "instagram ads", "paid social"),
    "social media marketing": _skill("social media management", "social media strategy"),
    "content marketing": _skill("content strategy", "content creation"),
    "email marketing": _skill("mailchimp", "klaviyo", "email campaigns"),
    "copywriting": _skill("copy writing", "copywriter"),
    "brand strategy": _skill("branding", "brand management"),
    "market research": _skill("market analysis", "competitive analysis"),
    "campaign management": _skill("campaign manager", "marketing campaigns"),
    "lead generation": _skill("lead gen", "prospecting"),
    "b2b sales": _skill("b2b", "business to business sales"),
    "account management": _skill("key account management", "client management"),
    "cold calling": _skill("outbound calling"),
    "pipeline management": _skill("sales pipeline", "sales pipeline management"),
    "marketing automation": _skill("marketo", "pardot"),
    "conversion rate optimization": _skill("cro", "conversion optimization"),
    # Finance / Operations
    "financial analysis": _skill("financial analyst", "financial modeling", "financial modelling"),
    "accounting": _skill("bookkeeping", "accounts payable", "accounts receivable", "general ledger"),
    "ifrs": _skill(),
    "gaap": _skill("us gaap"),
    "forecasting": _skill("financial forecasting", "demand forecasting", "sales forecasting"),
    "auditing": _skill("audit", "internal audit", "external audit"),
    "payroll": _skill("payroll processing", "payroll management"),
    "tax": _skill("taxation", "tax compliance", "vat"),
    "procurement": _skill("purchasing", "sourcing"),
    "supply chain": _skill("supply chain management"),
    "inventory management": _skill("stock management", "inventory control"),
    "logistics": _skill("logistics management", "warehouse management"),
    "operations management": _skill("operations coordination"),
    "lean": _skill("lean manufacturing", "lean six sigma"),
    "six sigma": _skill("green belt", "black belt"),
    "quality control": _skill("quality assurance and control", "qc"),
    "process improvement": _skill("process optimization", "process optimisation"),
    "health and safety": _skill("hse", "ehs", "occupational health and safety"),
    "facility management": _skill("facilities management"),
    # HR
    "recruitment": _skill("recruiting", "talent acquisition", "talent sourcing"),
    "onboarding": _skill("employee onboarding"),
    "employee relations": _skill("labour relations", "labor relations"),
    "performance management": _skill("performance reviews", "performance appraisal"),
    "hris": _skill("workday", "bamboohr", "successfactors", "hr information system"),
    "compensation and benefits": _skill("compensation", "benefits administration", "payroll and benefits"),
    "training and development": _skill("learning and development", "l&d", "employee training"),
    # Languages / other verifiable credentials
    "english": _skill("fluent english"),
    "french": _skill("fluent french"),
    "kinyarwanda": _skill(),
    "swahili": _skill("kiswahili"),
    "spanish": _skill(),
    "arabic": _skill(),
    "german": _skill(),
    "portuguese": _skill(),
    "mandarin": _skill("chinese"),
    "amharic": _skill(),
    "first aid": _skill(),
    "driving license": _skill("driver license", "driving licence", "valid driver's license"),
}

# Canonical soft skill -> aliases
SOFT_SKILLS: Dict[str, List[str]] = {
    "communication": _skill("communication skills", "verbal communication", "written communication", "strong communication", "communicating"),
    "teamwork": _skill("team work", "team collaboration", "collaboration", "collaborative", "works well in teams"),
    "leadership": _skill("team leadership", "leading teams", "leadership skills", "people leadership"),
    "problem solving": _skill("problem-solving", "problem solving skills", "troubleshooting", "diagnosing problems"),
    "critical thinking": _skill("analytical thinking", "analytical skills", "critical analysis", "logical reasoning"),
    "time management": _skill("prioritization", "prioritisation", "managing deadlines", "meeting deadlines"),
    "adaptability": _skill("adaptable", "adaptability", "flexibility", "flexible"),
    "attention to detail": _skill("detail oriented", "detail-oriented", "detail orientation", "accurate and detail oriented"),
    "organization": _skill("organizational skills", "organisational skills", "organizing", "multitasking", "multi tasking"),
    "interpersonal skills": _skill("interpersonal", "relationship building", "relationship management"),
    "conflict resolution": _skill("conflict management", "dispute resolution", "de escalation"),
    "emotional intelligence": _skill("empathy", "self awareness"),
    "mentoring": _skill("mentorship", "coaching", "developing others", "coaching and mentoring"),
    "stakeholder management": _skill("stakeholder engagement", "stakeholder communication", "stakeholder liaison", "managing stakeholders"),
    "presentation skills": _skill("public speaking", "presenting", "presentation", "presentations"),
    "customer service": _skill("customer orientation", "client relations", "customer care", "client service"),
    "negotiation": _skill("negotiation skills", "negotiating"),
    "creativity": _skill("creative thinking", "innovation", "innovative"),
    "work ethic": _skill("strong work ethic", "reliability", "dependability", "punctuality"),
    "decision making": _skill("decision-making", "sound judgment", "sound judgement"),
    "active listening": _skill("listening skills"),
    "resilience": _skill("ability to work under pressure", "working under pressure", "stress tolerance", "resilient"),
    "cross-functional collaboration": _skill("cross functional collaboration", "cross functional teams", "cross-functional", "cross functional"),
    "ownership": _skill("take ownership", "takes ownership", "taking ownership", "accountability"),
}

# Title families used for similar-title matching.
TITLE_FAMILIES: Dict[str, Dict[str, object]] = {
    "software_engineering": {
        "label": "Software Engineering",
        "titles": _skill(
            "software engineer", "software developer", "software development engineer", "full stack developer",
            "full stack engineer", "fullstack developer", "fullstack engineer", "backend developer",
            "backend engineer", "back end developer", "back end engineer", "frontend developer",
            "frontend engineer", "front end developer", "front end engineer", "web developer",
            "web engineer", "application developer", "application engineer", "programmer", "sde", "swe",
            "systems engineer", "platform developer", "python developer", "java developer",
            "javascript developer", "react developer", "mobile developer", "mobile engineer",
        ),
    },
    "data": {
        "label": "Data & Analytics",
        "titles": _skill(
            "data analyst", "data scientist", "data engineer", "analytics engineer", "business intelligence analyst",
            "bi analyst", "business intelligence developer", "machine learning engineer", "ml engineer",
            "data architect", "statistician", "data analytics specialist", "reporting analyst",
        ),
    },
    "product": {
        "label": "Product",
        "titles": _skill(
            "product manager", "product owner", "product analyst", "associate product manager",
            "technical product manager", "head of product", "product lead", "product management",
        ),
    },
    "design": {
        "label": "Design",
        "titles": _skill(
            "product designer", "ux designer", "ui designer", "ui ux designer", "ux ui designer",
            "interaction designer", "visual designer", "graphic designer", "design lead",
            "user experience designer", "designer",
        ),
    },
    "devops_cloud": {
        "label": "DevOps, Cloud & Infrastructure",
        "titles": _skill(
            "devops engineer", "site reliability engineer", "sre", "platform engineer",
            "infrastructure engineer", "cloud engineer", "systems administrator", "system administrator",
            "sysadmin", "network engineer", "security engineer", "cybersecurity analyst", "cyber security analyst",
            "cloud architect", "solutions architect", "database administrator", "dba",
        ),
    },
    "qa": {
        "label": "Quality Assurance",
        "titles": _skill(
            "qa engineer", "quality assurance engineer", "test engineer", "qa analyst", "quality assurance analyst",
            "software tester", "automation engineer", "sdet", "qa tester", "test analyst",
        ),
    },
    "project_program": {
        "label": "Project & Program Management",
        "titles": _skill(
            "project manager", "program manager", "project coordinator", "scrum master", "delivery manager",
            "project lead", "pmo analyst", "program coordinator", "project management officer",
        ),
    },
    "marketing_communications": {
        "label": "Marketing & Communications",
        "titles": _skill(
            "marketing manager", "marketing specialist", "digital marketing specialist", "marketing coordinator",
            "growth marketer", "growth manager", "seo specialist", "seo manager", "content writer",
            "content strategist", "content manager", "social media manager", "social media specialist",
            "brand manager", "communications specialist", "communications manager", "public relations officer",
            "marketing officer", "digital marketing officer",
        ),
    },
    "sales_customer": {
        "label": "Sales & Customer Success",
        "titles": _skill(
            "sales representative", "sales executive", "sales officer", "account executive", "account manager",
            "business development manager", "business development officer", "sales manager",
            "customer success manager", "customer success specialist", "customer support specialist",
            "customer service representative", "customer support officer", "customer experience specialist",
        ),
    },
    "finance": {
        "label": "Finance & Accounting",
        "titles": _skill(
            "accountant", "financial analyst", "finance manager", "finance officer", "auditor",
            "bookkeeper", "financial controller", "controller", "treasury analyst", "accounts assistant",
            "credit analyst", "finance analyst",
        ),
    },
    "hr_people": {
        "label": "Human Resources & People",
        "titles": _skill(
            "human resources manager", "hr manager", "hr officer", "hr coordinator", "hr generalist",
            "talent acquisition specialist", "talent acquisition manager", "recruiter", "people operations specialist",
            "human resources officer", "learning and development officer",
        ),
    },
    "operations_business": {
        "label": "Operations & Business",
        "titles": _skill(
            "operations manager", "operations coordinator", "operations officer", "operations analyst",
            "supply chain manager", "logistics coordinator", "logistics officer", "procurement officer",
            "procurement manager", "business analyst", "business operations manager", "administrative officer",
            "office manager", "program officer", "monitoring and evaluation officer",
        ),
    },
    "education": {
        "label": "Education",
        "titles": _skill("teacher", "lecturer", "tutor", "instructor", "trainer", "professor", "teaching assistant", "education officer"),
    },
    "health": {
        "label": "Health",
        "titles": _skill("nurse", "registered nurse", "doctor", "physician", "pharmacist", "clinical officer", "lab technician", "public health specialist"),
    },
}

SENIORITY_WORDS = {
    "intern": 0, "internship": 0, "trainee": 0, "graduate": 1, "entry": 1, "junior": 1, "jr": 1,
    "associate": 1, "assistant": 1, "mid": 2, "intermediate": 2, "senior": 3, "sr": 3,
    "lead": 4, "principal": 4, "staff": 4, "specialist": 2, "expert": 4, "head": 5,
    "director": 5, "chief": 5, "vp": 5, "manager": 4, "officer": 2, "coordinator": 1,
}

DEGREE_LEVELS = {
    0: "High school / no degree",
    1: "Associate / diploma / A-level",
    2: "Bachelor's degree",
    3: "Master's degree",
    4: "Doctorate (PhD)",
}

_DEGREE_PATTERNS: List[Tuple[int, object]] = [
    (4, r"\b(?:ph\.?\s?d\.?|doctorate|doctoral degree|doctor of philosophy|dphil|edd|ed\.d|dba|md\b.{0,20}doctor)\b"),
    (3, r"\b(?:master'?s?(?:\s+degree)?|masters\s+degree|m\.?\s?sc\.?|msc|m\.?\s?eng\.?|meng|m\.?\s?a\.?(?=\s|,|$)|mba|m\.?b\.?a\.?|m\.?\s?phil|mphil|postgraduate degree|post graduate degree)\b"),
    (2, r"\b(?:bachelor'?s?(?:\s+degree)?|bachelors\s+degree|b\.?\s?sc\.?|bsc|b\.?\s?eng\.?|beng|b\.?\s?a\.?(?=\s|,|$)|b\.?b\.?a\.?|bba|b\.?\s?com\.?|bcom|undergraduate degree|university degree|first degree|b\.?tech|btech|b\.?e\.?(?=\s|,|$))\b"),
    (1, r"\b(?:associate'?s?\s+degree|associate degree|diploma|advanced diploma|a-level|a level|high school diploma|secondary school|hnd|ordinary national diploma|foundation degree)\b"),
]

# Words that look like a degree but need context.
DEGREE_REQUIREMENT_CONTEXT = (
    "degree", "bachelor", "master", "phd", "ph.d", "mba", "diploma", "bsc", "msc",
    "education", "qualification", "academic", "graduated", "university",
)

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "while", "as", "of", "to", "in", "on",
    "at", "by", "for", "with", "from", "into", "onto", "over", "under", "about", "above", "below", "between",
    "through", "during", "before", "after", "since", "until", "upon", "per", "via", "against", "among", "within",
    "without", "across", "behind", "beyond", "plus", "except", "up", "down", "out", "off", "is", "are", "was",
    "were", "be", "been", "being", "am", "do", "does", "did", "doing", "done", "have", "has", "had", "having",
    "will", "would", "shall", "should", "can", "could", "may", "might", "must", "ought", "this", "that", "these",
    "those", "it", "its", "it's", "we", "our", "ours", "us", "you", "your", "yours", "they", "them", "their",
    "theirs", "he", "she", "him", "her", "his", "hers", "i", "me", "my", "mine", "who", "whom", "whose", "which",
    "what", "whatever", "whoever", "where", "whenever", "why", "how", "all", "any", "both", "each", "few", "more",
    "most", "other", "others", "some", "such", "no", "nor", "not", "only", "own", "same", "so", "than", "too",
    "very", "just", "also", "even", "still", "yet", "ever", "never", "always", "often", "sometimes", "now",
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "first", "second", "third",
    "etc", "eg", "ie", "e.g", "i.e", "vs", "versus", "including", "include", "includes", "included", "etc.",
    # Job-description boilerplate (not useful as "other keywords")
    "job", "jobs", "role", "roles", "position", "positions", "candidate", "candidates", "applicant", "applicants",
    "experience", "experienced", "year", "years", "work", "working", "worked", "works", "team", "teams", "company",
    "companies", "organization", "organisation", "organizations", "employer", "employment", "employee", "employees",
    "responsibility", "responsibilities", "requirement", "requirements", "qualification", "qualifications",
    "skill", "skills", "ability", "abilities", "knowledge", "understanding", "strong", "excellent", "great", "good",
    "best", "high", "highly", "well", "new", "using", "use", "used", "utilize", "utilizing", "apply", "application",
    "applications", "please", "submit", "send", "contact", "email", "office", "location", "remote", "hybrid",
    "onsite", "full", "part", "time", "contract", "permanent", "salary", "benefits", "benefit", "offer", "offers",
    "equal", "opportunity", "opportunities", "diversity", "inclusive", "inclusion", "deadline", "closing", "date",
    "start", "join", "joining", "looking", "seeking", "ideal", "successful", "proven", "demonstrated", "solid",
    "relevant", "related", "field", "degree", "bachelor", "master", "phd", "mba", "diploma", "education",
    "minimum", "least", "preferred", "required", "must", "need", "needs", "needed", "want", "wants", "like",
    "including", "support", "supporting", "ensure", "ensuring", "help", "helping", "make", "making", "take",
    "taking", "provide", "providing", "develop", "developing", "development", "manage", "managing", "management",
    "build", "building", "create", "creating", "design", "designing", "implement", "implementing", "maintain",
    "maintaining", "lead", "leading", "drive", "driving", "deliver", "delivering", "delivery", "collaborate",
    "collaborating", "coordinate", "coordinating", "plan", "planning", "execute", "executing", "monitor",
    "monitoring", "report", "reporting", "review", "reviewing", "improve", "improving", "identify", "identifying",
    "conduct", "conducting", "perform", "performing", "assist", "assisting", "participate", "participating",
    "contribute", "contributing", "communicate", "communicating", "present", "presenting", "prepare", "preparing",
    "track", "tracking", "document", "documenting", "documentation", "process", "processes", "system", "systems",
    "solution", "solutions", "business", "customer", "customers", "client", "clients", "product", "products",
    "service", "services", "project", "projects", "task", "tasks", "issue", "issues", "problem", "problems",
    "result", "results", "goal", "goals", "objective", "objectives", "quality", "performance", "growth", "value",
    "impact", "data", "information", "report", "reports", "tool", "tools", "technology", "technologies",
    "platform", "platforms", "software", "hardware", "application", "applications", "user", "users", "end",
    "based", "across", "within", "plus", "benefits", "insurance", "leave", "holiday", "vacation", "bonus",
    "compensation", "package", "missions", "mission", "vision", "values", "culture", "environment", "hybrid",
    "flexible", "schedule", "hours", "monday", "friday", "week", "month", "months", "day", "days",
    "responsible", "duties", "duty", "overview", "summary", "description", "about", "who", "what", "where",
    "key", "main", "core", "additional", "other", "various", "multiple", "several", "well-established",
}

OTHER_KEYWORD_HINTS = (
    "stakeholders", "deadlines", "compliance", "regulatory", "audit", "governance", "documentation",
    "reporting", "forecasts", "forecasting", "budget", "budgets", "kpis", "kpi", "okrs", "sla", "slas",
    "onboarding", "retention", "acquisition", "conversion", "campaigns", "pipeline", "revenue", "renewals",
    "escalations", "roadmap", "roadmaps", "backlog", "sprints", "sprint", "cross-functional", "stakeholder",
    "vendor", "vendors", "partners", "partnerships", "client-facing", "client facing", "customer-facing",
    "b2b", "b2c", "saas", "fintech", "e-commerce", "ecommerce", "edtech", "healthtech", "agritech",
    "startup", "enterprise", "multicultural", "bilingual", "multilingual", "shift", "fieldwork",
    "field work", "compliance", "safety", "sustainability", "risk", "risks", "financial", "operational",
    "strategic", "strategy", "initiatives", "stakeholder management", "change", "transformation",
    "digital", "innovation", "operational excellence", "continuous improvement", "delivery", "scalability",
    "scalable", "reliability", "security", "privacy", "ethics", "confidentiality", "scheduling",
    "expense", "expenses", "invoicing", "reconciliation", "grants", "donors", "donor", "ngo", "humanitarian",
    "community", "field", "monitoring", "evaluation", "partnership", "fundraising", "proposal", "proposals",
)

FILLER_PHRASES = (
    "responsible for", "team player", "hard worker", "think outside the box", "go-to person", "go to person",
    "self-starter", "self starter", "detail-oriented", "detail oriented", "results-driven", "results driven",
    "proven track record", "dynamic professional", "seasoned professional", "synergy", "hit the ground running",
    "wear many hats", "works well under pressure", "people person", "jack of all trades",
)

NEGATIVE_PHRASES = (
    "responsible for", "duties included", "assisted with", "helped with", "worked on", "in charge of",
    "familiar with", "exposure to", "participated in",
)

WEAK_VERBS = {"assisted", "helped", "worked", "participated", "supported", "handled", "responsible", "involved", "contributed"}

ACTION_VERBS = {
    "achieved", "accelerated", "administered", "advised", "analyzed", "analysed", "architected", "audited",
    "automated", "built", "coached", "collaborated", "conducted", "consolidated", "coordinated", "created",
    "cut", "decreased", "defined", "delivered", "deployed", "designed", "developed", "diagnosed", "directed",
    "doubled", "drove", "eliminated", "established", "evaluated", "executed", "expanded", "facilitated",
    "forecasted", "generated", "grew", "guided", "identified", "implemented", "improved", "increased",
    "influenced", "initiated", "integrated", "introduced", "launched", "led", "managed", "mentored", "migrated",
    "monitored", "negotiated", "optimized", "optimised", "orchestrated", "organized", "organised", "oversaw",
    "owned", "partnered", "planned", "prioritized", "produced", "programmed", "raised", "reconciled", "reduced",
    "redesigned", "refactored", "resolved", "restructured", "revamped", "saved", "scaled", "secured", "shipped",
    "simplified", "solved", "spearheaded", "standardized", "streamlined", "strengthened", "supervised", "tested",
    "trained", "transformed", "tripled", "unified", "upgraded", "validated", "wrote",
}

GENERIC_VERB_STEMS = {
    "assist", "help", "work", "handle", "support", "participate", "contribute", "involve", "responsible", "ensure",
    "provide", "perform", "conduct", "coordinate", "manage", "develop", "maintain", "create", "build", "design",
    "implement", "deliver", "lead", "drive", "monitor", "report", "review", "improve", "identify", "prepare",
    "communicate", "collaborate", "plan", "execute", "analyze", "analyse", "evaluate", "track", "document",
}


def _build_index(groups: Dict[str, List[str]]) -> Dict[str, str]:
    index: Dict[str, str] = {}
    for canonical, aliases in groups.items():
        index[normalize_phrase(canonical)] = canonical
        for alias in aliases:
            index.setdefault(normalize_phrase(alias), canonical)
    return {key: value for key, value in index.items() if key}


HARD_SKILL_INDEX = _build_index(HARD_SKILLS)
SOFT_SKILL_INDEX = _build_index(SOFT_SKILLS)


def canonical_variants(groups: Dict[str, List[str]], canonical: str) -> List[str]:
    variants = [normalize_phrase(canonical)]
    for alias in groups.get(canonical, []):
        normalized = normalize_phrase(alias)
        if normalized and normalized not in variants:
            variants.append(normalized)
    return variants


def detect_degree_level(text: str) -> Tuple[Optional[int], Optional[str]]:
    """Return the highest degree level mentioned in text, with evidence."""
    import re

    lowered = (text or "").lower()
    best: Optional[int] = None
    evidence: Optional[str] = None
    for level, pattern in _DEGREE_PATTERNS:
        for match in re.finditer(pattern, lowered, re.I):
            # Avoid matching "MA" or "MS" inside arbitrary words because of \b; keep context safety.
            value = match.group(0).strip()
            if level == 3 and value in {"ma", "m.a", "ms", "m.s"}:
                continue
            if best is None or level > best:
                best = level
                evidence = value
    return best, evidence


def detect_required_degree(text: str) -> dict:
    """Detect whether the job text requests a degree and at which level."""
    import re

    lowered = (text or "").lower()
    if not lowered.strip():
        return {"applicable": False, "required_level": None, "label": None, "evidence": None, "preferred_only": False}
    lines = re.split(r"[\n.;•]", lowered)
    candidates = []
    for line in lines:
        if not any(ctx in line for ctx in DEGREE_REQUIREMENT_CONTEXT):
            continue
        level, evidence = detect_degree_level(line)
        if level is not None:
            candidates.append((level, evidence, "preferred" in line, line.strip()))
    if not candidates:
        # Explicit "no degree required" or "degree not required"
        if re.search(r"\b(no degree|degree not required|without a degree|not require[d]? a degree)\b", lowered):
            return {"applicable": False, "required_level": None, "label": None, "evidence": "No degree required", "preferred_only": False}
        return {"applicable": False, "required_level": None, "label": None, "evidence": None, "preferred_only": False}
    candidates.sort(key=lambda item: item[0], reverse=True)
    level, evidence, preferred_only, line = candidates[0]
    field_match = re.search(r"(?:degree|bachelor'?s?|master'?s?|diploma)\s+(?:in|of)\s+([a-z][a-z\s&/]{2,40})", line)
    return {
        "applicable": True,
        "required_level": level,
        "label": DEGREE_LEVELS.get(level),
        "evidence": evidence,
        "field": field_match.group(1).strip() if field_match else None,
        "preferred_only": bool(preferred_only),
    }


def title_family_for(title: str) -> Optional[str]:
    """Return the title family whose phrase best matches the title."""
    import re

    from .text import normalize_phrase

    norm = normalize_phrase(title)
    if not norm:
        return None
    best_family = None
    best_len = 0
    for family, definition in TITLE_FAMILIES.items():
        for family_title in definition["titles"]:  # type: ignore[index]
            needle = normalize_phrase(family_title)
            if not needle:
                continue
            if re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", norm):
                if len(needle) > best_len:
                    best_len = len(needle)
                    best_family = family
    return best_family
