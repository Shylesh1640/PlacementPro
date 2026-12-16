"""Administrator / Faculty / Placement Officer functions."""
import csv
import io
import json
import re
from datetime import date, time

from flask import Blueprint, g, request, send_file, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

from ml import readiness_model

from .. import config
from ..auth import check_password_strength, roles
from ..db import DEFAULT_SETTINGS, execute, get_db, get_setting, one, query, set_setting
from ..services import data_tools, matching, pipeline, reports
from ..services.notify import notify
from ..util import ApiError, body, loads, number, require, string_list, valid_email

bp = Blueprint("admin", __name__, url_prefix="/api/admin")

guard = roles("admin")


@bp.before_request
def only_admin():
    """Every route below is admin-only, even if a decorator were forgotten."""
    if request.method != "OPTIONS":
        guard(lambda: None)()


def pdf(data, name):
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=name)


def student_or_404(user_id):
    profile, onboarding = pipeline.student_record(user_id)
    if not profile:
        raise ApiError("Student not found.", 404)
    return profile, onboarding


# ── Data tools ──────────────────────────────────────────────────────────────

@bp.get("/data/choices")
def erase_choices():
    return {"choices": data_tools.choices()}


@bp.post("/data/erase")
def erase_data():
    data = body()
    if require(data, "confirm") != "ERASE":
        raise ApiError("Type ERASE to confirm.")
    if not check_password_hash(g.user["password_hash"], require(data, "password", strip=False)):
        raise ApiError("Your password is incorrect.", 403)
    return data_tools.erase(g.user["id"], string_list(data.get("items") or []))


@bp.post("/data/sample-companies")
def sample_companies():
    return data_tools.add_sample_companies(g.user["id"])


# ── Dashboard ───────────────────────────────────────────────────────────────

@bp.get("/dashboard")
def dashboard():
    count = lambda sql: one(sql)["n"]
    return {
        "counts": {
            "students": count("SELECT COUNT(*) n FROM users WHERE role='student'"),
            "pending_recruiters": count("SELECT COUNT(*) n FROM recruiter_profiles WHERE verification_status='pending'"),
            "active_jobs": count("SELECT COUNT(*) n FROM job_descriptions WHERE status='active'"),
            "pending_jobs": count("SELECT COUNT(*) n FROM job_descriptions WHERE status='pending'"),
            "pending_approvals": count("SELECT COUNT(*) n FROM job_matches WHERE eligible=1 AND approval_status='pending'"),
            "unreviewed_alerts": count("SELECT COUNT(*) n FROM proctor_events WHERE reviewed=0"),
            "scheduled_interviews": count("SELECT COUNT(*) n FROM interviews WHERE status='Scheduled'"),
            "placed": count("SELECT COUNT(DISTINCT m.user_id) n FROM interviews i JOIN job_matches m "
                            "ON m.id=i.match_id WHERE i.status='Selected'"),
        },
        "departments": reports.department_data()["departments"],
    }


# ── Students ────────────────────────────────────────────────────────────────

def student_fields(data):
    return {
        "register_no": require(data, "register_no", max_len=30),
        "department": require(data, "department", max_len=60),
        "semester": number(data, "semester", 1, 10, integer=True),
        "cgpa": number(data, "cgpa", 0, 10),
        "tenth_pct": number(data, "tenth_pct", 0, 100),
        "twelfth_pct": number(data, "twelfth_pct", 0, 100),
        "backlogs": number(data, "backlogs", 0, 60, integer=True, default=0),
        "phone": str(data.get("phone") or "").strip()[:20],
    }


def create_student(data):
    name, email = require(data, "name", max_len=100), require(data, "email", max_len=150)
    valid_email(email)
    password = require(data, "password", strip=False)
    check_password_strength(password)
    fields = student_fields(data)
    if one("SELECT 1 FROM users WHERE email=?", (email,)):
        raise ApiError(f"A user with email {email} already exists.", 409)
    if one("SELECT 1 FROM student_profiles WHERE register_no=?", (fields["register_no"],)):
        raise ApiError(f"Register number {fields['register_no']} already exists.", 409)
    uid = execute("INSERT INTO users(role,status,name,email,password_hash,must_change_password) "
                  "VALUES('student','active',?,?,?,1)", (name, email, generate_password_hash(password)))
    execute(f"INSERT INTO student_profiles(user_id,{','.join(fields)}) VALUES({','.join('?' * (len(fields) + 1))})",
            (uid, *fields.values()))
    execute("INSERT INTO student_onboarding(user_id) VALUES(?)", (uid,))
    return uid


