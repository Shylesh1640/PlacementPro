"""Student portal: onboarding, assessments, proctoring events, results, training, jobs, interviews."""
import io
import json

from flask import Blueprint, g, request, send_file

from ..auth import roles
from ..db import execute, get_db, get_setting, one, query
from ..services import delivery, exam, pipeline, reports
from ..services import students as student_svc
from ..services.notify import notify_admin
from ..services.resume import save_resume
from ..util import ApiError, body, loads, number, require, string_list

bp = Blueprint("student", __name__, url_prefix="/api/student")

ITEM_FIELDS = {"projects": ("title", "description", "tech"),
               "internships": ("company", "role", "duration", "description"),
               "certifications": ("name", "issuer", "year")}
REQUIRED_ITEM_FIELD = {"projects": "title", "internships": "company", "certifications": "name"}


def student(**kwargs):
    return roles("student", **kwargs)


def onboarded():
    return roles("student", allow_onboarding=False)


def pdf(data: bytes, name: str):
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=name)


def clean_items(kind, value):
    if not isinstance(value, list):
        raise ApiError(f"{kind.capitalize()} must be a list.")
    out = []
    for item in value[:15]:
        if not isinstance(item, dict):
            raise ApiError(f"Invalid entry in {kind}.")
        entry = {f: str(item.get(f) or "").strip()[:600] for f in ITEM_FIELDS[kind]}
        if any(entry.values()):
            if not entry[REQUIRED_ITEM_FIELD[kind]]:
                raise ApiError(f"Every entry in {kind} needs a {REQUIRED_ITEM_FIELD[kind]}.")
            out.append(entry)
    return out


def onboarding_payload(user_id):
    profile, onboarding = pipeline.student_record(user_id)
    onboarding.pop("resume_text", None)
    onboarding.pop("resume_path", None)
    return {"admin_fields": profile, "onboarding": onboarding}


@bp.get("/onboarding")
@student()
def get_onboarding():
    return onboarding_payload(g.user["id"])


@bp.put("/onboarding")
@student()
def save_onboarding():
    """Save-and-resume: any subset of the fields may be sent."""
    data, updates = body(), {}
    for key in ("skills", "preferred_roles"):
        if key in data:
            updates[key] = json.dumps(string_list(data[key]))
    for key in ITEM_FIELDS:
        if key in data:
            updates[key] = json.dumps(clean_items(key, data[key]))
    for key, host in (("github", "github.com"), ("linkedin", "linkedin.com")):
        if key in data:
            value = str(data[key] or "").strip()[:200]
            if value:
                bare = value.split("://")[-1]
                if not (bare.startswith(host + "/") or bare.startswith("www." + host + "/")):
                    raise ApiError(f"Enter a full {host} profile link.")
                value = "https://" + bare
            updates[key] = value or None
    if data.get("communication_rating") is not None:
        updates["communication_rating"] = number(data, "communication_rating", 1, 5, integer=True)
    if "step" in data:
        updates["step"] = number(data, "step", 0, 20, integer=True)
    if updates:
        sets = ", ".join(f"{k}=?" for k in updates)  # keys come from the fixed names above
        execute(f"UPDATE student_onboarding SET {sets}, updated_at=datetime('now') WHERE user_id=?",
                (*updates.values(), g.user["id"]))
    refresh_after_profile_change(g.user["id"])
    return onboarding_payload(g.user["id"])


def refresh_after_profile_change(user_id):
    if one("SELECT completed FROM student_onboarding WHERE user_id=?", (user_id,))["completed"]:
        if pipeline.update_readiness(user_id):
            pipeline.match_student(user_id)


@bp.post("/onboarding/resume")
@student()
def upload_resume():
    file = request.files.get("file")
    if not file:
        raise ApiError("Choose a file to upload.")
    stored, original, text = save_resume(file, g.user["id"])
    old = one("SELECT resume_path FROM student_onboarding WHERE user_id=?", (g.user["id"],))["resume_path"]
    execute("UPDATE student_onboarding SET resume_path=?, resume_name=?, resume_text=?, updated_at=datetime('now') "
            "WHERE user_id=?", (stored, original, text, g.user["id"]))
    if old:
        from .. import config
        (config.UPLOAD_DIR / old).unlink(missing_ok=True)
    refresh_after_profile_change(g.user["id"])
    return {"resume_name": original, "characters_read": len(text)}


