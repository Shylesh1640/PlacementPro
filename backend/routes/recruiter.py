"""Recruiter portal. Every route except /status requires an approved (active) account."""
from flask import Blueprint, g

from ..auth import roles
from ..db import execute, one, query
from ..services.notify import notify_admin
from ..util import ApiError, body, loads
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
        "candidates": count("SELECT COUNT(*) n FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id "
                            "WHERE j.company_id=? AND m.approval_status='approved'"),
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


@bp.get("/candidates")
@roles("recruiter")
def candidates():
    """Only students the placement team has approved and connected to this company."""
    rows = query(
        "SELECT m.id AS match_id, u.name, u.email, p.department, p.cgpa, j.title, m.match_score, "
        "m.matched_skills, m.missing_skills, m.connected_at, "
        "(SELECT category FROM readiness_scores r WHERE r.user_id=u.id ORDER BY id DESC LIMIT 1) AS readiness "
        "FROM job_matches m JOIN users u ON u.id=m.user_id JOIN student_profiles p ON p.user_id=u.id "
        "JOIN job_descriptions j ON j.id=m.job_id WHERE j.company_id=? AND m.approval_status='approved' "
        "ORDER BY m.connected_at DESC", (me()["company_id"],))
    return {"candidates": [loads(r, "matched_skills", "missing_skills") for r in rows]}


@bp.get("/interviews")
@roles("recruiter")
def interviews():
    return {"interviews": query(
        "SELECT i.*, u.name, j.title AS role FROM interviews i JOIN job_matches m ON m.id=i.match_id "
        "JOIN users u ON u.id=m.user_id JOIN job_descriptions j ON j.id=m.job_id WHERE j.company_id=? "
        "ORDER BY i.date DESC, i.time DESC", (me()["company_id"],))}
