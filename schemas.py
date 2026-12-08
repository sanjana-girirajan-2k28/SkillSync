from typing import List, Optional
from pydantic import BaseModel


class ExtractRequest(BaseModel):
    candidate_id: int


class StartAssessment(BaseModel):
    candidate_id: int
    skill: str


class AnswerRequest(BaseModel):
    session_id: str
    question_id: str
    answer: int          # index of the chosen option


class FinishAssessment(BaseModel):
    session_id: str


class SkillOut(BaseModel):
    name: str
    category: str


class UploadResponse(BaseModel):
    candidate_id: int
    filename: str
    name: Optional[str] = None
    email: Optional[str] = None
    education: List[str]
    experience: List[str]
    projects: List[str]
    certifications: List[str]
    summary: str
    text_preview: str
