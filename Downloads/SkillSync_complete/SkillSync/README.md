# SkillSync

AI-based career guidance and job matching: upload a resume, extract skills, verify them with quizzes, match against 105 jobs, see your skill gaps and get a Gemini-written career report.

## How it works

| Module | Implementation |
|---|---|
| Resume upload and parsing | `pypdf` / `python-docx` extract text; `resume_parser.py` splits it into Education, Skills, Projects, Certifications, Experience |
| Skill and entity extraction | spaCy `PhraseMatcher` over an 80+ skill dictionary (`skill_extractor.py`), plus spaCy NER for organisations and places |
| Skill assessment | Adaptive test per skill (`assessment.py`): Gemini generates and caches 4 easy / 4 medium / 4 hard MCQs for any dictionary skill; an Elo-style ability estimate picks each next question and the test stops after 5-8 questions. Result = score, level and confidence, stored in SQLite. Without a Gemini key only the 8 built-in skills (3 questions each) are testable |
| Job matching | `all-MiniLM-L6-v2` embeddings and cosine similarity. Final score = 70% semantic similarity + 30% required-skill overlap. Top 5 returned |
| Skill gaps | Required skills weigh 1.0, preferred 0.5. A skill's proficiency is its quiz score if assessed, 70% if only listed on the resume, 0 if absent |
| AI recommendations | Gemini returns a roadmap, certifications, project ideas and guidance. Without an API key (or if the call fails) a rule-based report is returned and labelled as such |

## Setup

Requires Python 3.10+.

```bash
cd SkillSync
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm
cp .env.example .env              # then add your GEMINI_API_KEY
uvicorn main:app --reload
```

On Windows PowerShell, create and edit the local environment file with:

```powershell
Copy-Item .env.example .env
notepad .env
```

Replace the placeholder `GEMINI_API_KEY` value with your key, save the file, and restart the server. Keep `.env` private; do not paste the key into chat or commit it. The app reads this file from the `SkillSync` folder even if you launch the server from another directory.

Open http://127.0.0.1:8000 for the dashboard, or http://127.0.0.1:8000/docs for the API.

- The first match request downloads the MiniLM model (about 90 MB). It is cached afterwards.
- Get a Gemini key at https://aistudio.google.com/apikey. Set `GEMINI_MODEL` in `.env` if you want a different model.
- If you update from an earlier version, delete `skillsync.db` first, because the tables changed.
- `skillsync.db` is created on first start and seeded from `jobs.json`. To regenerate the jobs, run `python generate_jobs.py`, delete `skillsync.db` and restart. `schema.sql` shows the tables.
- Without the spaCy model, skill extraction still works (tokenizer only) but organisation entities are skipped. Without `sentence-transformers`, matching falls back to TF-IDF.

## API

| Route | Purpose |
|---|---|
| `POST /upload-resume` | multipart `file` (PDF/DOCX). Returns `candidate_id` and parsed sections |
| `POST /extract-skills` | `{"candidate_id": 1}`. Returns skills by category and entities |
| `GET /assessment/skills?candidate_id=1` | Candidate skills, whether testable, previous results |
| `POST /assessment` | `{"candidate_id":1,"skill":"Python"}` starts an adaptive test, returns the first question |
| `POST /assessment/answer` | `{"session_id":"...","question_id":"g3","answer":1}` returns feedback and the next question or the final result |
| `GET /match-jobs?candidate_id=1` | Top 5 jobs |
| `GET /skill-gaps?candidate_id=1&job_id=7` | Gap analysis. `job_id` defaults to the best match |
| `GET /career-report?candidate_id=1&job_id=7` | Gap summary and AI report |

## Project layout

All files sit in one folder:

```
SkillSync/
├── main.py  database.py  models.py  schemas.py
├── resume_parser.py  skill_extractor.py  assessment.py
├── matcher.py  gap_analyzer.py  recommendation_engine.py
├── jobs.json  generate_jobs.py  schema.sql
├── index.html                  # dashboard, served at /
├── requirements.txt  .env.example  README.md
```

## Notes and limits

- There is no login. Each upload creates a candidate, and the dashboard keeps its `candidate_id` in page memory.
- Scanned (image-only) PDFs have no text layer and are rejected with a message.
- Resume sections are detected by their headings, so unusual headings may be missed.
- The sample jobs are synthetic. Replace `jobs.json` with real postings using the same fields. Skill names should match the dictionary in `skill_extractor.py`.
