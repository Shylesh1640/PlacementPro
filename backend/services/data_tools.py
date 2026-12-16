"""Admin data tools: erase chosen data, and load sample companies."""
import json
from datetime import datetime

from .. import config
from ..db import (ASSESSMENTS, DEFAULT_SETTINGS, connect, execute, get_db, load_json, one, query,
                  seed_questions, set_setting)
from ..util import ApiError
from . import pipeline


# What the admin can choose to erase. `needs` are choices that must be ticked together with it.
CHOICES = {
    "students": {"label": "Student accounts", "count": "student_profiles",
                 "detail": "Also their profiles, resumes, test results, matches and interviews", "needs": []},
    "results": {"label": "Test results and proctoring logs", "count": "attempts",
                "detail": "Attempts, scores, skill gaps, training and unapproved matches. Accounts stay",
                "needs": []},
    "placements": {"label": "Job matches and interviews", "count": "job_matches",
                   "detail": "Approvals, company connections, interview records and outcomes", "needs": []},
    "recruiters": {"label": "Recruiter accounts", "count": "recruiter_profiles",
                   "detail": "Their companies and jobs stay unless ticked below", "needs": []},
    "companies": {"label": "Companies and jobs", "count": "job_descriptions",
                  "detail": "Also every match and interview for those jobs", "needs": []},
    "questions": {"label": "Question bank changes", "count": "questions",
                  "detail": "Removes questions you added and restores the original set", "needs": ["results"]},
    "notifications": {"label": "Notifications", "count": "notifications",
                      "detail": "Everyone's notification list", "needs": []},
    "settings": {"label": "Settings and assessment criteria", "count": "settings",
                 "detail": "Back to the default weights, rules and thresholds", "needs": []},
}


def choices() -> list:
    return [{"key": key, "label": c["label"], "detail": c["detail"], "needs": c["needs"],
             # A total would mislead for these two: they are restored to defaults, not emptied.
             "count": None if key in ("questions", "settings") else one(f"SELECT COUNT(*) n FROM {c['count']}")["n"]}
            for key, c in CHOICES.items()]


def _backup() -> str:
    backup_dir = config.DATA_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"before-erase-{datetime.now():%Y%m%d-%H%M%S}.db"
    db, target = get_db(), connect(backup)
    db.commit()
    db.backup(target)
    target.close()
    return backup.name


def erase(admin_id: int, items: list) -> dict:
    """Erase only the chosen groups of data. The admin account and training videos are never removed.
    A copy of the database is saved first."""
    chosen = set(items)
    if not chosen:
        raise ApiError("Tick at least one thing to erase.")
    if chosen - set(CHOICES):
        raise ApiError("Unknown item to erase.")
    for key in chosen:
        missing = [CHOICES[n]["label"] for n in CHOICES[key]["needs"] if n not in chosen and "students" not in chosen]
        if missing:
            raise ApiError(f"To erase '{CHOICES[key]['label']}' you must also erase: {', '.join(missing)}.")
    backup = _backup()
    db = get_db()

    resumes = []
    if "students" in chosen:
        resumes = [r["resume_path"] for r in query("SELECT resume_path FROM student_onboarding "
                                                   "WHERE resume_path IS NOT NULL")]
        execute("DELETE FROM users WHERE role='student'")        # cascades to all their records
    if "results" in chosen:
        for table in ("proctor_events", "attempts", "readiness_scores", "skill_gaps", "recommendations"):
            execute(f"DELETE FROM {table}")
        execute("DELETE FROM job_matches WHERE approval_status<>'approved'")
    if "placements" in chosen:
        execute("DELETE FROM job_matches")                       # cascades to interviews
    if "recruiters" in chosen:
        execute("DELETE FROM users WHERE role='recruiter'")
    if "companies" in chosen:
        execute("DELETE FROM companies")                         # cascades to jobs, matches, interviews
    if "questions" in chosen:
        execute("DELETE FROM questions")
        seed_questions(db)
    if "notifications" in chosen:
        execute("DELETE FROM notifications")
    if "settings" in chosen:
        execute("DELETE FROM settings")
        for key, value in DEFAULT_SETTINGS.items():
            set_setting(key, value)
        for category, title, minutes, count in ASSESSMENTS:
            execute("UPDATE assessments SET title=?, duration_min=?, num_questions=?, active=1 WHERE category=?",
                    (title, minutes, count, category))
    db.commit()
    for name in resumes:
        (config.UPLOAD_DIR / name).unlink(missing_ok=True)
    return {"erased": [CHOICES[k]["label"] for k in CHOICES if k in chosen], "backup": backup}


def add_sample_companies(admin_id: int) -> dict:
    """Add the fictional sample companies and their jobs. Companies that already exist are skipped."""
    companies = jobs = 0
    for company in load_json("sample_companies.json"):
        if one("SELECT 1 FROM companies WHERE name=? COLLATE NOCASE", (company["name"],)):
            continue
        company_id = execute(
            "INSERT INTO companies(name,industry,website,location,description,created_by) VALUES(?,?,?,?,?,?)",
            (company["name"], company["industry"], company["website"], company["location"],
             company["description"], admin_id))
        companies += 1
        for job in company["jobs"]:
            execute("INSERT INTO job_descriptions(company_id,title,description,required_skills,min_readiness,"
                    "min_cgpa,max_backlogs,openings,status,created_by) VALUES(?,?,?,?,?,?,?,?,'active',?)",
                    (company_id, job["title"], job["description"], json.dumps(job["required_skills"]),
                     job["min_readiness"], job["min_cgpa"], job.get("max_backlogs", 0), job["openings"], admin_id))
            jobs += 1
    if jobs:
        pipeline.match_all()
    return {"companies": companies, "jobs": jobs}
