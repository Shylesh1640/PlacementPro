"""Recruiter portal. Every route except /status requires an approved (active) account."""
from flask import Blueprint, g, request, send_from_directory

from .. import config
from ..auth import roles
from ..db import execute, one, query
from ..services import interviews as interview_svc
from ..services import pipeline
from ..services.notify import notify, notify_admin
from ..util import ApiError, body, loads, number, require
from .admin import company_fields, insert, job_fields, update

bp = Blueprint("recruiter", __name__, url_prefix="/api/recruiter")


def me():
    return one("SELECT * FROM recruiter_profiles WHERE user_id=?", (g.user["id"],))


@bp.get("/status")
@roles("recruiter", allow_unverified=True)
def status():
    row = me()
    return {"verification_status": row["verification_status"], "company_name": row["company_name"]}


@bp.get("/dashboard")
@roles("recruiter")
def dashboard():
    company_id = me()["company_id"]
    company = one("SELECT * FROM companies WHERE id=?", (company_id,)) if company_id else None
    count = lambda sql: one(sql, (company_id,))["n"]
    return {"company": company, "company_name": me()["company_name"], "counts": {
        "jobs": count("SELECT COUNT(*) n FROM job_descriptions WHERE company_id=?"),
        "requests": count("SELECT COUNT(*) n FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id "
                          "WHERE j.company_id=? AND m.connection_status='requested'"),
        "candidates": count("SELECT COUNT(*) n FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id "
                            "WHERE j.company_id=? AND m.connection_status='accepted'"),
        "interviews": count("SELECT COUNT(*) n FROM interviews i JOIN job_matches m ON m.id=i.match_id "
                            "JOIN job_descriptions j ON j.id=m.job_id WHERE j.company_id=?")}}


@bp.put("/company")
@roles("recruiter")
def save_company():
    fields = company_fields(body())
    company_id = me()["company_id"]
    if company_id:
        update("companies", company_id, fields)
    else:
        company_id = insert("companies", {**fields, "created_by": g.user["id"]})
        execute("UPDATE recruiter_profiles SET company_id=?, company_name=? WHERE user_id=?",
                (company_id, fields["name"], g.user["id"]))
    notify_admin("Company profile submitted", f"{fields['name']} updated its company profile.", "/admin/companies")
    return {"company_id": company_id}


@bp.get("/jobs")
@roles("recruiter")
def jobs():
    rows = query("SELECT * FROM job_descriptions WHERE company_id=? ORDER BY id DESC", (me()["company_id"],))
    return {"jobs": [loads(r, "required_skills", "eligible_departments") for r in rows]}


@bp.post("/jobs")
@roles("recruiter")
def add_job():
    company_id = me()["company_id"]
    if not company_id:
        raise ApiError("Save your company profile first.", 409)
    fields = job_fields(body())
    job_id = insert("job_descriptions", {**fields, "company_id": company_id, "status": "pending",
                                         "created_by": g.user["id"]})
    notify_admin("Job description to review", fields["title"], "/admin/jobs")
    return {"id": job_id}, 201


@bp.put("/jobs/<int:job_id>")
@roles("recruiter")
def edit_job(job_id):
    job = one("SELECT * FROM job_descriptions WHERE id=? AND company_id=?", (job_id, me()["company_id"]))
    if not job:
        raise ApiError("Job not found.", 404)
    # Any edit goes back to the administrator for review.
    update("job_descriptions", job_id, {**job_fields(body()), "status": "pending"})
    notify_admin("Job description changed", job["title"], "/admin/jobs")
    return {"updated": True}


CANDIDATE_SELECT = (
    "SELECT m.id AS match_id, m.user_id, u.name, p.register_no, p.department, p.cgpa, j.title, m.match_score, "
    "m.matched_skills, m.missing_skills, m.connection_status, m.connection_at, m.connected_at, m.interview_status, "
    "m.reviewed_at, (SELECT category FROM readiness_scores r WHERE r.user_id=u.id ORDER BY id DESC LIMIT 1) AS readiness "
    "FROM job_matches m JOIN users u ON u.id=m.user_id JOIN student_profiles p ON p.user_id=u.id "
    "JOIN job_descriptions j ON j.id=m.job_id WHERE j.company_id=? AND m.approval_status='approved' ")


def own_connection(match_id: int, accepted=True) -> dict:
    """A connection belonging to this recruiter's company (404 otherwise, so other companies' students stay hidden)."""
    row = one("SELECT m.*, j.company_id FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id "
              "WHERE m.id=? AND j.company_id=? AND m.approval_status='approved'", (match_id, me()["company_id"]))
    if not row:
        raise ApiError("Candidate not found.", 404)
    if accepted and row["connection_status"] != "accepted":
        raise ApiError("Accept the connection first.", 409)
    return row


@bp.get("/requests")
@roles("recruiter")
def requests():
    """Students the placement office connected to this company, waiting for an answer."""
    rows = query(CANDIDATE_SELECT + "AND m.connection_status='requested' ORDER BY m.reviewed_at DESC", (me()["company_id"],))
    return {"requests": [loads(r, "matched_skills", "missing_skills") for r in rows]}


