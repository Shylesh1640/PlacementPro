-- PlacementPro schema. Applied automatically on first run (all statements are idempotent).
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id                   INTEGER PRIMARY KEY AUTOINCREMENT,
  role                 TEXT NOT NULL CHECK (role IN ('admin','student','recruiter')),
  status               TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','pending','rejected','disabled')),
  name                 TEXT NOT NULL,
  email                TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash        TEXT NOT NULL,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  token_version        INTEGER NOT NULL DEFAULT 0,
  created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Exactly one administrator account can exist.
CREATE UNIQUE INDEX IF NOT EXISTS one_admin ON users(role) WHERE role = 'admin';

-- Academic columns are NULL for a student who registered themselves until they fill them in during onboarding.
CREATE TABLE IF NOT EXISTS student_profiles (
  user_id         INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  register_no     TEXT UNIQUE,
  department      TEXT,
  semester        INTEGER,
  cgpa            REAL,
  tenth_pct       REAL,
  twelfth_pct     REAL,
  backlogs        INTEGER NOT NULL DEFAULT 0,
  phone           TEXT,
  age             INTEGER,
  self_registered INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS student_onboarding (
  user_id              INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  completed            INTEGER NOT NULL DEFAULT 0,
  step                 INTEGER NOT NULL DEFAULT 0,
  resume_path          TEXT,
  resume_name          TEXT,
  resume_text          TEXT,
  skills               TEXT NOT NULL DEFAULT '[]',
  projects             TEXT NOT NULL DEFAULT '[]',
  internships          TEXT NOT NULL DEFAULT '[]',
  certifications       TEXT NOT NULL DEFAULT '[]',
  github               TEXT,
  linkedin             TEXT,
  communication_rating INTEGER,
  preferred_roles      TEXT NOT NULL DEFAULT '[]',
  updated_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS companies (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT NOT NULL,
  industry    TEXT,
  website     TEXT,
  location    TEXT,
  description TEXT,
  created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS recruiter_profiles (
  user_id             INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  company_name        TEXT NOT NULL,
  company_id          INTEGER REFERENCES companies(id) ON DELETE SET NULL,
  designation         TEXT,
  phone               TEXT,
  verification_status TEXT NOT NULL DEFAULT 'pending' CHECK (verification_status IN ('pending','approved','rejected')),
  verified_by         INTEGER REFERENCES users(id),
  verified_at         TEXT
);

CREATE TABLE IF NOT EXISTS job_descriptions (
  id                   INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id           INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  title                TEXT NOT NULL,
  description          TEXT NOT NULL,
  required_skills      TEXT NOT NULL DEFAULT '[]',
  min_readiness        REAL NOT NULL DEFAULT 60,
  min_cgpa             REAL NOT NULL DEFAULT 0,
  max_backlogs         INTEGER NOT NULL DEFAULT 0,
  eligible_departments TEXT NOT NULL DEFAULT '[]',
  openings             INTEGER NOT NULL DEFAULT 1,
  status               TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','closed')),
  created_by           INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS questions (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  category   TEXT NOT NULL CHECK (category IN ('aptitude','programming','communication')),
  topic      TEXT NOT NULL,
  difficulty TEXT NOT NULL CHECK (difficulty IN ('easy','medium','hard')),
  question   TEXT NOT NULL,
  option_a   TEXT NOT NULL,
  option_b   TEXT NOT NULL,
  option_c   TEXT NOT NULL,
  option_d   TEXT NOT NULL,
  answer     TEXT NOT NULL CHECK (answer IN ('A','B','C','D')),
  source     TEXT NOT NULL DEFAULT 'added' CHECK (source IN ('original','added')),
  active     INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS assessments (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  category      TEXT NOT NULL UNIQUE CHECK (category IN ('aptitude','programming','communication')),
  title         TEXT NOT NULL,
  duration_min  INTEGER NOT NULL,
  num_questions INTEGER NOT NULL,
  active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS attempts (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  assessment_id  INTEGER NOT NULL REFERENCES assessments(id),
  attempt_no     INTEGER NOT NULL,
  status         TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress','submitted')),
  paper          TEXT NOT NULL,          -- [{question_id, order:['C','A',...]}]
  started_at     TEXT NOT NULL,
  expires_at     TEXT NOT NULL,
  submitted_at   TEXT,
  score          REAL,
  topic_scores   TEXT,
  camera_status  TEXT NOT NULL DEFAULT 'unknown',
  auto_submitted INTEGER NOT NULL DEFAULT 0,
  UNIQUE (user_id, assessment_id, attempt_no)
);

CREATE TABLE IF NOT EXISTS attempt_answers (
  attempt_id  INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
  question_id INTEGER NOT NULL REFERENCES questions(id),
  selected    TEXT CHECK (selected IN ('A','B','C','D')),
  is_correct  INTEGER,
  PRIMARY KEY (attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS proctor_events (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  assessment_id INTEGER NOT NULL REFERENCES assessments(id),
  attempt_id    INTEGER REFERENCES attempts(id) ON DELETE CASCADE,  -- NULL: blocked before starting
  type          TEXT NOT NULL,
  timestamp     TEXT NOT NULL,
  severity      TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
  reviewed      INTEGER NOT NULL DEFAULT 0,
  reviewer_note TEXT,
  reviewed_by   INTEGER REFERENCES users(id),
  reviewed_at   TEXT,
  deleted_at    TEXT,                                -- archived by the admin; the row is kept
  deleted_by    INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS learning_resources (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  category   TEXT NOT NULL,
  topic      TEXT NOT NULL,
  band       TEXT NOT NULL CHECK (band IN ('beginner','developing')),
  title      TEXT NOT NULL,
  channel    TEXT,
  youtube_id TEXT NOT NULL,
  UNIQUE (category, topic, band, youtube_id)
);

CREATE TABLE IF NOT EXISTS recommendations (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  resource_id INTEGER NOT NULL REFERENCES learning_resources(id) ON DELETE CASCADE,
  priority    INTEGER NOT NULL DEFAULT 0,
  status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','watched')),
  active      INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  watched_at  TEXT,
  UNIQUE (user_id, resource_id)
);

CREATE TABLE IF NOT EXISTS readiness_scores (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  profile_score  REAL NOT NULL,
  aptitude       REAL NOT NULL,
  programming    REAL NOT NULL,
  communication  REAL NOT NULL,
  rule_score     REAL NOT NULL,
  ml_probability REAL,
  final_score    REAL NOT NULL,
  category       TEXT NOT NULL,
  factors        TEXT NOT NULL DEFAULT '[]',
  model_version  TEXT,
  created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS skill_gaps (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  category   TEXT NOT NULL,
  topic      TEXT NOT NULL DEFAULT '',   -- '' = whole-category row
  score      REAL NOT NULL,
  correct    INTEGER NOT NULL,
  total      INTEGER NOT NULL,
  is_weak    INTEGER NOT NULL,
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (user_id, category, topic)
);

CREATE TABLE IF NOT EXISTS job_matches (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id              INTEGER NOT NULL REFERENCES job_descriptions(id) ON DELETE CASCADE,
  eligible            INTEGER NOT NULL,
  eligibility_reasons TEXT NOT NULL DEFAULT '[]',
  match_score         REAL,
  similarity          REAL,
  skill_overlap       REAL,
  matched_skills      TEXT NOT NULL DEFAULT '[]',
  missing_skills      TEXT NOT NULL DEFAULT '[]',
  approval_status     TEXT NOT NULL DEFAULT 'pending' CHECK (approval_status IN ('pending','approved','rejected')),
  reviewed_by         INTEGER REFERENCES users(id),
  reviewed_at         TEXT,
  review_note         TEXT,
  connected_at        TEXT,                          -- set when the recruiter accepts
  connection_status   TEXT NOT NULL DEFAULT 'none'
                      CHECK (connection_status IN ('none','requested','accepted','rejected')),
  connection_note     TEXT,
  connection_at       TEXT,
  interview_status    TEXT CHECK (interview_status IN ('Selected','Rejected')),
  interview_status_by INTEGER REFERENCES users(id),
  interview_status_at TEXT,
  updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (user_id, job_id)
);

CREATE TABLE IF NOT EXISTS interviews (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  match_id   INTEGER NOT NULL REFERENCES job_matches(id) ON DELETE CASCADE,
  round      TEXT NOT NULL,
  date       TEXT NOT NULL,
  time       TEXT NOT NULL,
  mode       TEXT NOT NULL CHECK (mode IN ('Online','Offline','Telephonic')),
  venue      TEXT,
  status     TEXT NOT NULL DEFAULT 'Scheduled' CHECK (status IN ('Scheduled','Completed','Selected','Rejected','Withdrawn')),
  outcome    TEXT,
  instructions TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notifications (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title      TEXT NOT NULL,
  body       TEXT NOT NULL,
  link       TEXT,
  is_read    INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- Password reset codes. Only a hash of the code is stored.
CREATE TABLE IF NOT EXISTS password_resets (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  code_hash  TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  attempts   INTEGER NOT NULL DEFAULT 0,
  used       INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Every email or SMS the system tries to send, with its outcome.
CREATE TABLE IF NOT EXISTS notification_deliveries (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  dedupe_key  TEXT UNIQUE,                           -- one delivery per event and channel
  kind        TEXT NOT NULL,
  channel     TEXT NOT NULL CHECK (channel IN ('email','sms')),
  user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
  interview_id INTEGER REFERENCES interviews(id) ON DELETE SET NULL,
  recipient   TEXT,
  subject     TEXT,
  body        TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sent','failed','skipped')),
  error       TEXT,
  attempts    INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  sent_at     TEXT
);

-- History of interview and connection status changes.
CREATE TABLE IF NOT EXISTS status_history (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  match_id     INTEGER NOT NULL REFERENCES job_matches(id) ON DELETE CASCADE,
  interview_id INTEGER REFERENCES interviews(id) ON DELETE SET NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('connection','interview')),
  old_status   TEXT,
  new_status   TEXT NOT NULL,
  note         TEXT,
  changed_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
  changed_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
