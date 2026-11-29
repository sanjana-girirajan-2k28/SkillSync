"""SkillSync - AI career guidance & job matching.  Run: uvicorn main:app --reload"""
import json
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

import assessment as assess
import auth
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
    if "password_hash" not in {column["name"] for column in inspect(engine).get_columns("accounts")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE accounts ADD COLUMN password_hash VARCHAR(255)"))
    if "user_id" not in {column["name"] for column in inspect(engine).get_columns("candidates")}:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE candidates ADD COLUMN user_id INTEGER REFERENCES accounts(id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_candidates_user_id ON candidates (user_id)"))
    if auth.any_oauth_setting() and not auth.configured():
        raise RuntimeError("Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and SESSION_SECRET together to enable login.")
    db = SessionLocal()
    try:
        if db.query(models.Job).count() == 0:
            for j in json.loads((BASE / "jobs.json").read_text(encoding="utf-8")):
                db.add(models.Job(**j))
            db.commit()
    finally:
        db.close()


def _candidate(db: Session, cid: int, user: Optional[models.Account] = None) -> models.Candidate:
    c = db.get(models.Candidate, cid)
    if not c:
        raise HTTPException(404, f"Candidate {cid} not found. Upload a resume first.")
    if auth.authentication_enabled() and (user is None or c.user_id != user.id):
        raise HTTPException(404, f"Candidate {cid} not found. Upload a resume first.")
    return c


def get_authenticated_account(request: Request, db: Session = Depends(get_db)) -> Optional[models.Account]:
    user = auth.current_account(request, db)
    if auth.authentication_enabled() and user is None:
        raise HTTPException(401, "Sign in to continue.")
    return user


def _assessments(db: Session, candidate_id: int):
    results = db.query(models.AssessmentResult).filter_by(candidate_id=candidate_id).order_by(
        models.AssessmentResult.created_at.desc(), models.AssessmentResult.id.desc()).all()
    latest = {}
    for result in results:
        latest.setdefault(result.skill, result)
    return [{"skill": a.skill, "correct": a.correct, "total": a.total, "score": a.score} for a in latest.values()]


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


@app.get("/auth/status")
def auth_status():
    return {"enabled": auth.authentication_enabled(), "google_enabled": auth.configured()}


@app.post("/auth/register")
def auth_register(req: schemas.RegisterRequest, request: Request, db: Session = Depends(get_db)):
    account = auth.create_password_account(db, req.name, req.email, req.password)
    response = JSONResponse({"authenticated": True})
    auth.set_session_cookie(response, request, account.id)
    return response


@app.post("/auth/login")
def password_login(req: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    account = auth.authenticate_password(db, req.email, req.password)
    if account is None:
        raise HTTPException(401, "Email or password is incorrect.")
    response = JSONResponse({"authenticated": True})
    auth.set_session_cookie(response, request, account.id)
    return response


@app.get("/auth/login", include_in_schema=False)
def auth_login(request: Request):
    return auth.login_redirect(request)


@app.get("/auth/callback", name="google_callback", include_in_schema=False)
def auth_callback(request: Request, code: Optional[str] = None, state: Optional[str] = None,
                  error: Optional[str] = None, db: Session = Depends(get_db)):
    if error:
        raise HTTPException(400, "Google sign-in was cancelled or denied.")
    if not code or not state:
        raise HTTPException(400, "Google sign-in response was incomplete.")
    return auth.google_callback(request, db, code, state)


@app.post("/auth/logout")
def auth_logout(request: Request):
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(auth.SESSION_COOKIE, path="/", httponly=True, secure=auth.cookie_secure(request),
                           samesite="lax")
    response.delete_cookie(auth.STATE_COOKIE, path="/", httponly=True, secure=auth.cookie_secure(request),
                           samesite="lax")
    return response


@app.get("/auth/me")
def auth_me(request: Request, db: Session = Depends(get_db)):
    user = auth.current_account(request, db)
    if user is None:
        return {"enabled": auth.authentication_enabled(), "google_enabled": auth.configured(),
                "authenticated": False}
    candidates = db.query(models.Candidate).filter_by(user_id=user.id).order_by(
        models.Candidate.created_at.desc()).all()
    candidate_ids = [candidate.id for candidate in candidates]
    history = []
    if candidate_ids:
        results = db.query(models.AssessmentResult).filter(
            models.AssessmentResult.candidate_id.in_(candidate_ids)
        ).order_by(models.AssessmentResult.created_at.desc(), models.AssessmentResult.id.desc()).limit(100).all()
        history = [{"candidate_id": result.candidate_id, "skill": result.skill, "score": result.score,
                    "level": result.level, "correct": result.correct, "total": result.total,
                    "created_at": result.created_at.isoformat()} for result in results]
    return {
        "enabled": auth.authentication_enabled(), "google_enabled": auth.configured(), "authenticated": True,
        "user": {"name": user.name, "email": user.email, "picture": user.picture},
        "candidates": [{"candidate_id": c.id, "filename": c.filename, "name": c.name, "email": c.email,
                        "phone": c.phone, "education": c.education, "experience": c.experience,
                        "projects": c.projects, "certifications": c.certifications, "skills": c.skills,
                        "created_at": c.created_at.isoformat()} for c in candidates],
        "assessment_history": history,
    }


@app.post("/upload-resume", response_model=schemas.UploadResponse)
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db),
                        user: Optional[models.Account] = Depends(get_authenticated_account)):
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
                         skills=[], entities={}, user_id=user.id if user else None)
    db.add(c)
    db.commit()
    db.refresh(c)
    return schemas.UploadResponse(candidate_id=c.id, filename=filename, name=c.name, email=c.email,
                                  education=c.education, experience=c.experience, projects=c.projects,
                                  certifications=c.certifications, summary=p["summary"],
                                  text_preview=text[:600])