@bp.get("/students")
def students():
    rows = query(
        "SELECT u.id, u.name, u.email, u.status, p.register_no, p.department, p.semester, p.cgpa, "
        "o.completed AS onboarding_completed, "
        "(SELECT final_score FROM readiness_scores r WHERE r.user_id=u.id ORDER BY id DESC LIMIT 1) AS score, "
        "(SELECT category FROM readiness_scores r WHERE r.user_id=u.id ORDER BY id DESC LIMIT 1) AS category "
        "FROM users u JOIN student_profiles p ON p.user_id=u.id JOIN student_onboarding o ON o.user_id=u.id "
        "ORDER BY p.department, p.register_no")
    return {"students": rows}


@bp.post("/students")
def add_student():
    return {"id": create_student(body())}, 201


CSV_COLUMNS = ["name", "email", "register_no", "department", "semester", "cgpa", "tenth_pct",
               "twelfth_pct", "backlogs", "phone", "password"]


@bp.post("/students/csv")
def add_students_csv():
    file = request.files.get("file")
    if not file or not file.filename.lower().endswith(".csv"):
        raise ApiError("Upload a .csv file.")
    raw = file.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ApiError("CSV is larger than 1 MB.")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error):
        raise ApiError("Save the file as UTF-8 CSV and try again.")
    missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or []) and c not in ("backlogs", "phone")]
    if missing:
        raise ApiError("Missing columns: " + ", ".join(missing))
    created, errors = 0, []
    for line, row in enumerate(rows[:500], start=2):
        try:
            create_student(row)
            created += 1
        except ApiError as exc:
            errors.append(f"Row {line}: {exc.message}")
    return {"created": created, "errors": errors}


@bp.get("/students/<int:user_id>")
def student_detail(user_id):
    profile, onboarding = student_or_404(user_id)
    onboarding.pop("resume_text", None)
    onboarding.pop("resume_path", None)
    return {
        "profile": profile, "onboarding": onboarding,
        "profile_score": pipeline.current_profile_score(user_id),
        "readiness": pipeline.latest_readiness(user_id),
        "attempts": query("SELECT a.id, s.category, a.attempt_no, a.score, a.status, a.submitted_at, "
                          "(SELECT COUNT(*) FROM proctor_events e WHERE e.attempt_id=a.id) AS alerts "
                          "FROM attempts a JOIN assessments s ON s.id=a.assessment_id WHERE a.user_id=? "
                          "ORDER BY a.id DESC", (user_id,)),
        "skill_gaps": query("SELECT * FROM skill_gaps WHERE user_id=? ORDER BY category, score", (user_id,)),
    }


@bp.put("/students/<int:user_id>")
def update_student(user_id):
    student_or_404(user_id)
    data = body()
    name = require(data, "name", max_len=100)
    fields = student_fields(data)
    if one("SELECT 1 FROM student_profiles WHERE register_no=? AND user_id<>?", (fields["register_no"], user_id)):
        raise ApiError("That register number belongs to another student.", 409)
    execute("UPDATE users SET name=? WHERE id=?", (name, user_id))
    execute(f"UPDATE student_profiles SET {', '.join(f'{k}=?' for k in fields)} WHERE user_id=?",
            (*fields.values(), user_id))
    if pipeline.update_readiness(user_id):
        pipeline.match_student(user_id)
    return {"updated": True}


@bp.delete("/students/<int:user_id>")
def delete_student(user_id):
    _, onboarding = student_or_404(user_id)
    if onboarding.get("resume_path"):
        (config.UPLOAD_DIR / onboarding["resume_path"]).unlink(missing_ok=True)
    execute("DELETE FROM users WHERE id=? AND role='student'", (user_id,))
    return {"deleted": True}


@bp.get("/students/<int:user_id>/resume")
def student_resume(user_id):
    _, onboarding = student_or_404(user_id)
    if not onboarding.get("resume_path"):
        raise ApiError("No resume uploaded.", 404)
    return send_from_directory(config.UPLOAD_DIR, onboarding["resume_path"], as_attachment=True,
                               download_name=onboarding["resume_name"])


@bp.get("/students/<int:user_id>/profile-score.pdf")
def student_profile_pdf(user_id):
    student_or_404(user_id)
    return pdf(reports.profile_score_pdf(user_id), f"profile-score-{user_id}.pdf")


@bp.get("/students/<int:user_id>/report.pdf")
def student_report_pdf(user_id):
    student_or_404(user_id)
    return pdf(reports.student_pdf(user_id), f"student-report-{user_id}.pdf")


