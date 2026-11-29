"""Resume text extraction (PDF / DOCX) and section parsing."""
import io
import re
from typing import Dict, List

from docx import Document
from pypdf import PdfReader

SECTION_ALIASES = {
    "education": ["education", "academic background", "academics", "qualifications", "education & training"],
    "skills": ["skills", "technical skills", "core skills", "key skills", "skills summary", "technologies", "tech stack"],
    "projects": ["projects", "personal projects", "academic projects", "key projects", "project experience"],
    "certifications": ["certifications", "certificates", "licenses", "courses", "certifications & courses", "licenses & certifications"],
    "experience": ["experience", "work experience", "professional experience", "employment history", "internships", "work history"],
    "summary": ["summary", "profile", "objective", "career objective", "about me", "professional summary"],
}
HEADER_LOOKUP = {a: k for k, v in SECTION_ALIASES.items() for a in v}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(\+?\d[\d\s().-]{8,}\d)")


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if name.endswith(".docx"):
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    raise ValueError("Unsupported file type. Upload a PDF or DOCX file.")


def _header_key(line: str):
    cleaned = re.sub(r"[^a-z &]", "", line.lower()).strip()
    if 0 < len(line.strip()) <= 40:
        return HEADER_LOOKUP.get(cleaned)
    return None


def _items(lines: List[str]) -> List[str]:
    """Merge wrapped lines: a new item starts at a bullet or a capitalised line after a blank."""
    items, cur = [], ""
    for raw in lines:
        line = raw.strip()
        if not line:
            if cur:
                items.append(cur)
                cur = ""
            continue
        if re.match(r"^[•\-*▪●◦·]\s*", line):
            if cur:
                items.append(cur)
            cur = re.sub(r"^[•\-*▪●◦·]\s*", "", line)
        else:
            cur = f"{cur} {line}".strip()
    if cur:
        items.append(cur)
    return [i for i in items if len(i) > 2]


def parse_resume(text: str) -> Dict:
    lines = [l.rstrip() for l in text.splitlines()]
    sections: Dict[str, List[str]] = {k: [] for k in SECTION_ALIASES}
    current = None
    for line in lines:
        key = _header_key(line)
        if key:
            current = key
            continue
        if current:
            sections[current].append(line)

    first_lines = [l.strip() for l in lines if l.strip()][:5]
    name = next((l for l in first_lines if not EMAIL_RE.search(l) and not PHONE_RE.search(l)
                 and len(l.split()) <= 5 and _header_key(l) is None), None)
    email = EMAIL_RE.search(text)
    phone = PHONE_RE.search(text)

    return {
        "name": name,
        "email": email.group(0) if email else None,
        "phone": phone.group(0).strip() if phone else None,
        "education": _items(sections["education"]),
        "experience": _items(sections["experience"]),
        "projects": _items(sections["projects"]),
        "certifications": _items(sections["certifications"]),
        "skills_section": " ".join(l.strip() for l in sections["skills"]),
        "summary": " ".join(l.strip() for l in sections["summary"]),
    }
