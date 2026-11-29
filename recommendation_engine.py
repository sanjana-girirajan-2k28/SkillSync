"""Gemini-powered career report with an offline rule-based fallback."""
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

RESOURCES = {  # tiny knowledge base used by the fallback report
    "Python": ("Python for Everybody", "Build a CLI expense tracker"),
    "SQL": ("Google Data Analytics Certificate", "Analyse a public sales dataset with SQL"),
    "Machine Learning": ("Coursera: Machine Learning Specialization", "Churn prediction model with scikit-learn"),
    "Docker": ("Docker Certified Associate (prep)", "Containerise a FastAPI service"),
    "React": ("Meta Front-End Developer Certificate", "Build a task manager with React hooks"),
    "AWS": ("AWS Certified Cloud Practitioner", "Deploy an app on EC2 or Lambda"),
    "Tableau": ("Tableau Desktop Specialist", "Interactive sales dashboard"),
    "Power BI": ("Microsoft PL-300", "KPI dashboard from CSV data"),
    "Deep Learning": ("DeepLearning.AI Deep Learning Specialization", "Image classifier with PyTorch"),
    "Git": ("GitHub Foundations", "Contribute a pull request to an open-source repo"),
}


def _prompt(candidate: Dict, job: Dict, gap: Dict) -> str:
    return f"""You are a senior career coach. Write a personalised career guidance report.
Return ONLY valid JSON (no markdown) with exactly these keys:
"summary": string (3-4 sentences),
"strengths": [string],
"roadmap": [{{"phase": string, "duration": string, "focus": string, "actions": [string]}}] (3-4 phases, ordered),
"certifications": [{{"name": string, "provider": string, "why": string}}] (3-4),
"projects": [{{"title": string, "description": string, "skills": [string]}}] (3 portfolio projects),
"guidance": string (next steps, interview tips, 1 short paragraph).

CANDIDATE
Skills: {', '.join(candidate['skills'])}
Education: {' | '.join(candidate['education'])[:600]}
Experience: {' | '.join(candidate['experience'])[:800]}
Projects: {' | '.join(candidate['projects'])[:600]}
Verified assessment scores: {json.dumps(candidate['assessments'])}

TARGET ROLE: {job['title']} at {job['company']} ({job['domain']})
Required: {', '.join(job['required_skills'])}
Readiness: {gap['readiness_score']}%
Missing skills: {', '.join(gap['missing_skills']) or 'none'}
Weak skills: {', '.join(gap['weak_skills']) or 'none'}
Prioritise the missing and weak skills."""


def _fallback(candidate: Dict, job: Dict, gap: Dict, note: str) -> Dict:
    focus = (gap["missing_skills"] + gap["weak_skills"])[:6]
    return {
        "summary": (f"You are {gap['readiness_score']}% ready for {job['title']}. "
                    f"Your strongest assets are {', '.join(gap['strong_skills'][:4]) or 'your learning drive'}. "
                    f"Closing the gaps in {', '.join(focus[:3]) or 'a few preferred skills'} is the fastest route to this role."),
        "strengths": gap["strong_skills"][:6],
        "roadmap": [
            {"phase": "Phase 1 - Foundations", "duration": "Weeks 1-3", "focus": ", ".join(focus[:2]) or "Revision",
             "actions": [f"Complete a structured course on {s}" for s in focus[:2]] or ["Revise core concepts"]},
            {"phase": "Phase 2 - Build", "duration": "Weeks 4-7", "focus": ", ".join(focus[2:4]) or "Projects",
             "actions": [f"Practise {s} with daily exercises" for s in focus[2:4]] or ["Build a portfolio project"]},
            {"phase": "Phase 3 - Showcase", "duration": "Weeks 8-10", "focus": "Portfolio and interviews",
             "actions": ["Publish projects on GitHub", "Tailor your resume to the role", "Do mock interviews"]},
        ],
        "certifications": [{"name": RESOURCES[s][0], "provider": "Industry", "why": f"Validates {s}"}
                           for s in focus if s in RESOURCES][:4]
                           or [{"name": "Role-specific certification", "provider": "Coursera / Google", "why": "Signals job readiness"}],
        "projects": [{"title": RESOURCES[s][1], "description": f"Hands-on project to prove {s}.", "skills": [s]}
                     for s in focus if s in RESOURCES][:3]
                    or [{"title": f"Capstone for {job['domain']}", "description": "End-to-end portfolio project.", "skills": focus[:3]}],
        "guidance": "Focus first on required skills marked missing, retake the assessments to verify progress, and apply while you build.",
        "source": f"rule-based ({note})",
    }


def gemini_available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


_API = "https://generativelanguage.googleapis.com/v1beta"
_active_model: Optional[str] = None


def _discover_model(key: str) -> str:
    """Ask the API which models this key can use and pick the newest regular Flash model."""
    r = requests.get(f"{_API}/models", params={"key": key, "pageSize": 200}, timeout=20)
    r.raise_for_status()
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    skip = ("image", "tts", "live", "audio", "embedding", "robotics", "computer", "lite", "customtools")
    flash = [n for n in names if "flash" in n and not any(x in n for x in skip)]
    stable = [n for n in flash if "preview" not in n and "exp" not in n]
    pick = sorted(stable or flash or names, reverse=True)
    if not pick:
        raise RuntimeError("No Gemini model with generateContent is available for this key")
    return pick[0]


def gemini_json(prompt: str, temperature: float = 0.6, timeout: int = 60) -> Any:
    """Call Gemini and parse its JSON reply. Raises RuntimeError (never including the API key)."""
    global _active_model
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"}}
    for attempt in (1, 2):
        model = _active_model or GEMINI_MODEL
        try:
            r = requests.post(f"{_API}/models/{model}:generateContent", params={"key": key}, json=body, timeout=timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"Could not reach Gemini ({type(exc).__name__})") from None
        if r.status_code == 404 and attempt == 1:       # model name retired -> find one that works
            try:
                _active_model = _discover_model(key)
                print(f"[gemini] model '{model}' not found; using '{_active_model}'")
                continue
            except Exception as exc:
                raise RuntimeError(f"Model '{model}' not found and discovery failed: {exc}".split("?key=")[0]) from None
        if r.status_code != 200:
            raise RuntimeError(f"Gemini returned HTTP {r.status_code}: {r.text[:200]}")
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
    raise RuntimeError("Gemini returned no usable response")


def generate_report(candidate: Dict, job: Dict, gap: Dict) -> Dict:
    if not gemini_available():
        return _fallback(candidate, job, gap, "GEMINI_API_KEY not set")
    try:
        report = gemini_json(_prompt(candidate, job, gap))
        if not isinstance(report, dict):
            raise RuntimeError("Gemini returned invalid report JSON")
        report["source"] = f"gemini ({GEMINI_MODEL})"
        return report
    except Exception as exc:
        return _fallback(candidate, job, gap, f"Gemini call failed: {exc}"[:150])