ACADEMIC = ("register_no", "department", "semester", "cgpa", "tenth_pct", "twelfth_pct")


@bp.put("/details")
@student()
def save_details():
    """Mobile number (always) and, for a student who registered themselves, the academic details.
    Details entered by the placement office can only be changed by the placement office."""
    data = body()
    profile, onboarding = pipeline.student_record(g.user["id"])
    updates = {}
    if "phone" in data:
        updates["phone"] = delivery.valid_phone_input(data["phone"])
    if any(k in data for k in (*ACADEMIC, "backlogs")):
        if not profile["self_registered"] or onboarding["completed"]:
            raise ApiError("These details were entered by the placement office. Ask them to change them.", 403)
        merged = {**{k: profile[k] for k in (*ACADEMIC, "backlogs", "age")}, **data, "name": g.user["name"],
                  "phone": updates.get("phone", profile["phone"])}
        values, problems = student_svc.check(merged, creating=False, own_id=g.user["id"])
        if problems:
            raise ApiError(" ".join(problems))
        values.pop("name")
        updates.update(values)
    if updates:
        execute(f"UPDATE student_profiles SET {', '.join(f'{k}=?' for k in updates)} WHERE user_id=?",
                (*updates.values(), g.user["id"]))
    return onboarding_payload(g.user["id"])


@bp.post("/onboarding/complete")
@student()
def complete_onboarding():
    profile, onboarding = pipeline.student_record(g.user["id"])
    missing = []
    if any(profile[k] in (None, "") for k in ACADEMIC):
        missing.append("your academic details")
    if not profile["phone"]:
        missing.append("a mobile number")
    if not onboarding.get("resume_path"):
        missing.append("resume")
    if not onboarding.get("skills"):
        missing.append("at least one skill")
    if not onboarding.get("communication_rating"):
        missing.append("communication self-rating")
    if not onboarding.get("preferred_roles"):
        missing.append("at least one preferred role")
    if missing:
        raise ApiError("Still needed: " + ", ".join(missing) + ".")
    execute("UPDATE student_onboarding SET completed=1 WHERE user_id=?", (g.user["id"],))
    refresh_after_profile_change(g.user["id"])
    return {"profile_score": pipeline.current_profile_score(g.user["id"])}


@bp.get("/dashboard")
@onboarded()
def dashboard():
    uid = g.user["id"]
    latest = pipeline.latest_readiness(uid)
    gaps = query("SELECT * FROM skill_gaps WHERE user_id=? ORDER BY score DESC", (uid,))
    topics = [x for x in gaps if x["topic"]]
    done = pipeline.counted_attempts(uid)
    remaining = [c for c in pipeline.CATEGORIES if c not in done]
    rejected = query("SELECT m.review_note, j.title, c.name AS company_name FROM job_matches m "
                     "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id "
                     "WHERE m.user_id=? AND m.approval_status='rejected'", (uid,))
    steps = []
    if remaining:
        steps.append({"text": f"Take the {', '.join(remaining)} assessment(s)", "link": "/student/assessments"})
    if rejected:
        steps.append({"text": "Complete the recommended training, then re-assess", "link": "/student/training"})
    elif any(x["is_weak"] for x in gaps):
        steps.append({"text": "Work through the training videos for your weak topics", "link": "/student/training"})
    if latest and one("SELECT 1 FROM job_matches WHERE user_id=? AND eligible=1", (uid,)):
        steps.append({"text": "Review your job matches", "link": "/student/jobs"})
    return {
        "profile_score": pipeline.current_profile_score(uid),
        "readiness": latest,
        "remaining_assessments": remaining,
        "category_scores": {c: a["score"] for c, a in done.items()},
        "strengths": [x for x in topics if not x["is_weak"]][:5],
        "weaknesses": sorted((x for x in topics if x["is_weak"]), key=lambda x: x["score"])[:5],
        "next_steps": steps,
        "rejected": rejected,
    }


@bp.get("/profile-score")
@onboarded()
def get_profile_score():
    return pipeline.current_profile_score(g.user["id"])


@bp.get("/profile-score/report.pdf")
@onboarded()
def profile_report():
    return pdf(reports.profile_score_pdf(g.user["id"]), "profile-score-report.pdf")


@bp.get("/report.pdf")
@onboarded()
def full_report():
    return pdf(reports.student_pdf(g.user["id"]), "placement-report.pdf")