# ── Permissions (role-based access) ─────────────────────────────────────────

@bp.get("/users")
def users():
    return {"users": query("SELECT id, name, email, role, status, must_change_password, created_at "
                           "FROM users ORDER BY role, name")}


@bp.post("/users/<int:user_id>/status")
def set_status(user_id):
    status = require(body(), "status")
    user = one("SELECT * FROM users WHERE id=?", (user_id,))
    if not user or user["role"] == "admin":
        raise ApiError("That account cannot be changed.", 400)
    if status not in ("active", "disabled"):
        raise ApiError("Status must be active or disabled.")
    if status == "active" and user["role"] == "recruiter":
        verification = one("SELECT verification_status v FROM recruiter_profiles WHERE user_id=?", (user_id,))["v"]
        status = {"approved": "active", "pending": "pending", "rejected": "rejected"}[verification]
    execute("UPDATE users SET status=?, token_version=token_version+1 WHERE id=?", (status, user_id))
    return {"status": status}


@bp.post("/users/<int:user_id>/reset-password")
def reset_password(user_id):
    password = require(body(), "password", strip=False)
    check_password_strength(password)
    user = one("SELECT * FROM users WHERE id=?", (user_id,))
    if not user or user["role"] == "admin":
        raise ApiError("Use Change password for this account.")
    execute("UPDATE users SET password_hash=?, must_change_password=1, token_version=token_version+1 WHERE id=?",
            (generate_password_hash(password), user_id))
    return {"reset": True}


# ── Recruiter verification ──────────────────────────────────────────────────

@bp.get("/recruiters")
def recruiters():
    return {"recruiters": query(
        "SELECT u.id, u.name, u.email, u.status, u.created_at, r.company_name, r.designation, r.phone, "
        "r.verification_status, r.verified_at FROM users u JOIN recruiter_profiles r ON r.user_id=u.id "
        "ORDER BY r.verification_status='pending' DESC, u.created_at DESC")}


@bp.post("/recruiters/<int:user_id>/<action>")
def verify_recruiter(user_id, action):
    if action not in ("approve", "reject"):
        raise ApiError("Unknown action.", 404)
    if not one("SELECT 1 FROM recruiter_profiles WHERE user_id=?", (user_id,)):
        raise ApiError("Recruiter not found.", 404)
    verdict, status = ("approved", "active") if action == "approve" else ("rejected", "rejected")
    execute("UPDATE recruiter_profiles SET verification_status=?, verified_by=?, verified_at=datetime('now') "
            "WHERE user_id=?", (verdict, g.user["id"], user_id))
    execute("UPDATE users SET status=? WHERE id=?", (status, user_id))
    notify(user_id, f"Account {verdict}", "You can now use recruiter features." if action == "approve"
           else "The placement office did not approve this account.", "/recruiter", email=True)
    return {"verification_status": verdict}


# ── Companies and job descriptions ──────────────────────────────────────────

def company_fields(data):
    fields = {"name": require(data, "name", max_len=120)}
    for key, limit in (("industry", 80), ("website", 200), ("location", 120), ("description", 3000)):
        fields[key] = str(data.get(key) or "").strip()[:limit]
    return fields


def job_fields(data):
    skills = string_list(data.get("required_skills") or [])
    if not skills:
        raise ApiError("List at least one required skill.")
    return {
        "title": require(data, "title", max_len=120),
        "description": require(data, "description", max_len=6000),
        "required_skills": json.dumps(skills),
        "min_readiness": number(data, "min_readiness", 0, 100, default=60),
        "min_cgpa": number(data, "min_cgpa", 0, 10, default=0),
        "max_backlogs": number(data, "max_backlogs", 0, 60, integer=True, default=0),
        "eligible_departments": json.dumps(string_list(data.get("eligible_departments") or [])),
        "openings": number(data, "openings", 1, 10000, integer=True, default=1),
    }


def insert(table, fields):
    return execute(f"INSERT INTO {table}({','.join(fields)}) VALUES({','.join('?' * len(fields))})",
                   tuple(fields.values()))


