# SkillSync

AI-based career guidance and job matching: upload a resume, extract skills, verify them with quizzes, match against 105 jobs, see your skill gaps and get a Gemini-written career report.

## How it works

| Module | Implementation |
|---|---|
| Resume upload and parsing | `pypdf` / `python-docx` extract text from PDF, DOCX paragraphs, tables, headers and footers; `resume_parser.py` recognizes common heading variants and parses contact details, summary, education, experience, projects and certifications |
| Skill and entity extraction | spaCy `PhraseMatcher` over an 80+ skill dictionary (`skill_extractor.py`), plus spaCy NER for organisations and places |
| Skill assessment | Adaptive, scenario-based test per skill (`assessment.py`): Gemini generates and caches questions when configured; dedicated offline banks plus a five-question generic fallback keep every dictionary skill testable without a key. Each test has a server-enforced 15-minute limit and browser tab/window focus notices (no camera or microphone). Results and retakes are stored in SQLite history |
| Accounts and history | Optional Google OpenID Connect sign-in; account details, uploaded resume profiles, and every completed assessment are persisted in SQLite and associated with the signed-in account |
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
cp env.example .env               # then add your API and OAuth settings
uvicorn main:app --reload
```

On Windows PowerShell, create and edit the local environment file with:

```powershell
Copy-Item env.example .env
notepad .env
```

Set `GEMINI_API_KEY` if you want AI-generated assessments and career reports. Google sign-in settings are described below. Save `.env` and restart the server after changing settings. Keep `.env` private; do not paste credentials into chat or commit them. The app reads this file from the `SkillSync` folder even if you launch the server from another directory.

### Google sign-in and saved history

Google sign-in requires an OAuth client from Google Cloud Console (OAuth consent screen plus a Web application client). Add `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and a strong random `SESSION_SECRET` to `.env`. Register `http://127.0.0.1:8000/auth/callback` as an authorized redirect URI for local development and set `GOOGLE_REDIRECT_URI` to that exact URI. Generate the session secret in PowerShell with:

```powershell
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$secret = [Convert]::ToBase64String($bytes)
$path = (Resolve-Path .env).Path
$lines = Get-Content $path
$updated = @()
$written = $false
foreach ($line in $lines) {
    if ($line -match '^SESSION_SECRET=') {
        if (-not $written) { $updated += "SESSION_SECRET=$secret"; $written = $true }
    } else {
        $updated += $line
    }
}
if (-not $written) { $updated += "SESSION_SECRET=$secret" }
Set-Content -Path $path -Value $updated -Encoding ascii
```

Set the `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` values in `.env` from your Google Cloud OAuth Web application client; do not add duplicate keys. Ensure the registered redirect URI exactly matches `GOOGLE_REDIRECT_URI`. Restart the server after configuring all three required settings (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`). For deployment, use your HTTPS callback URL and set `COOKIE_SECURE=true`. When Google sign-in is configured, resume and candidate endpoints require the signed-in account and only expose that account's profiles. Without OAuth credentials, the application stays in local development mode. Never commit `.env` or paste OAuth secrets into chat.

The account history view shows saved resume profiles and completed skill assessments. Existing candidates created before sign-in remain unassigned; upload the resume again after signing in to associate it with the account.

Open http://127.0.0.1:8000 for the dashboard, or http://127.0.0.1:8000/docs for the API.

- The first match request downloads the MiniLM model (about 90 MB). It is cached afterwards.
- Get a Gemini key at https://aistudio.google.com/apikey. Set `GEMINI_MODEL` in `.env` if you want a different model.
- On startup, the app creates new tables and adds the account ownership column to existing candidate tables. Back up `skillsync.db` before upgrading; do not delete it unless you intentionally want to erase all saved profiles, jobs, and assessment history.
- `skillsync.db` is created on first start and seeded from `jobs.json`. To regenerate the jobs, run `python generate_jobs.py`, delete `skillsync.db` and restart. `schema.sql` shows the tables.
- If spaCy or its language model is unavailable, skill extraction falls back to regex matching and organisation entities are skipped. Without `sentence-transformers`, matching falls back to TF-IDF.

## API

| Route | Purpose |
|---|---|
| `GET /auth/login` | Start Google sign-in |
| `GET /auth/callback` | Complete sign-in and create a secure browser session |
| `GET /auth/me` | Current account, saved resume profiles, and assessment history |
| `POST /auth/logout` | End the browser session |
| `POST /upload-resume` | multipart `file` (PDF/DOCX). Returns `candidate_id` and parsed sections |
| `POST /extract-skills` | `{"candidate_id": 1}`. Returns skills by category and entities |
| `GET /assessment/skills?candidate_id=1` | Candidate skills, whether testable, previous results |
| `POST /assessment` | `{"candidate_id":1,"skill":"Python"}` starts an adaptive test, returns the first question |
| `POST /assessment/answer` | `{"session_id":"...","question_id":"g3","answer":1}` returns feedback and the next question or the final result |
| `POST /assessment/finish` | `{"session_id":"..."}` records the submitted answers when the time limit expires |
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
├── requirements.txt  env.example  README.md
```

## Notes and limits

- Google login is optional for local development and required for account-scoped profile access when configured. SQLite stores each account's Google profile, resume profiles, and assessment history.
- Scanned (image-only) PDFs have no text layer and are rejected with a message.
- Resume sections are detected by their headings, so unusual headings may be missed.
- The sample jobs are synthetic. Replace `jobs.json` with real postings using the same fields. Skill names should match the dictionary in `skill_extractor.py`.
