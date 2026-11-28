"""Generates jobs.json (105 sample jobs, 7 domains). Run: python generate_jobs.py"""
import json
import random

random.seed(42)

DOMAINS = {
    "Data Analyst": {
        "titles": ["Data Analyst", "Business Data Analyst", "Product Analyst", "BI Analyst", "Marketing Analyst"],
        "core": ["SQL", "Excel", "Data Visualization", "Statistics", "Python"],
        "extra": ["Tableau", "Power BI", "Pandas", "Data Cleaning", "A/B Testing", "ETL", "Communication", "MySQL", "NumPy"],
        "blurb": "turn raw business data into dashboards, reports and decisions",
    },
    "Data Scientist": {
        "titles": ["Data Scientist", "Applied Data Scientist", "Research Data Scientist", "Decision Scientist", "Junior Data Scientist"],
        "core": ["Python", "Machine Learning", "Statistics", "Pandas", "scikit-learn"],
        "extra": ["SQL", "Feature Engineering", "Data Visualization", "Deep Learning", "NumPy", "Matplotlib", "A/B Testing", "Time Series", "Jupyter", "XGBoost"],
        "blurb": "build predictive models and experiments that drive product and revenue",
    },
    "ML Engineer": {
        "titles": ["Machine Learning Engineer", "ML Engineer", "NLP Engineer", "Computer Vision Engineer", "MLOps Engineer"],
        "core": ["Python", "Machine Learning", "Deep Learning", "PyTorch", "Docker"],
        "extra": ["TensorFlow", "Model Deployment", "MLOps", "AWS", "Kubernetes", "NLP", "Computer Vision", "LLMs", "Git", "CI/CD", "FastAPI", "scikit-learn"],
        "blurb": "train, ship and monitor machine learning models in production",
    },
    "Frontend Developer": {
        "titles": ["Frontend Developer", "React Developer", "UI Engineer", "Web Developer", "Frontend Engineer"],
        "core": ["HTML", "CSS", "JavaScript", "React", "Git"],
        "extra": ["TypeScript", "Tailwind CSS", "Bootstrap", "REST APIs", "Next.js", "Jest", "Angular", "Vue.js", "Agile", "Communication"],
        "blurb": "build fast, accessible and polished user interfaces",
    },
    "Backend Developer": {
        "titles": ["Backend Developer", "Python Backend Engineer", "Java Backend Developer", "API Engineer", "Node.js Developer"],
        "core": ["REST APIs", "SQL", "Git", "Data Structures", "Docker"],
        "extra": ["Python", "Java", "Node.js", "Django", "Flask", "FastAPI", "Spring Boot", "PostgreSQL", "MongoDB", "Redis", "Microservices", "AWS", "Unit Testing", "CI/CD"],
        "blurb": "design reliable APIs, services and data layers",
    },
    "Full Stack Developer": {
        "titles": ["Full Stack Developer", "Full Stack Engineer", "MERN Stack Developer", "Software Developer (Full Stack)", "Web Application Engineer"],
        "core": ["JavaScript", "React", "Node.js", "SQL", "Git"],
        "extra": ["HTML", "CSS", "TypeScript", "MongoDB", "Express.js", "REST APIs", "Docker", "PostgreSQL", "AWS", "Next.js", "Python", "Django", "CI/CD"],
        "blurb": "own features end to end, from database to browser",
    },
    "Software Engineer": {
        "titles": ["Software Engineer", "Software Development Engineer", "Associate Software Engineer", "Platform Engineer", "Application Developer"],
        "core": ["Data Structures", "Algorithms", "OOP", "Git", "Problem Solving"],
        "extra": ["Java", "Python", "C++", "System Design", "SQL", "Linux", "Unit Testing", "Agile", "Microservices", "Docker", "AWS", "CI/CD", "Communication"],
        "blurb": "design, code, test and maintain scalable software systems",
    },
}
LEVELS = [("Junior", "0-2 years"), ("Associate", "1-3 years"), ("", "2-5 years"), ("Senior", "5-8 years"), ("Lead", "8+ years")]
COMPANIES = ["Nimbus Labs", "Orbit Analytics", "BlueFern Technologies", "Quanta Systems", "Zephyr Software", "Kite & Co.",
             "Lumen AI", "Northwind Digital", "Helix Cloud", "Pixelcraft Studio", "Aurora Fintech", "Cobalt Retail Tech",
             "Meridian Health IT", "Vertex Mobility", "Sparrow Commerce"]
LOCATIONS = ["Bengaluru", "Hyderabad", "Pune", "Chennai", "Mumbai", "Delhi NCR", "Remote (India)", "Remote"]

jobs, jid = [], 1
for domain, cfg in DOMAINS.items():
    for i in range(15):
        level, exp = LEVELS[i % len(LEVELS)]
        title = f"{level} {cfg['titles'][i % len(cfg['titles'])]}".strip()
        n_core = random.choice([4, 5, 5])
        required = random.sample(cfg["core"], n_core)
        extras = random.sample(cfg["extra"], random.randint(3, 5))
        required += extras[:2]
        preferred = extras[2:]
        company = COMPANIES[(jid * 7) % len(COMPANIES)]
        desc = (f"{company} is hiring a {title} ({exp} experience) to {cfg['blurb']}. "
                f"You will work with {', '.join(required[:-1])} and {required[-1]}, collaborate with product and engineering teams, "
                f"and deliver measurable results. Nice to have: {', '.join(preferred) if preferred else 'a curious, self-driven mindset'}.")
        jobs.append({"id": jid, "title": title, "company": company, "domain": domain, "level": level or "Mid",
                     "location": LOCATIONS[jid % len(LOCATIONS)], "description": desc,
                     "required_skills": list(dict.fromkeys(required)), "preferred_skills": preferred})
        jid += 1

with open("jobs.json", "w", encoding="utf-8") as f:
    json.dump(jobs, f, indent=2)
print(f"Wrote {len(jobs)} jobs")
