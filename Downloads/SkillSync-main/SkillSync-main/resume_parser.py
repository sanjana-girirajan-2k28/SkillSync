"""Resume text extraction (PDF / DOCX) and section parsing."""
import io
import re
from typing import Dict, List

from docx import Document
from pypdf import PdfReader
from docx.table import Table
from docx.text.paragraph import Paragraph

SECTION_ALIASES = {
    "education": ["education", "academic background", "academics", "qualifications", "education & training",
                  "academic qualifications", "educational background"],
    "skills": ["skills", "technical skills", "core skills", "key skills", "skills summary", "technologies",
               "tech stack", "technical expertise", "areas of expertise", "competencies"],
    "projects": ["projects", "personal projects", "academic projects", "key projects", "project experience",
                 "selected projects"],
    "certifications": ["certifications", "certificates", "licenses", "courses", "certifications & courses",
                       "licenses & certifications", "licenses and certifications"],
    "experience": ["experience", "work experience", "professional experience", "employment history", "internships",
                   "work history", "career history", "employment", "professional background"],
    "summary": ["summary", "profile", "objective", "career objective", "about me", "professional summary",
                "career summary", "personal profile"],
}
HEADER_LOOKUP = {a: k for k, v in SECTION_ALIASES.items() for a in v}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(\+?\d[\d\s().-]{8,}\d)")
SECTION_PREFIX_RE = re.compile(r"^\s*(?:\d+[.)]\s*)?([A-Za-z][A-Za-z &/+-]{1,55}?)(?:\s*[:|—–-]\s+|\s*:\s*|$)(.*)$")
CONTACT_SEPARATOR_RE = re.compile(r"\s+[|•·]\s+")


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ValueError("This PDF is password-protected. Remove its password and upload it again.")
        pages = []
        for page in reader.pages:
            page_text = page.extract_text(extraction_mode="layout") or ""
            if not page_text.strip():
                page_text = page.extract_text() or ""
            pages.append(page_text)
        return _clean_text("\n".join(pages))
    if name.endswith(".docx"):
        doc = Document(io.BytesIO(data))
        parts = []
        for section in doc.sections:
            parts.extend(p.text for p in section.header.paragraphs if p.text.strip())
        for child in doc.element.body.iterchildren():
            if child.tag.endswith("}p"):
                paragraph = Paragraph(child, doc)
                if paragraph.text.strip():
                    parts.append(paragraph.text)
            elif child.tag.endswith("}tbl"):
                table = Table(child, doc)
                for row in table.rows:
                    cells = [" ".join(p.text.strip() for p in c.paragraphs if p.text.strip())
                             for c in row.cells]
                    if any(cells):
                        parts.append(" | ".join(cells))
        for section in doc.sections:
            parts.extend(p.text for p in section.footer.paragraphs if p.text.strip())
        return _clean_text("\n".join(parts))
    raise ValueError("Unsupported file type. Upload a PDF or DOCX file.")


def _clean_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\u00ad", "")
    text = text.replace("\ufb00", "ff").replace("\ufb01", "fi").replace("\ufb02", "fl")
    return re.sub(r"\r\n?", "\n", text)


def _header(line: str):
    line = re.sub(r"^\s*(?:[#>*•▪●◦·]+\s*|\d+[.)]\s*)", "", line).strip()
    line = re.sub(r"\s+", " ", line)
    if not line or len(line) > 80:
        return None, line

    match = SECTION_PREFIX_RE.fullmatch(line)
    if not match:
        return None, line
    heading, remainder = match.groups()
    cleaned = re.sub(r"[^a-z &]", "", heading.lower()).strip()
    key = HEADER_LOOKUP.get(cleaned)
    if key:
        return key, remainder.strip()
    return None, line


def _name_from_line(line: str):
    line = CONTACT_SEPARATOR_RE.split(line.strip(), maxsplit=1)[0].strip(" |,")
    line = re.sub(r"^(?:resume|curriculum vitae|cv)\s*[:|—–-]?\s*", "", line, flags=re.IGNORECASE)
    if not line or EMAIL_RE.search(line) or PHONE_RE.search(line) or _header(line)[0]:
        return None
    words = line.split()
    if not 1 < len(words) <= 5 or any(re.search(r"\d", word) for word in words):
        return None
    if len(line) > 60:
        return None
    return line


def _items(lines: List[str]) -> List[str]:
    """Keep resume paragraphs and bullets distinct while joining wrapped bullet lines."""
    items, cur = [], ""
    cur_indent = 0
    previous_line = ""
    for raw in lines:
        line = raw.strip()
        indent = len(raw) - len(raw.lstrip())
        if not line:
            if cur:
                items.append(cur)
                cur = ""
                previous_line = ""
            continue
        if re.match(r"^[•\-*▪●◦·]\s*", line):
            if cur:
                items.append(cur)
            cur = re.sub(r"^[•\-*▪●◦·]\s*", "", line)
            cur_is_bullet = True
            cur_indent = indent
            previous_line = cur
        else:
            continuation = bool(cur) and (
                indent > cur_indent
                or previous_line.endswith((",", ";", ":", "-", "–"))
                or line[:1].islower()
            )
            if continuation:
                cur = f"{cur} {line}".strip()
                previous_line = line
            else:
                if cur:
                    items.append(cur)
                cur = line
                cur_indent = indent
                previous_line = line
    if cur:
        items.append(cur)
    return [i for i in items if len(i) > 2]


def parse_resume(text: str) -> Dict:
    text = _clean_text(text)
    lines = [l.rstrip() for l in text.splitlines()]
    sections: Dict[str, List[str]] = {k: [] for k in SECTION_ALIASES}
    current = None
    for line in lines:
        key, remainder = _header(line)
        if key:
            current = key
            if remainder:
                sections[current].append(remainder)
            continue
        if current:
            sections[current].append(line)

    first_lines = [l.strip() for l in lines if l.strip()][:8]
    name = next((value for line in first_lines if (value := _name_from_line(line))), None)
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