# ── Assessments and proctoring (steps 3-5) ──────────────────────────────────

def own_attempt(attempt_id):
    attempt = one("SELECT a.*, s.category, s.title FROM attempts a JOIN assessments s ON s.id=a.assessment_id "
                  "WHERE a.id=? AND a.user_id=?", (attempt_id, g.user["id"]))
    if not attempt:
        raise ApiError("Attempt not found.", 404)
    return attempt


def finish(attempt, auto):
    graded = exam.grade(attempt, auto)
    pipeline.after_assessment(g.user["id"])
    return graded


@bp.get("/assessments")
@onboarded()
def assessments():
    out = []
    for item in query("SELECT * FROM assessments WHERE active=1 ORDER BY id"):
        for stale in query("SELECT * FROM attempts WHERE user_id=? AND assessment_id=? AND status='in_progress'",
                           (g.user["id"], item["id"])):
            if exam.expired(stale):
                finish(stale, True)
        history = query("SELECT id, attempt_no, status, score, submitted_at, auto_submitted FROM attempts "
                        "WHERE user_id=? AND assessment_id=? ORDER BY attempt_no DESC", (g.user["id"], item["id"]))
        out.append({**item, "attempts": history})
    return {"assessments": out, "proctoring": get_setting("proctoring"),
            "score_policy": get_setting("assessment")["score_policy"]}


@bp.post("/assessments/<category>/start")
@onboarded()
def start(category):
    item = one("SELECT * FROM assessments WHERE category=? AND active=1", (category,))
    if not item:
        raise ApiError("That assessment is not available.", 404)
    camera = str((request.get_json(silent=True) or {}).get("camera") or "denied")
    if camera not in ("granted", "denied"):
        raise ApiError("Invalid camera state.")
    rules = get_setting("proctoring")
    if camera == "denied" and rules["camera_required"]:
        record_event({"id": None, "assessment_id": item["id"], "title": item["title"]}, "camera_denied")
        get_db().commit()  # keep the event although the request is refused
        raise ApiError("Camera access is required for this assessment. Allow the camera and try again.", 403,
                       code="camera_required")
    open_attempt = one("SELECT * FROM attempts WHERE user_id=? AND assessment_id=? AND status='in_progress'",
                       (g.user["id"], item["id"]))
    if open_attempt and not exam.expired(open_attempt):
        attempt_id = open_attempt["id"]
    else:
        if open_attempt:
            finish(open_attempt, True)
        if not one("SELECT 1 FROM questions WHERE category=? AND active=1", (category,)):
            raise ApiError("There are no questions in this category yet.")
        attempt_id = exam.start_attempt(g.user["id"], item)
    execute("UPDATE attempts SET camera_status=? WHERE id=?", (camera, attempt_id))
    if camera == "denied":
        record_event(own_attempt(attempt_id), "camera_denied")
    return {"attempt_id": attempt_id}


@bp.get("/attempts/<int:attempt_id>")
@onboarded()
def get_attempt(attempt_id):
    attempt = own_attempt(attempt_id)
    if attempt["status"] == "in_progress" and exam.expired(attempt):
        finish(attempt, True)
        attempt = own_attempt(attempt_id)
    meta = {k: attempt[k] for k in ("id", "status", "category", "title", "attempt_no", "started_at",
                                    "expires_at", "score", "camera_status", "auto_submitted")}
    if attempt["status"] == "submitted":
        return {"attempt": meta, "topic_scores": json.loads(attempt["topic_scores"])}
    seconds = max(0, int((exam.parse(attempt["expires_at"]) - exam.now()).total_seconds()))
    return {"attempt": meta, "questions": exam.paper_for(attempt), "seconds_left": seconds,
            "proctoring": get_setting("proctoring")}


@bp.put("/attempts/<int:attempt_id>/answers")
@onboarded()
def save(attempt_id):
    attempt = own_attempt(attempt_id)
    if attempt["status"] != "in_progress" or exam.expired(attempt):
        raise ApiError("This attempt is closed.", 409)
    answers = body().get("answers")
    if not isinstance(answers, dict):
        raise ApiError("Invalid answers.")
    exam.save_answers(attempt, answers)
    return {"saved": True}


