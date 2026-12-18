"""Interview scheduling, status changes and the notifications they trigger.

Used by both the admin and the recruiter routes, so the rules (and the messages) are identical.
"""
import hashlib
from datetime import date, datetime, time

from ..db import execute, one, query
from ..util import ApiError, require
from . import delivery
from .notify import notify, notify_admin

MODES = ("Online", "Offline", "Telephonic")
LABEL = {"Selected": "Interview Selected", "Rejected": "Interview Rejected"}


def student_id(row: dict) -> str:
    return row.get("register_no") or f"ID-{row['user_id']}"


def context(match_id: int) -> dict:
    """Everything a message about a connection needs. Contact details are used only to send, never returned."""
    row = one(
        "SELECT m.*, u.name, u.email, p.register_no, p.phone, j.title AS role, j.company_id, c.name AS company_name "
        "FROM job_matches m JOIN users u ON u.id=m.user_id JOIN student_profiles p ON p.user_id=m.user_id "
        "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id WHERE m.id=?", (match_id,))
    if not row:
        raise ApiError("Connection not found.", 404)
    return row


def history(match_id, kind, old, new, by, note=None, interview_id=None):
    execute("INSERT INTO status_history(match_id,interview_id,kind,old_status,new_status,note,changed_by) "
            "VALUES(?,?,?,?,?,?,?)", (match_id, interview_id, kind, old, new, note, by))


def fields(data: dict) -> dict:
    out = {"round": require(data, "round", max_len=60), "date": require(data, "date", max_len=10),
           "time": require(data, "time", max_len=5), "mode": require(data, "mode"),
           "venue": str(data.get("venue") or "").strip()[:300],
           "instructions": str(data.get("instructions") or "").strip()[:1000]}
    try:
        when = date.fromisoformat(out["date"])
        time.fromisoformat(out["time"])
    except ValueError:
        raise ApiError("Enter a valid date and time.")
    if when < date.today():
        raise ApiError("The interview date is in the past.")
    if out["mode"] not in MODES:
        raise ApiError("Mode must be Online, Offline or Telephonic.")
    return out


def _nice_date(value: str) -> str:
    return date.fromisoformat(value).strftime("%A, %d %B %Y")


def _short_date(value: str) -> str:
    return date.fromisoformat(value).strftime("%d %b %Y")


def _nice_time(value: str) -> str:
    return time.fromisoformat(value).strftime("%I:%M %p").lstrip("0")


def announce(interview_id: int, verb: str, scheduled_by: dict | None):
    """In-app notice, plus one email and one SMS per scheduling event."""
    row = one("SELECT i.*, m.user_id FROM interviews i JOIN job_matches m ON m.id=i.match_id WHERE i.id=?",
              (interview_id,))
    ctx = context(row["match_id"])
    recruiter = f"{scheduled_by['name']} ({ctx['company_name']})" if scheduled_by and scheduled_by["role"] == "recruiter" \
        else f"{ctx['company_name']} (via the placement office)"
    where = row["venue"] or "To be shared separately"
    notify(ctx["user_id"], f"Interview {verb}",
           f"{ctx['company_name']}, {ctx['role']}, {row['round']}: {row['date']} at {row['time']}, "
           f"{row['mode']}{' (' + row['venue'] + ')' if row['venue'] else ''}.", "/student/interviews")

    email_body = "\n".join([
        f"Dear {ctx['name']},", "", f"An interview has been {verb} for you.", "",
        f"Company:         {ctx['company_name']}", f"Recruiter:       {recruiter}",
        f"Job role:        {ctx['role']}", f"Round:           {row['round']}",
        f"Date:            {_nice_date(row['date'])}", f"Time:            {_nice_time(row['time'])}",
        f"Mode:            {row['mode']}", f"Location / link: {where}",
        f"Instructions:    {row['instructions'] or 'None'}", "",
        "Please be on time, and carry or keep ready your resume and a photo ID.", "",
        "Regards,", "Student Placement Management System", "Sri Balaji Polytechnic College"])
    sms_body = (f"Student Placement System: Interview {verb} - {ctx['company_name']}, {ctx['role']} ({row['round']}). "
                f"{_short_date(row['date'])} {_nice_time(row['time'])}, {row['mode']}. {where[:80]}. Details sent to your email.")
    event = hashlib.sha1("|".join(str(row[k]) for k in
                                  ("round", "date", "time", "mode", "venue", "instructions")).encode()).hexdigest()[:16]
    subject = f"Interview {verb}: {ctx['role']} at {ctx['company_name']} on {row['date']}"
    for channel, recipient, subj, body in (("email", ctx["email"], subject, email_body),
                                           ("sms", delivery.normalize_phone(ctx["phone"]), None, sms_body)):
        delivery.queue("interview", channel, recipient, body, subject=subj, user_id=ctx["user_id"],
                       interview_id=interview_id, dedupe_key=f"interview:{interview_id}:{verb}:{event}:{channel}")