def update(table, row_id, fields):
    execute(f"UPDATE {table} SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), row_id))


def exists_or_404(table, row_id):
    if not one(f"SELECT 1 FROM {table} WHERE id=?", (row_id,)):
        raise ApiError("Not found.", 404)


@bp.get("/companies")
def companies():
    return {"companies": query("SELECT c.*, (SELECT COUNT(*) FROM job_descriptions j WHERE j.company_id=c.id) "
                               "AS job_count FROM companies c ORDER BY c.name")}


@bp.post("/companies")
def add_company():
    return {"id": insert("companies", {**company_fields(body()), "created_by": g.user["id"]})}, 201


@bp.put("/companies/<int:company_id>")
def edit_company(company_id):
    exists_or_404("companies", company_id)
    update("companies", company_id, company_fields(body()))
    return {"updated": True}


@bp.delete("/companies/<int:company_id>")
def delete_company(company_id):
    exists_or_404("companies", company_id)
    if one("SELECT 1 FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id "
           "WHERE j.company_id=? AND m.approval_status='approved'", (company_id,)):
        raise ApiError("This company has approved placements and cannot be deleted.", 409)
    execute("DELETE FROM companies WHERE id=?", (company_id,))
    return {"deleted": True}


@bp.get("/jobs")
def jobs():
    rows = query("SELECT j.*, c.name AS company_name, "
                 "(SELECT COUNT(*) FROM job_matches m WHERE m.job_id=j.id AND m.eligible=1) AS eligible_count "
                 "FROM job_descriptions j JOIN companies c ON c.id=j.company_id ORDER BY j.id DESC")
    return {"jobs": [loads(r, "required_skills", "eligible_departments") for r in rows]}


@bp.post("/jobs")
def add_job():
    data = body()
    company_id = number(data, "company_id", 1, 10**9, integer=True)
    exists_or_404("companies", company_id)
    job_id = insert("job_descriptions", {**job_fields(data), "company_id": company_id, "status": "active",
                                         "created_by": g.user["id"]})
    pipeline.match_job(job_id)
    return {"id": job_id}, 201


@bp.put("/jobs/<int:job_id>")
def edit_job(job_id):
    exists_or_404("job_descriptions", job_id)
    update("job_descriptions", job_id, job_fields(body()))
    pipeline.match_job(job_id)
    return {"updated": True}


@bp.post("/jobs/<int:job_id>/status")
def job_status(job_id):
    status = require(body(), "status")
    if status not in ("pending", "active", "closed"):
        raise ApiError("Invalid status.")
    job = one("SELECT * FROM job_descriptions WHERE id=?", (job_id,))
    if not job:
        raise ApiError("Not found.", 404)
    update("job_descriptions", job_id, {"status": status})
    if job["created_by"] and job["created_by"] != g.user["id"]:
        notify(job["created_by"], "Job description reviewed", f"{job['title']} is now {status}.", "/recruiter/jobs")
    pipeline.match_job(job_id)
    return {"status": status}


@bp.delete("/jobs/<int:job_id>")
def delete_job(job_id):
    exists_or_404("job_descriptions", job_id)
    if one("SELECT 1 FROM job_matches WHERE job_id=? AND approval_status='approved'", (job_id,)):
        raise ApiError("This job has approved students. Close it instead.", 409)
    execute("DELETE FROM job_descriptions WHERE id=?", (job_id,))
    return {"deleted": True}


# ── Question bank and assessment criteria ───────────────────────────────────

def question_fields(data):
    category, difficulty = require(data, "category"), require(data, "difficulty")
    answer = require(data, "answer").upper()
    if category not in pipeline.CATEGORIES or difficulty not in ("easy", "medium", "hard") \
            or answer not in ("A", "B", "C", "D"):
        raise ApiError("Check the category, difficulty and correct answer.")
    fields = {"category": category, "difficulty": difficulty, "answer": answer,
              "topic": require(data, "topic", max_len=60), "question": require(data, "question", max_len=2000)}
    for key in ("option_a", "option_b", "option_c", "option_d"):
        fields[key] = require(data, key, max_len=600)
    return fields


@bp.get("/questions")
def questions():
    where, args = ["1=1"], []
    for key in ("category", "topic", "difficulty", "source"):
        if request.args.get(key):
            where.append(f"{key}=?")
            args.append(request.args[key])
    if request.args.get("q"):
        where.append("question LIKE ?")
        args.append(f"%{request.args['q']}%")
    page = max(1, request.args.get("page", 1, type=int))
    clause = " AND ".join(where)
    return {
        "questions": query(f"SELECT * FROM questions WHERE {clause} ORDER BY id DESC LIMIT 25 OFFSET ?",
                           (*args, (page - 1) * 25)),
        "total": one(f"SELECT COUNT(*) n FROM questions WHERE {clause}", args)["n"],
        "topics": [r["topic"] for r in query("SELECT DISTINCT topic FROM questions ORDER BY topic")],
    }


@bp.post("/questions")
def add_question():
    return {"id": insert("questions", {**question_fields(body()), "source": "added"})}, 201


def editable_question(question_id):
    row = one("SELECT * FROM questions WHERE id=?", (question_id,))
    if not row:
        raise ApiError("Not found.", 404)
    if row["source"] == "original":
        raise ApiError("Original questions are protected. You can deactivate one, but not edit or delete it.", 409)
    if one("SELECT 1 FROM attempt_answers WHERE question_id=?", (question_id,)):
        raise ApiError("Students have already answered this question. Deactivate it and add a new one.", 409)
    return row


@bp.put("/questions/<int:question_id>")
def edit_question(question_id):
    editable_question(question_id)
    update("questions", question_id, question_fields(body()))
    return {"updated": True}


@bp.delete("/questions/<int:question_id>")
def delete_question(question_id):
    editable_question(question_id)
    execute("DELETE FROM questions WHERE id=?", (question_id,))
    return {"deleted": True}


@bp.post("/questions/<int:question_id>/active")
def toggle_question(question_id):
    exists_or_404("questions", question_id)
    update("questions", question_id, {"active": int(bool(body().get("active")))})
    return {"updated": True}


@bp.get("/assessments")
def assessments():
    return {"assessments": query("SELECT a.*, (SELECT COUNT(*) FROM questions q WHERE q.category=a.category "
                                 "AND q.active=1) AS bank_size FROM assessments a ORDER BY a.id")}


@bp.put("/assessments/<int:assessment_id>")
def edit_assessment(assessment_id):
    exists_or_404("assessments", assessment_id)
    data = body()
    update("assessments", assessment_id, {
        "title": require(data, "title", max_len=100),
        "duration_min": number(data, "duration_min", 1, 240, integer=True),
        "num_questions": number(data, "num_questions", 1, 100, integer=True),
        "active": int(bool(data.get("active")))})
    return {"updated": True}


@bp.get("/resources")
def resources():
    return {"resources": query("SELECT * FROM learning_resources ORDER BY category, topic, band")}


# ── Settings (criteria, proctoring rules, matching parameters, weights) ─────

def validate_like(value, template, path):
    """A setting must keep the shape and types of its default."""
    if isinstance(template, dict):
        if not isinstance(value, dict) or set(value) != set(template):
            raise ApiError(f"Invalid structure for {path}.")
        return {k: validate_like(value[k], template[k], f"{path}.{k}") for k in template}
    if isinstance(template, bool):
        if not isinstance(value, bool):
            raise ApiError(f"{path} must be true or false.")
        return value
    if isinstance(template, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000:
            raise ApiError(f"{path} must be a number between 0 and 1000.")
        return value
    if isinstance(template, list):
        return string_list(value)
    if not isinstance(value, str):
        raise ApiError(f"{path} must be text.")
    return value


def check_setting(key, value):
    if key == "readiness":
        if not value["ml_blend"] <= 1 or not value["needs_improvement_min"] < value["ready_min"] <= 100:
            raise ApiError("ML share must be 0-1 and the Ready line must be above the Needs Improvement line.")
    if key in ("profile_weights", "readiness"):
        weights = value if key == "profile_weights" else value["weights"]
        if sum(weights.values()) <= 0:
            raise ApiError("Weights must not all be zero.")
    if key == "assessment" and (value["score_policy"] not in ("best", "latest") or value["gap_threshold"] > 100):
        raise ApiError("Score policy must be best or latest, and the threshold at most 100.")
    if key == "proctoring":
        if any(r["severity"] not in ("low", "medium", "high") for r in value["rules"].values()):
            raise ApiError("Severity must be low, medium or high.")
    if key == "matching":
        if value["similarity_weight"] + value["skill_weight"] <= 0:
            raise ApiError("Matching weights must not both be zero.")
        if not set(value["eligible_categories"]) <= {"Ready", "Needs Improvement", "At Risk"}:
            raise ApiError("Unknown readiness category.")


@bp.get("/settings")
def settings():
    return {key: get_setting(key) for key in DEFAULT_SETTINGS}


@bp.put("/settings/<key>")
def save_setting(key):
    if key not in DEFAULT_SETTINGS:
        raise ApiError("Unknown setting.", 404)
    value = validate_like(body().get("value"), DEFAULT_SETTINGS[key], key)
    check_setting(key, value)
    set_setting(key, value)
    if key in ("readiness", "profile_weights", "assessment", "matching"):
        get_db().commit()
        for row in query("SELECT id FROM users WHERE role='student' AND status='active'"):
            if key == "assessment":
                pipeline.update_skill_gaps(row["id"])
                pipeline.update_recommendations(row["id"])
            if key != "matching":
                pipeline.update_readiness(row["id"])
            pipeline.match_student(row["id"])
    return {"value": value}


# ── Proctoring alerts review ────────────────────────────────────────────────

EVENT_SELECT = ("SELECT e.*, u.id AS user_id, u.name, p.register_no, p.department, s.title AS assessment, "
                "a.attempt_no FROM proctor_events e LEFT JOIN attempts a ON a.id=e.attempt_id "
                "JOIN users u ON u.id=e.user_id JOIN student_profiles p ON p.user_id=u.id "
                "JOIN assessments s ON s.id=e.assessment_id")


@bp.get("/proctoring/events")
def proctor_events():
    where, args = ["1=1"], []
    for key, column in (("type", "e.type"), ("severity", "e.severity"), ("department", "p.department"),
                        ("user_id", "u.id")):
        if request.args.get(key):
            where.append(f"{column}=?")
            args.append(request.args[key])
    if request.args.get("reviewed") in ("0", "1"):
        where.append("e.reviewed=?")
        args.append(int(request.args["reviewed"]))
    rows = query(f"{EVENT_SELECT} WHERE {' AND '.join(where)} ORDER BY e.id DESC LIMIT 300", args)
    return {"events": rows}


@bp.get("/proctoring/attempts/<int:attempt_id>")
def proctor_timeline(attempt_id):
    events = query(f"{EVENT_SELECT} WHERE e.attempt_id=? ORDER BY e.id", (attempt_id,))
    attempt = one("SELECT started_at, submitted_at, camera_status, score, status FROM attempts WHERE id=?",
                  (attempt_id,))
    if not attempt:
        raise ApiError("Not found.", 404)
    rules = get_setting("proctoring")
    points = sum(rules["rules"].get(e["type"], {}).get("weight", 0) for e in events)
    return {"attempt": attempt, "events": events, "integrity_points": points,
            "flagged": points >= rules["flag_points"]}


@bp.post("/proctoring/events/<int:event_id>/review")
def review_event(event_id):
    exists_or_404("proctor_events", event_id)
    note = str(body().get("note") or "")[:1000]
    execute("UPDATE proctor_events SET reviewed=1, reviewer_note=?, reviewed_by=?, reviewed_at=datetime('now') "
            "WHERE id=?", (note, g.user["id"], event_id))
    return {"reviewed": True}


# ── Placement review, company connection (steps 12-13) ──────────────────────

@bp.post("/matching/run")
def run_matching():
    pipeline.match_all()
    return {"eligible": one("SELECT COUNT(*) n FROM job_matches WHERE eligible=1")["n"],
            "model_available": matching.available()}


@bp.get("/matches")
def matches():
    status = request.args.get("status", "pending")
    rows = query(
        "SELECT m.*, u.name, p.register_no, p.department, p.cgpa, j.title, c.name AS company_name "
        "FROM job_matches m JOIN users u ON u.id=m.user_id JOIN student_profiles p ON p.user_id=u.id "
        "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id "
        "WHERE m.approval_status=? AND ((m.eligible=1 AND j.status='active') OR m.approval_status<>'pending') "
        "ORDER BY m.match_score DESC", (status,))
    for row in rows:
        loads(row, "eligibility_reasons", "matched_skills", "missing_skills")
        row["readiness"] = pipeline.latest_readiness(row["user_id"])
        row["alerts"] = query(
            "SELECT type, severity, COUNT(*) AS n, SUM(reviewed) AS reviewed FROM proctor_events "
            "WHERE user_id=? GROUP BY type, severity", (row["user_id"],))
    return {"matches": rows}


@bp.post("/matches/<int:match_id>/<action>")
def decide(match_id, action):
    if action not in ("approve", "reject"):
        raise ApiError("Unknown action.", 404)
    row = one("SELECT m.*, j.title, j.created_by, c.name AS company_name, u.name FROM job_matches m "
              "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id "
              "JOIN users u ON u.id=m.user_id WHERE m.id=?", (match_id,))
    if not row:
        raise ApiError("Match not found.", 404)
    if one("SELECT status FROM job_descriptions WHERE id=?", (row["job_id"],))["status"] != "active":
        raise ApiError("This job is not active.", 409)
    if row["approval_status"] != "pending":
        raise ApiError("This match has already been reviewed.", 409)
    note = str((request.get_json(silent=True) or {}).get("note") or "")[:1000]
    label = f"{row['title']} at {row['company_name']}"
    if action == "approve":
        if not row["eligible"]:
            raise ApiError("This student is not eligible for the job.", 409)
        execute("UPDATE job_matches SET approval_status='approved', reviewed_by=?, reviewed_at=datetime('now'), "
                "review_note=?, connected_at=datetime('now') WHERE id=?", (g.user["id"], note, match_id))
        notify(row["user_id"], "Placement approved", f"You are now connected to {label}.", "/student/jobs", email=True)
        for recruiter in query("SELECT r.user_id FROM recruiter_profiles r JOIN job_descriptions j "
                               "ON j.company_id=r.company_id WHERE j.id=? AND r.verification_status='approved'",
                               (row["job_id"],)):
            notify(recruiter["user_id"], "Candidate connected", f"{row['name']} for {row['title']}.",
                   "/recruiter/candidates")
    else:
        execute("UPDATE job_matches SET approval_status='rejected', reviewed_by=?, reviewed_at=datetime('now'), "
                "review_note=? WHERE id=?", (g.user["id"], note, match_id))
        pipeline.update_recommendations(row["user_id"], force=True)
        notify(row["user_id"], "Not approved yet: retrain and re-assess",
               f"{label} was not approved. {note} Watch the recommended training and retake the assessments.".strip(),
               "/student/training", email=True)
    return {"status": "approved" if action == "approve" else "rejected"}


# ── Interview scheduling and tracking (steps 14-15) ─────────────────────────

NEXT_STATUS = {"Scheduled": {"Completed", "Withdrawn"},
               "Completed": {"Selected", "Rejected", "Withdrawn"}}
INTERVIEW_SELECT = ("SELECT i.*, m.user_id, u.name, p.register_no, p.department, j.title AS role, "
                    "c.name AS company_name FROM interviews i JOIN job_matches m ON m.id=i.match_id "
                    "JOIN users u ON u.id=m.user_id JOIN student_profiles p ON p.user_id=u.id "
                    "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id")


def interview_fields(data):
    fields = {"round": require(data, "round", max_len=60), "date": require(data, "date", max_len=10),
              "time": require(data, "time", max_len=5), "mode": require(data, "mode"),
              "venue": str(data.get("venue") or "").strip()[:300]}
    try:
        when = date.fromisoformat(fields["date"])
        time.fromisoformat(fields["time"])
    except ValueError:
        raise ApiError("Enter a valid date and time.")
    if when < date.today():
        raise ApiError("The interview date is in the past.")
    if fields["mode"] not in ("Online", "Offline", "Telephonic"):
        raise ApiError("Mode must be Online, Offline or Telephonic.")
    return fields


def announce(interview_id, verb):
    row = one(f"{INTERVIEW_SELECT} WHERE i.id=?", (interview_id,))
    where = f" ({row['venue']})" if row["venue"] else ""
    notify(row["user_id"], f"Interview {verb}",
           f"{row['company_name']}, {row['role']}, {row['round']}: {row['date']} at {row['time']}, "
           f"{row['mode']}{where}.", "/student/interviews", email=True)


@bp.get("/interviews")
def interviews():
    return {
        "interviews": query(f"{INTERVIEW_SELECT} ORDER BY i.date DESC, i.time DESC"),
        "connected": query(
            "SELECT m.id AS match_id, u.name, p.register_no, j.title AS role, c.name AS company_name "
            "FROM job_matches m JOIN users u ON u.id=m.user_id JOIN student_profiles p ON p.user_id=u.id "
            "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id "
            "WHERE m.approval_status='approved' ORDER BY u.name"),
    }


@bp.post("/interviews")
def schedule():
    data = body()
    match_id = number(data, "match_id", 1, 10**9, integer=True)
    if not one("SELECT 1 FROM job_matches WHERE id=? AND approval_status='approved'", (match_id,)):
        raise ApiError("Only approved, connected students can be scheduled.", 409)
    if one("SELECT 1 FROM interviews WHERE match_id=? AND status='Scheduled'", (match_id,)):
        raise ApiError("This student already has a scheduled interview for that job.", 409)
    if one("SELECT 1 FROM interviews WHERE match_id=? AND status IN ('Selected','Rejected','Withdrawn')", (match_id,)):
        raise ApiError("The outcome for this application has already been recorded.", 409)
    interview_id = insert("interviews", {**interview_fields(data), "match_id": match_id})
    announce(interview_id, "scheduled")
    return {"id": interview_id}, 201


@bp.put("/interviews/<int:interview_id>")
def reschedule(interview_id):
    row = one("SELECT * FROM interviews WHERE id=?", (interview_id,))
    if not row or row["status"] != "Scheduled":
        raise ApiError("Only a scheduled interview can be changed.", 409)
    update("interviews", interview_id, interview_fields(body()))
    announce(interview_id, "rescheduled")
    return {"updated": True}


@bp.post("/interviews/<int:interview_id>/status")
def interview_status(interview_id):
    data = body()
    status = require(data, "status")
    row = one(f"{INTERVIEW_SELECT} WHERE i.id=?", (interview_id,))
    if not row:
        raise ApiError("Not found.", 404)
    if status not in NEXT_STATUS.get(row["status"], set()):
        raise ApiError(f"Cannot move from {row['status']} to {status}.", 409)
    execute("UPDATE interviews SET status=?, outcome=?, updated_at=datetime('now') WHERE id=?",
            (status, str(data.get("outcome") or row["outcome"] or "")[:1000], interview_id))
    notify(row["user_id"], f"Interview {status.lower()}",
           f"{row['company_name']}, {row['role']}, {row['round']}: {status}.", "/student/interviews", email=True)
    return {"status": status}


# ── Reports and analytics (step 16) ─────────────────────────────────────────

@bp.get("/reports/departments")
def department_report():
    return reports.department_data(request.args.get("department"))


@bp.get("/reports/departments.csv")
def department_csv():
    return send_file(io.BytesIO(reports.department_csv(request.args.get("department"))),
                     mimetype="text/csv", as_attachment=True, download_name="department-report.csv")


@bp.get("/reports/departments.pdf")
def department_pdf():
    return pdf(reports.department_pdf(request.args.get("department")), "department-report.pdf")


# ── Readiness model (M1) ────────────────────────────────────────────────────

def validated_outcomes():
    """Training rows from recorded placement outcomes: these are the institution's validated data."""
    X, y = [], []
    for row in query("SELECT m.user_id, MAX(i.status='Selected') AS placed FROM interviews i "
                     "JOIN job_matches m ON m.id=i.match_id WHERE i.status IN ('Selected','Rejected') "
                     "GROUP BY m.user_id"):
        score = pipeline.latest_readiness(row["user_id"])
        if score:
            profile, onboarding = pipeline.student_record(row["user_id"])
            X.append(readiness_model.student_features(profile, score["aptitude"],
                                                      len(onboarding.get("internships") or [])))
            y.append(row["placed"])
    return X, y


@bp.get("/model")
def model_info():
    path = readiness_model.ARTIFACTS / "metrics.json"
    return {"metrics": json.loads(path.read_text(encoding="utf-8")) if path.exists() else None,
            "validated_outcomes": len(validated_outcomes()[1]),
            "matching_model": matching.available(),
            "charts": sorted(p.name for p in readiness_model.ARTIFACTS.glob("*.png"))}


@bp.get("/model/charts/<name>")
def model_chart(name):
    if not re.fullmatch(r"[a-z_]+\.png", name):
        raise ApiError("Not found.", 404)
    return send_from_directory(readiness_model.ARTIFACTS, name)


@bp.post("/model/retrain")
def retrain():
    if not readiness_model.PUBLIC_CSV.exists():
        raise ApiError("The public dataset is missing. Run npm run setup.", 409)
    X, y = validated_outcomes()
    file = request.files.get("file")
    if file and file.filename:
        raw = file.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024 or not file.filename.lower().endswith(".csv"):
            raise ApiError("Upload a CSV of at most 1 MB.")
        try:
            tmp = config.DATA_DIR / "validated_upload.csv"
            tmp.write_bytes(raw)
            extra_X, extra_y = readiness_model.read_csv(tmp)
            tmp.unlink()
        except (KeyError, ValueError, UnicodeDecodeError):
            raise ApiError("The CSV needs numeric columns ssc_p, hsc_p, degree_p, etest_p, plus workex and status.")
        if any(not all(0 <= v <= 100 for v in row) for row in extra_X):
            raise ApiError("Percentages must be between 0 and 100.")
        X, y = X + extra_X, y + extra_y
    if not y:
        raise ApiError("There is no validated data yet: record interview outcomes or upload a CSV.", 409)
    metrics = readiness_model.train(X, y)
    for row in query("SELECT id FROM users WHERE role='student' AND status='active'"):
        pipeline.update_readiness(row["id"])
    return {"metrics": metrics}
