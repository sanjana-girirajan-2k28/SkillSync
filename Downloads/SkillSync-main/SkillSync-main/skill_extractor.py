"""spaCy-based skill & entity extraction using a curated skill dictionary."""
import re
from typing import Dict, List

# "Canonical|alias|alias" grouped by category.
CATALOG: Dict[str, List[str]] = {
    "Programming": ["Python|py", "Java", "JavaScript|js|es6|ecmascript", "TypeScript|ts", "C++|cpp", "C#|csharp",
                    "Go|golang", "PHP", "Kotlin", "Scala"],
    "Web": ["HTML|html5", "CSS|css3", "React|react.js|reactjs", "Angular|angularjs", "Vue.js|vue|vuejs",
            "Node.js|nodejs", "Express.js|express|expressjs", "Next.js|nextjs", "Tailwind CSS|tailwind",
            "Bootstrap", "REST APIs|rest|restful|rest api|restful apis", "GraphQL", "FastAPI", "Django",
            "Flask", "Spring Boot|springboot"],
    "Data": ["SQL|structured query language", "MySQL", "PostgreSQL|postgres", "MongoDB|mongo", "Redis",
             "Excel|ms excel|microsoft excel", "Tableau", "Power BI|powerbi", "Pandas", "NumPy",
             "Data Visualization|data visualisation|dashboards", "ETL|data pipelines", "Apache Spark|spark|pyspark",
             "Hadoop", "Airflow|apache airflow", "Statistics|statistical analysis|statistical modeling",
             "Data Cleaning|data wrangling|data preprocessing", "A/B Testing|ab testing|hypothesis testing"],
    "Machine Learning": ["Machine Learning|ml", "Deep Learning|dl|neural networks", "NLP|natural language processing",
                         "Computer Vision|cv", "scikit-learn|sklearn|scikit learn", "TensorFlow", "PyTorch",
                         "Keras", "Feature Engineering", "XGBoost", "MLOps", "LLMs|llm|large language models",
                         "Model Deployment|model serving", "Time Series|time series forecasting", "Matplotlib",
                         "Jupyter|jupyter notebook"],
    "DevOps & Cloud": ["Git|version control", "GitHub", "Docker", "Kubernetes|k8s", "AWS|amazon web services",
                       "Azure|microsoft azure", "GCP|google cloud", "CI/CD|cicd|ci cd", "Linux|unix", "Jenkins",
                       "Terraform"],
    "Core CS & Soft Skills": ["Data Structures|dsa", "Algorithms", "OOP|object oriented programming|object-oriented",
                              "System Design", "Microservices", "Agile|scrum", "Unit Testing|pytest|junit|unittest",
                              "Jest", "Communication", "Problem Solving|problem-solving", "Leadership"],
}
# Short/common-word aliases are only trusted inside a dedicated "Skills" section.
AMBIGUOUS = {"go", "py", "ts", "cv", "dl", "ml", "rest", "express", "spark", "vue", "mongo", "jest", "excel"}

SKILL_INDEX: Dict[str, str] = {}      # canonical -> category
ALIAS_TO_CANON: Dict[str, str] = {}   # lowercase alias -> canonical
for _cat, _entries in CATALOG.items():
    for _e in _entries:
        _canon, *_aliases = _e.split("|")
        SKILL_INDEX[_canon] = _cat
        ALIAS_TO_CANON[_canon.lower()] = _canon
        for _a in _aliases:
            ALIAS_TO_CANON[_a.lower()] = _canon

ALL_SKILLS = sorted(SKILL_INDEX)
_SYMBOLIC = re.compile(r"[+#./]")
_nlp = None
_matcher = None       # unambiguous aliases, run over the whole resume
_strict_matcher = None  # ambiguous aliases, run over the Skills section only


def _load():
    global _nlp, _matcher, _strict_matcher
    if _nlp is not None:
        return
    try:
        import spacy
        from spacy.matcher import PhraseMatcher
        _nlp = spacy.load("en_core_web_sm")
    except OSError:
        _nlp = spacy.blank("en")
    except Exception as exc:
        # Some Windows Application Control policies block spaCy's native DLLs.
        print(f"[skills] spaCy unavailable ({type(exc).__name__}); using regex fallback")
        _nlp = None
        _matcher = None
        _strict_matcher = None
        return
    _matcher = PhraseMatcher(_nlp.vocab, attr="LOWER")
    _strict_matcher = PhraseMatcher(_nlp.vocab, attr="LOWER")
    for alias in ALIAS_TO_CANON:
        if _SYMBOLIC.search(alias):
            continue  # handled by regex below
        (_strict_matcher if alias in AMBIGUOUS else _matcher).add(alias, [_nlp.make_doc(alias)])


def extract_skills(text: str, skills_section: str = "") -> List[Dict[str, str]]:
    _load()
    found = set()
    if _nlp is not None:
        doc = _nlp(text[:200000])
        for match_id, _s, _e in _matcher(doc):
            found.add(ALIAS_TO_CANON[_nlp.vocab.strings[match_id]])
        if skills_section:
            for match_id, _s, _e in _strict_matcher(_nlp(skills_section[:20000])):
                found.add(ALIAS_TO_CANON[_nlp.vocab.strings[match_id]])
    else:
        low = text.lower()
        skills_low = skills_section.lower()
        for alias, canon in ALIAS_TO_CANON.items():
            if _SYMBOLIC.search(alias):
                continue
            source = skills_low if alias in AMBIGUOUS else low
            if re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", source):
                found.add(canon)
    low = text.lower()
    for alias, canon in ALIAS_TO_CANON.items():   # symbol-containing skills: C++, C#, Node.js, CI/CD ...
        if _SYMBOLIC.search(alias) and re.search(rf"(?<![\w+#]){re.escape(alias)}(?![\w+#])", low):
            found.add(canon)
    return [{"name": s, "category": SKILL_INDEX[s]} for s in sorted(found)]


def extract_entities(text: str) -> Dict[str, List[str]]:
    _load()
    if _nlp is None or not _nlp.has_pipe("ner"):
        return {}
    doc = _nlp(text[:100000])
    out: Dict[str, List[str]] = {}
    for ent in doc.ents:
        if ent.label_ in {"ORG", "GPE", "DATE", "PERSON"}:
            out.setdefault(ent.label_, [])
            if ent.text not in out[ent.label_] and len(out[ent.label_]) < 15:
                out[ent.label_].append(ent.text.strip())
    return out


def build_profile(parsed: Dict, text: str) -> Dict:
    """Structured candidate profile: skills from the whole resume + entities."""
    skills = extract_skills(text, parsed.get("skills_section", ""))
    return {"skills": skills, "entities": extract_entities(text)}
