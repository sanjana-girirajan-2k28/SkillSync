"""Skill gap analysis: candidate proficiency vs. role requirements."""
from typing import Dict, List

CLAIMED_PROFICIENCY = 0.7    # skill listed on the resume but not yet assessed
WEAK_BELOW = 0.6
WEIGHTS = {"required": 1.0, "preferred": 0.5}


def proficiency_map(candidate_skills: List[str], assessments: List[Dict]) -> Dict[str, float]:
    prof = {s: CLAIMED_PROFICIENCY for s in candidate_skills}
    for a in assessments:                       # a verified quiz score overrides a resume claim
        prof[a["skill"]] = a["score"] / 100.0
    return prof


def analyze_gap(job, candidate_skills: List[str], assessments: List[Dict]) -> Dict:
    prof = proficiency_map(candidate_skills, assessments)
    rows, total_w, total_gap = [], 0.0, 0.0
    for kind, skills in (("required", job.required_skills), ("preferred", job.preferred_skills)):
        for skill in skills:
            p = prof.get(skill, 0.0)
            w = WEIGHTS[kind]
            gap = round((1 - p) * w, 3)           # 0 = no gap, 1 = critical gap
            total_w += w
            total_gap += gap
            status = "missing" if p == 0 else "weak" if p < WEAK_BELOW else "strong"
            rows.append({"skill": skill, "type": kind, "proficiency": round(p * 100),
                         "gap_score": round(gap * 100 / w), "status": status,
                         "verified": any(a["skill"] == skill for a in assessments)})
    rows.sort(key=lambda r: (-r["gap_score"], r["type"] != "required"))
    readiness = round(100 * (1 - total_gap / total_w), 1) if total_w else 0.0
    return {
        "job_id": job.id, "job_title": job.title, "company": job.company,
        "readiness_score": readiness,
        "overall_gap_score": round(100 - readiness, 1),
        "missing_skills": [r["skill"] for r in rows if r["status"] == "missing"],
        "weak_skills": [r["skill"] for r in rows if r["status"] == "weak"],
        "strong_skills": [r["skill"] for r in rows if r["status"] == "strong"],
        "details": rows,
    }
