from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required.")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class ExtractRequest(BaseModel):
    candidate_id: int


class StartAssessment(BaseModel):
    candidate_id: int
    skill: str


class AnswerRequest(BaseModel):
    session_id: str
    question_id: str
    answer: int          # index of the chosen option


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
