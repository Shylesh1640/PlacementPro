-- PlacementPro local SQLite schema.
-- Mirrors supabase/migrations/001_initial_schema.sql (RLS intentionally omitted:
-- the local server is a single-tenant development backend).

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ── AUTH USERS (replaces auth.users from Supabase) ──────────────
create table if not exists auth_users (
  id            text primary key,
  email         text not null unique,
  password_hash text not null,
  user_metadata text not null default '{}',
  created_at    text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at    text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── PROFILES ─────────────────────────────────────────────────────
create table if not exists profiles (
  id         text primary key references auth_users(id) on delete cascade,
  email      text not null unique,
  full_name  text not null,
  role       text not null default 'student' check (role in ('student','admin','partner')),
  avatar_url text,
  created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── STUDENTS ─────────────────────────────────────────────────────
create table if not exists students (
  id                text primary key default (lower(hex(randomblob(16)))),
  profile_id        text not null unique references profiles(id) on delete cascade,
  student_id        text unique,
  department        text not null default '',
  cgpa              real default 0,
  tenth_percent     real default 0,
  twelfth_percent   real default 0,
  backlogs          integer default 0,
  contact_phone     text,
  contact_address   text,
  resume_url        text,
  readiness_score   real,
  readiness_status  text check (readiness_status in ('placement_ready','needs_improvement','at_risk')),
  proctoring_status text default 'normal' check (proctoring_status in ('normal','review_required','flagged')),
  placement_status  text default 'pending' check (placement_status in ('pending','assessment_completed','matched','interview_scheduled','interview_completed','placed')),
  created_at        text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at        text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── SKILLS ───────────────────────────────────────────────────────
create table if not exists skills (
  id       text primary key default (lower(hex(randomblob(16)))),
  name     text not null unique,
  category text default 'technical'
);

create table if not exists student_skills (
  id                text primary key default (lower(hex(randomblob(16)))),
  student_id        text not null references students(id) on delete cascade,
  skill_id          text not null references skills(id),
  proficiency_level text default 'intermediate' check (proficiency_level in ('beginner','intermediate','advanced')),
  unique(student_id, skill_id)
);

-- ── PROJECTS ─────────────────────────────────────────────────────
create table if not exists projects (
  id           text primary key default (lower(hex(randomblob(16)))),
  student_id   text not null references students(id) on delete cascade,
  title        text not null,
  description  text,
  technologies text default '[]',
  url          text,
  created_at   text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── INTERNSHIPS ──────────────────────────────────────────────────
create table if not exists internships (
  id              text primary key default (lower(hex(randomblob(16)))),
  student_id      text not null references students(id) on delete cascade,
  company         text not null,
  role            text not null,
  duration_months integer,
  completed       integer default 0,
  start_date      text,
  end_date        text
);

-- ── CERTIFICATIONS ───────────────────────────────────────────────
create table if not exists certifications (
  id              text primary key default (lower(hex(randomblob(16)))),
  student_id      text not null references students(id) on delete cascade,
  name            text not null,
  issuer          text,
  issue_date      text,
  certificate_url text
);

-- ── QUESTION BANK ────────────────────────────────────────────────
create table if not exists question_bank (
  id             text primary key default (lower(hex(randomblob(16)))),
  question       text not null,
  option_a       text not null,
  option_b       text not null,
  option_c       text not null,
  option_d       text not null,
  correct_answer text not null check (correct_answer in ('A','B','C','D')),
  topic          text not null,
  difficulty     text not null check (difficulty in ('easy','medium','hard')),
  category       text not null check (category in ('aptitude','programming','communication')),
  created_at     text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── ASSESSMENTS ──────────────────────────────────────────────────
create table if not exists assessments (
  id                   text primary key default (lower(hex(randomblob(16)))),
  title                text not null,
  description          text,
  category             text not null check (category in ('aptitude','programming','communication')),
  duration_minutes     integer not null default 60,
  total_marks          integer not null default 100,
  pass_marks           integer not null default 40,
  is_active            integer default 1,
  eligible_departments text default '[]',
  created_at           text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── ASSESSMENT QUESTIONS ─────────────────────────────────────────
create table if not exists assessment_questions (
  id            text primary key default (lower(hex(randomblob(16)))),
  assessment_id text not null references assessments(id) on delete cascade,
  question_id   text not null references question_bank(id) on delete cascade,
  order_index   integer,
  unique(assessment_id, question_id)
);

-- ── ASSESSMENT ATTEMPTS ──────────────────────────────────────────
create table if not exists assessment_attempts (
  id            text primary key default (lower(hex(randomblob(16)))),
  assessment_id text not null references assessments(id) on delete cascade,
  student_id    text not null references students(id) on delete cascade,
  started_at    text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  submitted_at  text,
  score         real,
  percentage    real,
  status        text default 'in_progress' check (status in ('in_progress','submitted','auto_submitted')),
  unique(assessment_id, student_id)
);

-- ── ATTEMPT ANSWERS ──────────────────────────────────────────────
create table if not exists attempt_answers (
  id              text primary key default (lower(hex(randomblob(16)))),
  attempt_id      text not null references assessment_attempts(id) on delete cascade,
  question_id     text not null references question_bank(id) on delete cascade,
  selected_answer text check (selected_answer in ('A','B','C','D')),
  is_correct      integer,
  answered_at     text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  unique(attempt_id, question_id)
);

-- ── ASSESSMENT RESULTS ───────────────────────────────────────────
create table if not exists assessment_results (
  id                  text primary key default (lower(hex(randomblob(16)))),
  attempt_id          text not null references assessment_attempts(id) on delete cascade,
  student_id          text not null references students(id) on delete cascade,
  assessment_id       text not null references assessments(id) on delete cascade,
  aptitude_score      real,
  programming_score   real,
  communication_score real,
  total_score         real not null,
  percentage          real not null,
  grade               text,
  created_at          text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── READINESS SCORES ─────────────────────────────────────────────
create table if not exists readiness_scores (
  id                  text primary key default (lower(hex(randomblob(16)))),
  student_id          text not null references students(id) on delete cascade,
  academic_score      real not null default 0,
  aptitude_score      real not null default 0,
  programming_score   real not null default 0,
  communication_score real not null default 0,
  internship_score    real not null default 0,
  projects_score      real not null default 0,
  total_score         real not null default 0,
  status              text check (status in ('placement_ready','needs_improvement','at_risk')),
  calculated_at       text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  unique(student_id)
);

-- ── SKILL GAP REPORTS ────────────────────────────────────────────
create table if not exists skill_gap_reports (
  id             text primary key default (lower(hex(randomblob(16)))),
  student_id     text not null references students(id) on delete cascade,
  skill_name     text not null,
  current_score  real not null,
  target_score   real not null default 80,
  gap            real,
  recommendation text,
  created_at     text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── PROCTORING RULES ─────────────────────────────────────────────
create table if not exists proctoring_rules (
  id           text primary key default (lower(hex(randomblob(16)))),
  rule_name    text not null,
  event_type   text not null,
  threshold    integer default 1,
  severity     text not null check (severity in ('low','medium','high')),
  notify_admin integer default 1,
  is_active    integer default 1,
  created_at   text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── PROCTORING EVENTS ────────────────────────────────────────────
create table if not exists proctoring_events (
  id           text primary key default (lower(hex(randomblob(16)))),
  attempt_id   text not null references assessment_attempts(id) on delete cascade,
  event_type   text not null,
  severity     text not null check (severity in ('low','medium','high')),
  timestamp    text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  snapshot_url text,
  reviewed     integer default 0,
  review_note  text,
  reviewed_by  text references profiles(id),
  reviewed_at  text
);

-- ── COMPANIES ────────────────────────────────────────────────────
create table if not exists companies (
  id                text primary key default (lower(hex(randomblob(16)))),
  profile_id        text not null unique references profiles(id) on delete cascade,
  name              text not null,
  logo_url          text,
  industry          text,
  description       text,
  website           text,
  verified          integer default 0,
  verification_note text,
  created_at        text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── JOBS ─────────────────────────────────────────────────────────
create table if not exists jobs (
  id                   text primary key default (lower(hex(randomblob(16)))),
  company_id           text not null references companies(id) on delete cascade,
  title                text not null,
  description          text,
  required_skills      text default '[]',
  preferred_skills     text default '[]',
  min_cgpa             real default 0,
  max_backlogs         integer default 0,
  eligible_departments text default '[]',
  experience_level     text default 'fresher',
  location             text,
  work_mode            text default 'on-site',
  employment_type      text default 'full-time',
  is_open              integer default 1,
  created_at           text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── JOB SKILLS ───────────────────────────────────────────────────
create table if not exists job_skills (
  id          text primary key default (lower(hex(randomblob(16)))),
  job_id      text not null references jobs(id) on delete cascade,
  skill_id    text not null references skills(id),
  is_required integer default 1,
  unique(job_id, skill_id)
);

-- ── JOB MATCHES ──────────────────────────────────────────────────
create table if not exists job_matches (
  id                 text primary key default (lower(hex(randomblob(16)))),
  student_id         text not null references students(id) on delete cascade,
  job_id             text not null references jobs(id) on delete cascade,
  match_percentage   real not null default 0,
  matched_skills     text default '[]',
  missing_skills     text default '[]',
  eligibility_status text not null check (eligibility_status in ('eligible','not_eligible','review_required')),
  explanation        text,
  recommendations    text default '[]',
  created_at         text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  unique(student_id, job_id)
);

-- ── APPLICATIONS ─────────────────────────────────────────────────
create table if not exists applications (
  id                text primary key default (lower(hex(randomblob(16)))),
  student_id        text not null references students(id) on delete cascade,
  job_id            text not null references jobs(id) on delete cascade,
  status            text default 'applied' check (status in ('applied','under_review','shortlisted','rejected','offered')),
  applied_at        text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  reviewed_at       text,
  reviewer_note     text,
  connection_status text default 'pending' check (connection_status in ('pending','approved','connected')),
  unique(student_id, job_id)
);

-- ── INTERVIEWS ───────────────────────────────────────────────────
create table if not exists interviews (
  id           text primary key default (lower(hex(randomblob(16)))),
  student_id   text not null references students(id) on delete cascade,
  job_id       text not null references jobs(id) on delete cascade,
  company_id   text not null references companies(id) on delete cascade,
  round        integer default 1,
  scheduled_at text not null,
  mode         text not null check (mode in ('online','on_campus','hybrid')),
  meeting_link text,
  location     text,
  status       text default 'scheduled' check (status in ('scheduled','completed','rescheduled','withdrawn')),
  outcome      text check (outcome in ('selected','rejected','pending')),
  feedback     text,
  created_at   text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── PLACEMENTS ───────────────────────────────────────────────────
create table if not exists placements (
  id               text primary key default (lower(hex(randomblob(16)))),
  student_id       text not null unique references students(id) on delete cascade,
  job_id           text not null references jobs(id) on delete cascade,
  company_id       text not null references companies(id) on delete cascade,
  offer_date       text,
  joining_date     text,
  package_lpa      real,
  offer_letter_url text,
  status           text default 'offered' check (status in ('offered','accepted','declined')),
  created_at       text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── NOTIFICATIONS ────────────────────────────────────────────────
create table if not exists notifications (
  id         text primary key default (lower(hex(randomblob(16)))),
  user_id    text not null references profiles(id) on delete cascade,
  title      text not null,
  message    text not null,
  type       text default 'info' check (type in ('info','success','warning','error')),
  is_read    integer default 0,
  link       text,
  created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── AUDIT LOGS ───────────────────────────────────────────────────
create table if not exists audit_logs (
  id           text primary key default (lower(hex(randomblob(16)))),
  performed_by text references profiles(id),
  action       text not null,
  entity_type  text not null,
  entity_id    text,
  old_data     text,
  new_data     text,
  created_at   text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- ── READINESS WEIGHTS ────────────────────────────────────────────
create table if not exists readiness_weights (
  id                   text primary key default (lower(hex(randomblob(16)))),
  academic_weight      real default 25,
  aptitude_weight      real default 20,
  programming_weight   real default 20,
  communication_weight real default 15,
  internship_weight    real default 10,
  projects_weight      real default 10,
  updated_at           text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_by           text references profiles(id)
);

-- ── INDEXES ──────────────────────────────────────────────────────
create index if not exists idx_students_profile_id on students(profile_id);
create index if not exists idx_attempts_student_id on assessment_attempts(student_id);
create index if not exists idx_results_student_id on assessment_results(student_id);
create index if not exists idx_jobs_company_id on jobs(company_id);
create index if not exists idx_matches_student_id on job_matches(student_id);
create index if not exists idx_apps_job_id on applications(job_id);
create index if not exists idx_interviews_company_id on interviews(company_id);
create index if not exists idx_pevents_attempt_id on proctoring_events(attempt_id);
create index if not exists idx_notifs_user_id on notifications(user_id);
