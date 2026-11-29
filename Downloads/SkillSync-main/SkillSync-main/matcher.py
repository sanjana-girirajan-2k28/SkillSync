"""Candidate <-> job matching with all-MiniLM-L6-v2 embeddings + cosine similarity."""
from typing import Dict, List

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

MODEL_NAME = "all-MiniLM-L6-v2"
_model = None
_job_vectors: Dict[int, np.ndarray] = {}
_use_fallback = False
_tfidf = None


def _get_model():
    global _model, _use_fallback
    if _model is None and not _use_fallback:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(MODEL_NAME)
        except Exception as exc:  # offline / model not downloadable
            print(f"[matcher] SentenceTransformer unavailable ({exc}); using TF-IDF fallback")
            _use_fallback = True
    return _model


def job_text(job) -> str:
    return (f"{job.title}. {job.domain}. Required skills: {', '.join(job.required_skills)}. "
            f"Preferred skills: {', '.join(job.preferred_skills)}. {job.description}")


def candidate_text(candidate) -> str:
    skills = ", ".join(s["name"] for s in candidate.skills)
    parts = [f"Skills: {skills}."]
    for label, items in (("Experience", candidate.experience), ("Projects", candidate.projects),
                         ("Education", candidate.education), ("Certifications", candidate.certifications)):
        if items:
            parts.append(f"{label}: {' '.join(items)[:800]}.")
    return " ".join(parts)


def _embed(texts: List[str]) -> np.ndarray:
    model = _get_model()
    if model is not None:
        return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    raise RuntimeError("fallback")


def match_jobs(candidate, jobs, top_k: int = 5) -> List[Dict]:
    cand_text = candidate_text(candidate)
    cand_skills = {s["name"] for s in candidate.skills}
    job_texts = [job_text(j) for j in jobs]

    try:
        missing = [j for j in jobs if j.id not in _job_vectors]
        if missing:
            vecs = _embed([job_text(j) for j in missing])
            for j, v in zip(missing, vecs):
                _job_vectors[j.id] = v
        job_matrix = np.vstack([_job_vectors[j.id] for j in jobs])
        sims = cosine_similarity(_embed([cand_text]), job_matrix)[0]
        engine = MODEL_NAME
    except RuntimeError:
        from sklearn.feature_extraction.text import TfidfVectorizer
        vec = TfidfVectorizer(stop_words="english").fit(job_texts + [cand_text])
        sims = cosine_similarity(vec.transform([cand_text]), vec.transform(job_texts))[0]
        engine = "tfidf-fallback"

    results = []
    for job, sim in zip(jobs, sims):
        req = set(job.required_skills)
        overlap = len(req & cand_skills) / len(req) if req else 0.0
        # Semantic similarity leads; explicit skill overlap breaks ties between similar roles.
        score = 0.7 * float(max(sim, 0)) + 0.3 * overlap
        results.append({
            "job_id": job.id, "title": job.title, "company": job.company, "domain": job.domain,
            "level": job.level, "location": job.location,
            "similarity": round(float(sim) * 100, 1),
            "skill_overlap": round(overlap * 100, 1),
            "match_score": round(score * 100, 1),
            "matched_skills": sorted(req & cand_skills),
            "missing_skills": sorted(req - cand_skills),
            "engine": engine,
        })
    results.sort(key=lambda r: r["match_score"], reverse=True)
    return results[:top_k]
