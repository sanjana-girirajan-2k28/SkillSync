-- SQLite schema (tables are also created automatically by SQLAlchemy on startup)
CREATE TABLE IF NOT EXISTS candidates (
  id INTEGER PRIMARY KEY, filename VARCHAR(255), name VARCHAR(150), email VARCHAR(150), phone VARCHAR(50),
  raw_text TEXT, education JSON, experience JSON, projects JSON, certifications JSON,
  skills JSON, entities JSON, created_at DATETIME
);
CREATE TABLE IF NOT EXISTS assessment_results (
  id INTEGER PRIMARY KEY, candidate_id INTEGER REFERENCES candidates(id) ON DELETE CASCADE,
  skill VARCHAR(80), correct INTEGER, total INTEGER, score FLOAT, level VARCHAR(20), confidence VARCHAR(20), created_at DATETIME
);
CREATE INDEX IF NOT EXISTS ix_assessment_candidate ON assessment_results(candidate_id);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, title VARCHAR(150), company VARCHAR(150), domain VARCHAR(80), level VARCHAR(40),
  location VARCHAR(100), description TEXT, required_skills JSON, preferred_skills JSON
);
CREATE INDEX IF NOT EXISTS ix_jobs_domain ON jobs(domain);
CREATE TABLE IF NOT EXISTS generated_questions (
  id INTEGER PRIMARY KEY, skill VARCHAR(80), difficulty INTEGER, question TEXT, options JSON,
  answer INTEGER, explanation TEXT, created_at DATETIME
);
CREATE INDEX IF NOT EXISTS ix_genq_skill ON generated_questions(skill);