def create(match_id: int, data: dict, by: dict) -> int:
    ctx = context(match_id)
    if ctx["connection_status"] != "accepted":
        raise ApiError("The student must be connected (accepted by the recruiter) before an interview is scheduled.", 409)
    if one("SELECT 1 FROM interviews WHERE match_id=? AND status='Scheduled'", (match_id,)):
        raise ApiError("This student already has a scheduled interview for that job.", 409)
    if ctx["interview_status"] or one("SELECT 1 FROM interviews WHERE match_id=? AND status IN "
                                      "('Selected','Rejected','Withdrawn')", (match_id,)):
        raise ApiError("The outcome for this application has already been recorded.", 409)
    values = fields(data)
    interview_id = execute(
        "INSERT INTO interviews(match_id,round,date,time,mode,venue,instructions,created_by) VALUES(?,?,?,?,?,?,?,?)",
        (match_id, values["round"], values["date"], values["time"], values["mode"], values["venue"],
         values["instructions"], by["id"]))
    history(match_id, "interview", None, "Scheduled", by["id"], values["round"], interview_id)
    announce(interview_id, "scheduled", by)
    return interview_id


def reschedule(interview_id: int, data: dict, by: dict) -> bool:
    row = one("SELECT * FROM interviews WHERE id=?", (interview_id,))
    if not row or row["status"] != "Scheduled":
        raise ApiError("Only a scheduled interview can be changed.", 409)
    values = fields(data)
    if all((row[k] or "") == v for k, v in values.items()):
        return False                                    # nothing changed: not a new event, nobody is messaged
    execute(f"UPDATE interviews SET {', '.join(f'{k}=?' for k in values)}, updated_at=datetime('now') WHERE id=?",
            (*values.values(), interview_id))
    history(row["match_id"], "interview", "Scheduled", "Scheduled", by["id"],
            f"Rescheduled to {values['date']} {values['time']}", interview_id)
    announce(interview_id, "rescheduled", by)
    return True


def set_match_status(match_id: int, status: str, by: dict, note: str = "", sync=True, log=True) -> bool:
    """Record Interview Selected / Rejected for a connection. Returns False when nothing changed.

    The admin is notified automatically when a recruiter makes the change; the student always is.
    """
    if status not in LABEL:
        raise ApiError("Status must be Selected or Rejected.")
    ctx = context(match_id)
    if ctx["connection_status"] != "accepted":
        raise ApiError("Only a connected student's interview status can be updated.", 409)
    if ctx["interview_status"] == status:
        return False
    execute("UPDATE job_matches SET interview_status=?, interview_status_by=?, interview_status_at=datetime('now') "
            "WHERE id=?", (status, by["id"], match_id))
    if sync:
        execute("UPDATE interviews SET status=?, outcome=COALESCE(NULLIF(?,''), outcome), updated_at=datetime('now') "
                "WHERE match_id=? AND status IN ('Scheduled','Completed','Selected','Rejected')",
                (status, note, match_id))
    if log:
        history(match_id, "interview", ctx["interview_status"], status, by["id"], note or None)
    stamp = f"{datetime.now():%d %b %Y, %I:%M %p}"
    if by["role"] == "recruiter":
        notify_admin("Interview status updated",
                     f"Student: {ctx['name']} (Student ID: {student_id(ctx)}) | Recruiter: {by['name']} "
                     f"({ctx['company_name']}) | Status: {LABEL[status]} | Updated: {stamp}", "/admin/interviews")
    notify(ctx["user_id"], f"{LABEL[status]}",
           f"{ctx['company_name']}, {ctx['role']}: {LABEL[status]}.", "/student/interviews", email=True)
    return True


def latest_status(match_id: int) -> str | None:
    row = one("SELECT status FROM interviews WHERE match_id=? ORDER BY id DESC LIMIT 1", (match_id,))
    return row["status"] if row else None


def company_recruiters(company_id: int) -> list[dict]:
    return query("SELECT u.id, u.name FROM recruiter_profiles r JOIN users u ON u.id=r.user_id "
                 "WHERE r.company_id=? AND r.verification_status='approved' AND u.status='active'", (company_id,))