@bp.post("/attempts/<int:attempt_id>/submit")
@onboarded()
def submit(attempt_id):
    attempt = own_attempt(attempt_id)
    if attempt["status"] != "in_progress":
        raise ApiError("This attempt has already been submitted.", 409)
    data = request.get_json(silent=True) or {}
    late = exam.expired(attempt)
    if not late and isinstance(data.get("answers"), dict):
        exam.save_answers(attempt, data["answers"])  # late answers are ignored, autosaved ones count
    graded = finish(attempt, late or bool(data.get("auto")))
    return {"score": graded["score"], "topic_scores": graded["topic_scores"]}


def record_event(attempt, event_type):
    """Time-stamp and store an integrity event; flag high-severity ones to the placement team."""
    rules = get_setting("proctoring")["rules"]
    rule = rules.get(event_type)
    if not rule:
        raise ApiError("Unknown event type.")
    if not rule["enabled"]:
        return
    first = not one("SELECT 1 FROM proctor_events WHERE attempt_id IS ? AND user_id=? AND type=?",
                    (attempt["id"], g.user["id"], event_type))
    execute("INSERT INTO proctor_events(user_id,assessment_id,attempt_id,type,timestamp,severity) "
            "VALUES(?,?,?,?,?,?)", (g.user["id"], attempt["assessment_id"], attempt["id"], event_type,
                                    exam.iso(exam.now()), rule["severity"]))
    if rule["severity"] == "high" and first:
        notify_admin("Proctoring alert",
                     f"{g.user['name']}: {event_type.replace('_', ' ')} during the {attempt['title']}.",
                     "/admin/proctoring")


@bp.post("/attempts/<int:attempt_id>/events")
@onboarded()
def add_event(attempt_id):
    attempt = own_attempt(attempt_id)
    if attempt["status"] != "in_progress":
        raise ApiError("This attempt is closed.", 409)
    if one("SELECT COUNT(*) AS n FROM proctor_events WHERE attempt_id=?", (attempt_id,))["n"] < 300:
        record_event(attempt, require(body(), "type", max_len=30))
    return {"recorded": True}


# ── Skill gaps, training, jobs, interviews (steps 8-9, 11, 14-15) ───────────

@bp.get("/skill-gaps")
@onboarded()
def skill_gaps():
    return {"gaps": query("SELECT category, topic, score, correct, total, is_weak FROM skill_gaps "
                          "WHERE user_id=? ORDER BY category, score", (g.user["id"],)),
            "threshold": get_setting("assessment")["gap_threshold"]}


@bp.get("/recommendations")
@onboarded()
def recommendations():
    return {"recommendations": query(
        "SELECT r.id, r.status, r.watched_at, l.category, l.topic, l.title, l.channel, l.youtube_id, l.band, "
        "s.score AS topic_score FROM recommendations r JOIN learning_resources l ON l.id=r.resource_id "
        "LEFT JOIN skill_gaps s ON s.user_id=r.user_id AND s.category=l.category AND s.topic=l.topic "
        "WHERE r.user_id=? AND r.active=1 ORDER BY r.priority, r.id", (g.user["id"],))}


@bp.post("/recommendations/<int:rec_id>/watched")
@onboarded()
def watched(rec_id):
    if not one("SELECT 1 FROM recommendations WHERE id=? AND user_id=?", (rec_id, g.user["id"])):
        raise ApiError("Recommendation not found.", 404)
    execute("UPDATE recommendations SET status='watched', watched_at=datetime('now') WHERE id=?", (rec_id,))
    return {"status": "watched"}


@bp.get("/jobs")
@onboarded()
def jobs():
    rows = query(
        "SELECT m.*, j.title, j.description, j.openings, c.name AS company_name, c.location "
        "FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id "
        "WHERE m.user_id=? AND (j.status='active' OR m.approval_status='approved') "
        "ORDER BY m.eligible DESC, m.match_score DESC", (g.user["id"],))
    for row in rows:
        loads(row, "eligibility_reasons", "matched_skills", "missing_skills")
        for private in ("reviewed_by", "interview_status_by", "connection_note"):
            row.pop(private, None)
    return {"matches": rows}


@bp.get("/interviews")
@onboarded()
def interviews():
    return {"interviews": query(
        "SELECT i.*, j.title AS role, c.name AS company_name FROM interviews i "
        "JOIN job_matches m ON m.id=i.match_id JOIN job_descriptions j ON j.id=m.job_id "
        "JOIN companies c ON c.id=j.company_id WHERE m.user_id=? ORDER BY i.date DESC, i.time DESC",
        (g.user["id"],))}
