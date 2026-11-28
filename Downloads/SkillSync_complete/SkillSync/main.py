"""SkillSync - AI career guidance & job matching.  Run: uvicorn main:app --reload"""
import json
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

import assessment as assess
import gap_analyzer
import matcher
import models
import recommendation_engine
import resume_parser
import schemas
import skill_extractor
from database import Base, SessionLocal, engine, get_db

BASE = Path(__file__).parent
FRONTEND = next((p for p in (BASE / "index.html", BASE.parent / "frontend" / "index.html") if p.exists()), BASE / "index.html")
MAX_UPLOAD = 5 * 1024 * 1024

app = FastAPI(title="SkillSync", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(models.Job).count() == 0:
            for j in json.loads((BASE / "jobs.json").read_text(encoding="utf-8")):
                db.add(models.Job(**j))
            db.commit()
    finally:
        db.close()


def _candidate(db: Session, cid: int) -> models.Candidate:
    c = db.get(models.Candidate, cid)
    if not c:
        raise HTTPException(404, f"Candidate {cid} not found. Upload a resume first.")
    return c


def _assessments(c: models.Candidate):
    return [{"skill": a.skill, "correct": a.correct, "total": a.total, "score": a.score} for a in c.assessments]


def _pick_job(db: Session, c: models.Candidate, job_id: Optional[int]) -> models.Job:
    if job_id:
        job = db.get(models.Job, job_id)
        if not job:
            raise HTTPException(404, f"Job {job_id} not found")
        return job
    if not c.skills:
        raise HTTPException(400, "No skills found yet. Call POST /extract-skills first.")
    top = matcher.match_jobs(c, db.query(models.Job).all(), top_k=1)[0]
    return db.get(models.Job, top["job_id"])


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND)


@app.post("/upload-resume", response_model=schemas.UploadResponse)
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = file.filename
    if not filename:
        raise HTTPException(400, "A resume filename is required.")
    if not filename.lower().endswith((".pdf", ".docx")):
        raise HTTPException(400, "Only PDF and DOCX files are supported.")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File is larger than 5 MB.")
    try:
        text = resume_parser.extract_text(filename, data)
    except Exception as exc:
        raise HTTPException(422, f"Could not read the file: {exc}")
    if len(text.strip()) < 30:
        raise HTTPException(422, "No text found. Scanned PDFs need OCR first.")
    p = resume_parser.parse_resume(text)
    c = models.Candidate(filename=filename, name=p["name"], email=p["email"], phone=p["phone"],
                         raw_text=text, education=p["education"], experience=p["experience"],
                         projects=p["projects"], certifications=p["certifications"],
                         skills=[], entities={})
    db.add(c)
    db.commit()
    db.refresh(c)
    return schemas.UploadResponse(candidate_id=c.id, filename=filename, name=c.name, email=c.email,
                                  education=c.education, experience=c.experience, projects=c.projects,
                                  certifications=c.certifications, text_preview=text[:600])


@app.post("/extract-skills")
def extract_skills(req: schemas.ExtractRequest, db: Session = Depends(get_db)):
    c = _candidate(db, req.candidate_id)
    parsed = resume_parser.parse_resume(c.raw_text)
    profile = skill_extractor.build_profile(parsed, c.raw_text)
    c.skills, c.entities = profile["skills"], profile["entities"]
    db.commit()
    by_cat = {}
    for s in c.skills:
        by_cat.setdefault(s["category"], []).append(s["name"])
    return {"candidate_id": c.id, "name": c.name, "skills": c.skills, "skills_by_category": by_cat,
            "entities": c.entities}


@app.get("/assessment/skills")
def assessment_skills(candidate_id: int, db: Session = Depends(get_db)):
    """The candidate's skills, whether each can be tested, and any previous result."""
    c = _candidate(db, candidate_id)
    done = {a.skill: a for a in c.assessments}
    return {"skills": [{"name": s["name"], "testable": assess.is_testable(db, s["name"]),
                        "score": done[s["name"]].score if s["name"] in done else None,
                        "level": done[s["name"]].level if s["name"] in done else None,
                        "confidence": done[s["name"]].confidence if s["name"] in done else None}
                       for s in c.skills]}


@app.post("/assessment")
def start_assessment(req: schemas.StartAssessment, db: Session = Depends(get_db)):
    """Start an adaptive test for one skill. Returns the first question."""
    _candidate(db, req.candidate_id)
    if req.skill not in skill_extractor.ALL_SKILLS:
        raise HTTPException(400, f"Unknown skill: {req.skill}")
    try:
        return assess.start_session(db, req.candidate_id, req.skill)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/assessment/answer")
def answer_question(req: schemas.AnswerRequest, db: Session = Depends(get_db)):
    """Submit one answer. Returns feedback and either the next question or the final result."""
    try:
        return assess.submit_answer(db, req.session_id, req.question_id, req.answer)
    except KeyError as exc:
        raise HTTPException(404, exc.args[0])
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/match-jobs")
def match_jobs(candidate_id: int, db: Session = Depends(get_db)):
    c = _candidate(db, candidate_id)
    if not c.skills:
        raise HTTPException(400, "No skills found yet. Call POST /extract-skills first.")
    return {"candidate_id": c.id, "matches": matcher.match_jobs(c, db.query(models.Job).all(), top_k=5)}


@app.get("/skill-gaps")
def skill_gaps(candidate_id: int, job_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    c = _candidate(db, candidate_id)
    job = _pick_job(db, c, job_id)
    return gap_analyzer.analyze_gap(job, [s["name"] for s in c.skills], _assessments(c))


@app.get("/career-report")
def career_report(candidate_id: int, job_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    c = _candidate(db, candidate_id)
    job = _pick_job(db, c, job_id)
    gap = gap_analyzer.analyze_gap(job, [s["name"] for s in c.skills], _assessments(c))
    cand = {"skills": [s["name"] for s in c.skills], "education": c.education, "experience": c.experience,
            "projects": c.projects, "assessments": _assessments(c)}
    jd = {"title": job.title, "company": job.company, "domain": job.domain, "required_skills": job.required_skills}
    return {"candidate_id": c.id, "job": jd, "gap": {k: gap[k] for k in ("readiness_score", "missing_skills", "weak_skills")},
            "report": recommendation_engine.generate_report(cand, jd, gap)}


@app.get("/jobs")
def list_jobs(domain: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(models.Job)
    if domain:
        q = q.filter(models.Job.domain == domain)
    return [{"id": j.id, "title": j.title, "company": j.company, "domain": j.domain} for j in q.all()]