@bp.post("/requests/<int:match_id>/<action>")
@roles("recruiter")
def answer_request(match_id, action):
    if action not in ("accept", "reject"):
        raise ApiError("Unknown action.", 404)
    row = own_connection(match_id, accepted=False)
    if row["connection_status"] != "requested":
        raise ApiError(f"This request was already answered ({row['connection_status']}).", 409)
    note = str((request.get_json(silent=True) or {}).get("note") or "")[:500]
    new = "accepted" if action == "accept" else "rejected"
    execute("UPDATE job_matches SET connection_status=?, connection_note=?, connection_at=datetime('now'), "
            "connected_at=CASE WHEN ?='accepted' THEN datetime('now') END WHERE id=?", (new, note, new, match_id))
    interview_svc.history(match_id, "connection", "requested", new, g.user["id"], note or None)
    ctx = interview_svc.context(match_id)
    label = f"{ctx['role']} at {ctx['company_name']}"
    notify_admin(f"Connection {new} by recruiter",
                 f"Student: {ctx['name']} (Student ID: {interview_svc.student_id(ctx)}) | Recruiter: {g.user['name']} "
                 f"({ctx['company_name']}) | Connection: {new}" + (f" | Note: {note}" if note else ""), "/admin/approvals")
    notify(ctx["user_id"], "Company accepted your connection" if new == "accepted" else "Company declined the connection",
           f"{label}: " + ("you are now connected. An interview may be scheduled." if new == "accepted"
                           else "the company did not accept this connection."), "/student/jobs", email=True)
    return {"connection_status": new}


@bp.get("/candidates")
@roles("recruiter")
def candidates():
    """Only students this recruiter has accepted."""
    rows = query(CANDIDATE_SELECT + "AND m.connection_status='accepted' ORDER BY m.connected_at DESC",
                 (me()["company_id"],))
    for row in rows:
        row["latest_interview"] = one("SELECT id, round, date, time, mode, status FROM interviews WHERE match_id=? "
                                      "ORDER BY id DESC LIMIT 1", (row["match_id"],))
    return {"candidates": [loads(r, "matched_skills", "missing_skills") for r in rows]}


@bp.get("/candidates/<int:match_id>")
@roles("recruiter")
def candidate_profile(match_id):
    """The profile a recruiter reviews before deciding. Passwords and account details are never included."""
    row = own_connection(match_id)
    profile, onboarding = pipeline.student_record(row["user_id"])
    user = one("SELECT name, email FROM users WHERE id=?", (row["user_id"],))
    readiness = pipeline.latest_readiness(row["user_id"])
    return {
        "match_id": match_id, "name": user["name"], "email": user["email"], "phone": profile["phone"],
        "department": profile["department"], "semester": profile["semester"], "cgpa": profile["cgpa"],
        "tenth_pct": profile["tenth_pct"], "twelfth_pct": profile["twelfth_pct"], "backlogs": profile["backlogs"],
        "skills": onboarding["skills"], "projects": onboarding["projects"], "internships": onboarding["internships"],
        "certifications": onboarding["certifications"], "github": onboarding["github"],
        "linkedin": onboarding["linkedin"], "has_resume": bool(onboarding.get("resume_path")),
        "readiness": readiness and {"score": readiness["final_score"], "category": readiness["category"]},
        "match_score": row["match_score"], "matched_skills": loads(row, "matched_skills")["matched_skills"],
        "missing_skills": loads(row, "missing_skills")["missing_skills"], "interview_status": row["interview_status"],
        "history": query("SELECT h.kind, h.old_status, h.new_status, h.note, h.changed_at, u.name AS changed_by "
                         "FROM status_history h LEFT JOIN users u ON u.id=h.changed_by WHERE h.match_id=? "
                         "ORDER BY h.id", (match_id,)),
        "interviews": query("SELECT * FROM interviews WHERE match_id=? ORDER BY id DESC", (match_id,)),
    }


@bp.get("/candidates/<int:match_id>/resume")
@roles("recruiter")
def candidate_resume(match_id):
    row = own_connection(match_id)
    _, onboarding = pipeline.student_record(row["user_id"])
    if not onboarding.get("resume_path"):
        raise ApiError("No resume uploaded.", 404)
    return send_from_directory(config.UPLOAD_DIR, onboarding["resume_path"], as_attachment=True,
                               download_name=onboarding["resume_name"])


@bp.post("/candidates/<int:match_id>/status")
@roles("recruiter")
def candidate_status(match_id):
    """Interview Selected / Interview Rejected. The admin is notified automatically."""
    own_connection(match_id)
    data = body()
    status = require(data, "status")
    changed = interview_svc.set_match_status(match_id, status, g.user, str(data.get("note") or "")[:500])
    return {"status": status, "changed": changed}


@bp.get("/interviews")
@roles("recruiter")
def interviews():
    return {"interviews": query(
        "SELECT i.*, u.name, j.title AS role, m.interview_status FROM interviews i JOIN job_matches m ON m.id=i.match_id "
        "JOIN users u ON u.id=m.user_id JOIN job_descriptions j ON j.id=m.job_id WHERE j.company_id=? "
        "ORDER BY i.date DESC, i.time DESC", (me()["company_id"],))}


@bp.post("/interviews")
@roles("recruiter")
def schedule_interview():
    data = body()
    match_id = number(data, "match_id", 1, 10**9, integer=True)
    own_connection(match_id)
    return {"id": interview_svc.create(match_id, data, g.user)}, 201


@bp.put("/interviews/<int:interview_id>")
@roles("recruiter")
def reschedule_interview(interview_id):
    row = one("SELECT i.match_id FROM interviews i WHERE i.id=?", (interview_id,))
    if not row:
        raise ApiError("Interview not found.", 404)
    own_connection(row["match_id"])
    interview_svc.reschedule(interview_id, body(), g.user)
    return {"updated": True}