@app.post("/extract-skills")
def extract_skills(req: schemas.ExtractRequest, db: Session = Depends(get_db),
                   user: Optional[models.Account] = Depends(get_authenticated_account)):
    c = _candidate(db, req.candidate_id, user)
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
def assessment_skills(candidate_id: int, db: Session = Depends(get_db),
                      user: Optional[models.Account] = Depends(get_authenticated_account)):
    """The candidate's skills, whether each can be tested, and any previous result."""
    c = _candidate(db, candidate_id, user)
    done = {}
    for result in db.query(models.AssessmentResult).filter_by(candidate_id=c.id).order_by(
            models.AssessmentResult.created_at.desc(), models.AssessmentResult.id.desc()).all():
        done.setdefault(result.skill, result)
    return {"skills": [{"name": s["name"], "testable": assess.is_testable(db, s["name"]),
                        "score": done[s["name"]].score if s["name"] in done else None,
                        "level": done[s["name"]].level if s["name"] in done else None,
                        "confidence": done[s["name"]].confidence if s["name"] in done else None}
                       for s in c.skills]}


@app.post("/assessment")
def start_assessment(req: schemas.StartAssessment, db: Session = Depends(get_db),
                     user: Optional[models.Account] = Depends(get_authenticated_account)):
    """Start an adaptive test for one skill. Returns the first question."""
    _candidate(db, req.candidate_id, user)
    if req.skill not in skill_extractor.ALL_SKILLS:
        raise HTTPException(400, f"Unknown skill: {req.skill}")
    try:
        return assess.start_session(db, req.candidate_id, req.skill)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/assessment/answer")
def answer_question(req: schemas.AnswerRequest, db: Session = Depends(get_db),
                    user: Optional[models.Account] = Depends(get_authenticated_account)):
    """Submit one answer. Returns feedback and either the next question or the final result."""
    try:
        session = assess.SESSIONS.get(req.session_id)
        if session is not None:
            _candidate(db, session["candidate_id"], user)
        return assess.submit_answer(db, req.session_id, req.question_id, req.answer)
    except KeyError as exc:
        raise HTTPException(404, exc.args[0])
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/match-jobs")
def match_jobs(candidate_id: int, db: Session = Depends(get_db),
               user: Optional[models.Account] = Depends(get_authenticated_account)):
    c = _candidate(db, candidate_id, user)
    if not c.skills:
        raise HTTPException(400, "No skills found yet. Call POST /extract-skills first.")
    return {"candidate_id": c.id, "matches": matcher.match_jobs(c, db.query(models.Job).all(), top_k=5)}


@app.get("/skill-gaps")
def skill_gaps(candidate_id: int, job_id: Optional[int] = Query(None), db: Session = Depends(get_db),
               user: Optional[models.Account] = Depends(get_authenticated_account)):
    c = _candidate(db, candidate_id, user)
    job = _pick_job(db, c, job_id)
    return gap_analyzer.analyze_gap(job, [s["name"] for s in c.skills], _assessments(db, c.id))


@app.get("/career-report")
def career_report(candidate_id: int, job_id: Optional[int] = Query(None), db: Session = Depends(get_db),
                  user: Optional[models.Account] = Depends(get_authenticated_account)):
    c = _candidate(db, candidate_id, user)
    job = _pick_job(db, c, job_id)
    assessments = _assessments(db, c.id)
    gap = gap_analyzer.analyze_gap(job, [s["name"] for s in c.skills], assessments)
    cand = {"skills": [s["name"] for s in c.skills], "education": c.education, "experience": c.experience,
            "projects": c.projects, "assessments": assessments}
    jd = {"title": job.title, "company": job.company, "domain": job.domain, "required_skills": job.required_skills}
    return {"candidate_id": c.id, "job": jd, "gap": {k: gap[k] for k in ("readiness_score", "missing_skills", "weak_skills")},
            "report": recommendation_engine.generate_report(cand, jd, gap)}


@app.get("/jobs")
def list_jobs(domain: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(models.Job)
    if domain:
        q = q.filter(models.Job.domain == domain)
    return [{"id": j.id, "title": j.title, "company": j.company, "domain": j.domain} for j in q.all()]
