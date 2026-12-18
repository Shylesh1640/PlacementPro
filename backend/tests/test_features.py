"""Tests for the nine enhancements: CSV import, alert review, approvals, reports, sign-up, recovery,
recruiter connection and status, and automatic email / SMS notifications."""
import io
import re
import shutil
import sqlite3
from datetime import date, timedelta

import pdfplumber
import pytest

from backend import config
from backend.db import connect, init_db
from backend.services import delivery

from .conftest import ADMIN, SENDER, STUDENT, Session, sign_in, take

HEADER = "name,email,register_no,department,semester,cgpa,tenth_pct,twelfth_pct,backlogs,phone,password\n"
GOOD = "Bala K,bala@example.test,R100,Civil,3,7.1,70,68,0,9123456780,Temp@1234\n"


def count(table, where="1=1", args=()):
    with connect() as db:
        return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]


def csv_upload(admin, text, name="students.csv"):
    return admin.post("/api/admin/students/csv", data={"file": (io.BytesIO(text.encode()), name)})


def tomorrow(days=3):
    return (date.today() + timedelta(days=days)).isoformat()


def finish(client=None):
    delivery.drain()


def enable(admin, channel):
    """Switch a channel on the way an admin must: a successful test first."""
    to = "admin-inbox@example.test" if channel == "email" else "9000000001"
    assert admin.post("/api/admin/delivery/test", json={"channel": channel, "to": to}).status_code == 200
    assert admin.post("/api/admin/delivery/enable", json={"channel": channel, "enabled": True}).status_code == 200


def pdf_text(response):
    assert response.status_code == 200 and response.data.startswith(b"%PDF")
    with pdfplumber.open(io.BytesIO(response.data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def make_company(client, admin, name, email, with_job=True):
    """A verified recruiter with an active job that the test student matches."""
    reg = client.post("/api/auth/register-recruiter", json={"name": f"{name} Recruiter", "company_name": name,
                                                            "email": email, "password": "Recruit@123"}).json
    admin.post(f"/api/admin/recruiters/{reg['user']['id']}/approve")
    rec = sign_in(client, email, "Recruit@123")
    rec.put("/api/recruiter/company", json={"name": name, "industry": "IT"})
    job_id = None
    if with_job:
        job_id = rec.post("/api/recruiter/jobs", json={
            "title": "Backend Developer", "description": "Build REST APIs in Python with SQL.",
            "required_skills": ["Python", "SQL"], "min_readiness": 50, "min_cgpa": 5}).json["id"]
        admin.post(f"/api/admin/jobs/{job_id}/status", json={"status": "active"})
    return rec, job_id


@pytest.fixture
def ready_student(student):
    """The standard student, with all three assessments done so they can be matched."""
    for category in ("aptitude", "programming", "communication"):
        take(student, category)
    return student


@pytest.fixture
def world(client, admin, ready_student):
    rec, job_id = make_company(client, admin, "Acme Software", "rec@acme.test")
    match = ready_student.get("/api/student/jobs").json["matches"][0]
    return {"rec": rec, "student": ready_student, "match": match["id"], "job": job_id}


def approve(admin, match_id):
    response = admin.post(f"/api/admin/matches/{match_id}/approve", json={})
    assert response.status_code == 200, response.json
    return response.json


def connect_student(admin, world):
    approve(admin, world["match"])
    assert world["rec"].post(f"/api/recruiter/requests/{world['match']}/accept").status_code == 200
    delivery.drain()                                                  # let the connection emails finish first


# ── 1. CSV import ───────────────────────────────────────────────────────────

def test_csv_valid_file_saves_students_with_hashed_passwords(client, admin):
    result = csv_upload(admin, HEADER + GOOD).json
    assert result == {"total": 1, "created": 1, "failed": [], "warnings": []}
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE email='bala@example.test'").fetchone()
        profile = db.execute("SELECT * FROM student_profiles WHERE user_id=?", (user["id"],)).fetchone()
    assert user["password_hash"] != "Temp@1234" and user["must_change_password"] == 1
    assert (profile["register_no"], profile["department"], profile["semester"], profile["cgpa"], profile["phone"]) == \
        ("R100", "Civil", 3, 7.1, "9123456780")
    assert sign_in(client, "bala@example.test", "Temp@1234")


def test_csv_structure_errors_are_explained(admin):
    missing = csv_upload(admin, "name,email\nBala,b@example.test\n")
    assert missing.status_code == 400
    for column in ("register_no", "department", "semester", "cgpa", "password"):
        assert column in missing.json["error"]
    assert csv_upload(admin, "").status_code == 400
    assert csv_upload(admin, HEADER + GOOD, "students.txt").status_code == 400
    assert "no student rows" in csv_upload(admin, HEADER).json["error"]
    assert admin.post("/api/admin/students/csv").status_code == 400
    binary = admin.post("/api/admin/students/csv", data={"file": (io.BytesIO(b"\xff\xfe\x00bad"), "s.csv")})
    assert binary.status_code == 400 and "UTF-8" in binary.json["error"]


def test_csv_row_errors_and_summary(admin):
    rows = (GOOD
            + "Bad Email,not-an-email,R101,Civil,3,7,70,68,0,,Temp@1234\n"
            + "Weak,weak@example.test,R102,Civil,3,7,70,68,0,,abc\n"
            + "Range,range@example.test,R103,Civil,11,17,70,168,0,12,Temp@1234\n"
            + "Dup File,bala@example.test,R104,Civil,3,7,70,68,0,,Temp@1234\n"
            + "Dup Number,other@example.test,r100,Civil,3,7,70,68,0,,Temp@1234\n"
            + "Good Two,two@example.test,R105,Civil,3,7,70,68,2,,Temp@1234\n")
    result = csv_upload(admin, HEADER + rows + "extra,\n").json
    assert (result["total"], result["created"], len(result["failed"])) == (8, 2, 6)
    by_row = {f["row"]: " ".join(f["errors"]) for f in result["failed"]}
    assert "valid email" in by_row[3] and "Password needs" in by_row[4]
    assert "Semester must be between" in by_row[5] and "CGPA must be between" in by_row[5] and "mobile number" in by_row[5]
    assert "Duplicate of row 2" in by_row[6] and "Duplicate of row 2" in by_row[7]
    assert count("users", "role='student'") == 2
    # Importing the same file again: everything is a duplicate of what is stored.
    again = csv_upload(admin, HEADER + GOOD).json
    assert again["created"] == 0 and "already exists" in " ".join(again["failed"][0]["errors"])


def test_csv_extra_columns_warn_and_template_downloads(admin):
    result = csv_upload(admin, HEADER.strip() + ",hobby\n" + GOOD.strip() + ",chess\n").json
    assert result["created"] == 1 and "hobby" in result["warnings"][0]
    template = admin.get("/api/admin/students/csv-template")
    assert template.status_code == 200 and template.data.decode().startswith("name,email,register_no")
    assert csv_upload(admin, template.data.decode()).json["created"] == 1   # the template itself imports cleanly


def test_csv_semicolon_files_and_row_limit(admin):
    assert csv_upload(admin, (HEADER + GOOD).replace(",", ";")).json["created"] == 1
    many = HEADER + "".join(f"S{i},s{i}@example.test,N{i},Civil,3,7,70,68,0,,Temp@1234\n" for i in range(501))
    assert "at most 500" in csv_upload(admin, many).json["error"]


def test_csv_import_is_admin_only(client, student):
    response = student.post("/api/admin/students/csv", data={"file": (io.BytesIO(HEADER.encode()), "s.csv")})
    assert response.status_code == 403
    assert client.get("/api/admin/students/csv-template").status_code == 401


# ── 2 and 3. Proctoring alerts and approvals ────────────────────────────────

def raise_alerts(student, types=("tab_switch", "no_face", "copy_paste")):
    attempt = student.post("/api/student/assessments/aptitude/start", json={"camera": "granted"}).json["attempt_id"]
    for kind in types:
        student.post(f"/api/student/attempts/{attempt}/events", json={"type": kind})
    return attempt


def alerts(admin, section):
    return admin.get(f"/api/admin/proctoring/events?section={section}").json


def test_alerts_move_between_reviewed_and_not_reviewed(admin, student):
    attempt = raise_alerts(student)
    pending = alerts(admin, "not_reviewed")
    assert pending["counts"] == {"reviewed": 0, "not_reviewed": 3, "deleted": 0} and len(pending["events"]) == 3
    first, second = pending["events"][0]["id"], pending["events"][1]["id"]
    assert admin.post(f"/api/admin/proctoring/events/{first}/review", json={"note": "Looked at it"}).status_code == 200
    assert [e["id"] for e in alerts(admin, "reviewed")["events"]] == [first]
    assert alerts(admin, "reviewed")["events"][0]["reviewer_note"] == "Looked at it"
    assert first not in [e["id"] for e in alerts(admin, "not_reviewed")["events"]]
    # back again
    assert admin.post(f"/api/admin/proctoring/events/{first}/unreview").status_code == 200
    assert alerts(admin, "reviewed")["events"] == []
    assert first in [e["id"] for e in alerts(admin, "not_reviewed")["events"]]
    assert admin.get("/api/admin/proctoring/events?section=bogus").status_code == 400
    assert admin.get(f"/api/admin/proctoring/attempts/{attempt}").json["events"][-1]["id"] == first
    assert admin.post("/api/admin/proctoring/events/9999/review").status_code == 404


def test_deleting_archives_and_keep_restores(admin, student):
    raise_alerts(student)
    victim = alerts(admin, "not_reviewed")["events"][0]["id"]
    assert admin.get("/api/admin/dashboard").json["counts"]["unreviewed_alerts"] == 3
    assert admin.post(f"/api/admin/proctoring/events/{victim}/delete").status_code == 200
    # hidden from both sections and the dashboard, but the row is still in the database
    assert victim not in [e["id"] for s in ("reviewed", "not_reviewed") for e in alerts(admin, s)["events"]]
    assert [e["id"] for e in alerts(admin, "deleted")["events"]] == [victim]
    assert count("proctor_events", "id=? AND deleted_at IS NOT NULL", (victim,)) == 1
    assert admin.get("/api/admin/dashboard").json["counts"]["unreviewed_alerts"] == 2
    assert admin.post(f"/api/admin/proctoring/events/{victim}/review").status_code == 409   # deleted: restore first
    assert admin.post(f"/api/admin/proctoring/events/{victim}/keep").status_code == 200
    assert victim in [e["id"] for e in alerts(admin, "not_reviewed")["events"]]
    assert alerts(admin, "deleted")["events"] == []


def test_alert_state_survives_reload_and_needs_admin(client, admin, student):
    raise_alerts(student)
    event = alerts(admin, "not_reviewed")["events"][0]["id"]
    admin.post(f"/api/admin/proctoring/events/{event}/review", json={})
    again = sign_in(client, **ADMIN)                           # a fresh session sees the same state
    assert alerts(again, "reviewed")["counts"]["reviewed"] == 1
    for action in ("review", "unreview", "delete", "keep"):
        assert student.post(f"/api/admin/proctoring/events/{event}/{action}").status_code == 403


def test_approvals_page_carries_no_proctoring_alerts(admin, world):
    raise_alerts(world["student"])
    pending = admin.get("/api/admin/matches?status=pending").json["matches"]
    assert pending and all("alerts" not in m for m in pending)
    assert "proctoring" not in str(pending).lower()


# ── 4. Individual reports ───────────────────────────────────────────────────

def test_each_students_report_has_their_own_data(admin):
    other = {**STUDENT, "name": "Meena Q", "email": "meena@example.test", "register_no": "R777", "department": "Civil"}
    admin.post("/api/admin/students", json=STUDENT)
    admin.post("/api/admin/students", json=other)
    ids = {s["register_no"]: s["id"] for s in admin.get("/api/admin/students").json["students"]}
    first = pdf_text(admin.get(f"/api/admin/students/{ids['R001']}/report.pdf"))
    second = pdf_text(admin.get(f"/api/admin/students/{ids['R777']}/report.pdf"))
    assert "Asha R" in first and "R001" in first and "Meena" not in first and "R777" not in first
    assert "Meena Q" in second and "R777" in second and "Asha" not in second and "Civil" in second
    assert admin.get("/api/admin/students/9999/report.pdf").status_code == 404
    # the department report still downloads
    assert pdf_text(admin.get("/api/admin/reports/departments.pdf"))


def test_report_download_needs_admin(client, student):
    assert student.get("/api/admin/students/1/report.pdf").status_code == 403
    assert client.get("/api/admin/students/1/report.pdf").status_code == 401


# ── 5. Student sign-up ──────────────────────────────────────────────────────

SIGNUP = {"name": "Ravi K", "age": 19, "email": "ravi@example.test", "password": "Secret@123",
          "confirm_password": "Secret@123"}


def test_student_can_register_and_sign_in(client):
    response = client.post("/api/auth/register-student", json=SIGNUP)
    assert response.status_code == 201 and "sign in" in response.json["message"].lower()
    assert "token" not in response.json and "Secret@123" not in str(response.json)       # no auto sign-in, no secrets
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE email='ravi@example.test'").fetchone()
        profile = db.execute("SELECT * FROM student_profiles WHERE user_id=?", (user["id"],)).fetchone()
    assert user["role"] == "student" and user["status"] == "active" and user["must_change_password"] == 0
    assert user["password_hash"] != "Secret@123" and user["password_hash"].startswith(("scrypt:", "pbkdf2:"))
    assert (profile["age"], profile["self_registered"], profile["register_no"]) == (19, 1, None)
    session = sign_in(client, "ravi@example.test", "Secret@123")
    me = session.get("/api/auth/me").json["user"]
    assert me["role"] == "student" and me["onboarding_completed"] is False


@pytest.mark.parametrize("change,message", [
    ({"name": ""}, "Name is required"),
    ({"age": ""}, "Age is required"),
    ({"age": 9}, "Age must be between"),
    ({"age": "abc"}, "Age must be a number"),
    ({"age": 19.5}, "whole number"),
    ({"email": ""}, "Email is required"),
    ({"email": "nope"}, "valid email"),
    ({"password": ""}, "Password is required"),
    ({"confirm_password": ""}, "Confirm Password is required"),
    ({"confirm_password": "Different@1"}, "do not match"),
    ({"password": "short1", "confirm_password": "short1"}, "at least 8"),
    ({"password": "onlyletters", "confirm_password": "onlyletters"}, "letter and a number"),
])
def test_registration_validation(client, change, message):
    response = client.post("/api/auth/register-student", json={**SIGNUP, **change})
    assert response.status_code == 400 and message in response.json["error"], response.json
    assert count("users", "role='student'") == 0


def test_registration_blocks_duplicate_email_in_any_case(client, admin):
    assert client.post("/api/auth/register-student", json=SIGNUP).status_code == 201
    again = client.post("/api/auth/register-student", json={**SIGNUP, "email": "RAVI@Example.test"})
    assert again.status_code == 409 and "already exists" in again.json["error"]
    admin.post("/api/admin/students", json=STUDENT)               # also against admin-created accounts
    assert client.post("/api/auth/register-student", json={**SIGNUP, "email": STUDENT["email"]}).status_code == 409
    assert count("users", "role='student'") == 2


def test_registered_student_completes_profile_before_using_the_portal(client):
    client.post("/api/auth/register-student", json=SIGNUP)
    session = sign_in(client, SIGNUP["email"], SIGNUP["password"])
    assert session.get("/api/student/dashboard").json["code"] == "onboarding_required"
    start = session.get("/api/student/onboarding").json
    assert start["admin_fields"]["self_registered"] == 1 and start["admin_fields"]["cgpa"] is None
    assert "academic" in session.post("/api/student/onboarding/complete").json["error"]
    details = {"register_no": "R900", "department": "Computer", "semester": 4, "cgpa": 7.5, "tenth_pct": 80,
               "twelfth_pct": 70, "backlogs": 0, "phone": "98765 43210"}
    assert session.put("/api/student/details", json={**details, "cgpa": 11}).status_code == 400
    assert session.put("/api/student/details", json={**details, "phone": "123"}).status_code == 400
    saved = session.put("/api/student/details", json=details).json["admin_fields"]
    assert saved["register_no"] == "R900" and saved["phone"] == "9876543210"
    session.put("/api/student/onboarding", json={"skills": ["Python"], "communication_rating": 3,
                                                 "preferred_roles": ["Developer"]})
    with connect() as db:
        db.execute("UPDATE student_onboarding SET resume_path='x.pdf', resume_name='x.pdf'")
    assert session.post("/api/student/onboarding/complete").status_code == 200
    assert session.put("/api/student/details", json={"cgpa": 9}).status_code == 403   # locked after onboarding
    assert session.put("/api/student/details", json={"phone": "+919000000002"}).status_code == 200


def test_admin_created_students_cannot_edit_academic_details(student):
    assert student.put("/api/student/details", json={"cgpa": 10, "register_no": "X"}).status_code == 403
    assert student.put("/api/student/details", json={"phone": "9000000003"}).status_code == 200


def test_register_limits_sign_ups_per_device(client):
    codes = [client.post("/api/auth/register-student", json={**SIGNUP, "email": f"u{i}@example.test"}).status_code
             for i in range(12)]
    assert codes[:10] == [201] * 10 and codes[10] == 429


# ── 6. Forgot password ──────────────────────────────────────────────────────

def request_code(client, smtp, email=STUDENT["email"]):
    before = len(smtp.messages)
    assert client.post("/api/auth/forgot-password", json={"email": email}).status_code == 200
    delivery.drain()
    assert len(smtp.messages) == before + 1, "no email arrived"
    message = smtp.messages[-1]["message"]
    return re.search(r"code is (\d{6})", message.get_payload()).group(1), message


def reset(client, code, password="Newpass@123", email=STUDENT["email"]):
    return client.post("/api/auth/reset-password", json={"email": email, "code": code, "new_password": password,
                                                         "confirm_password": password})


def test_password_reset_with_emailed_code(client, admin, student, smtp):
    old_token = student.headers["Authorization"][7:]
    code, message = request_code(client, smtp)
    assert message["From"] == f"Student Placement Management System <{SENDER}>" and message["To"] == STUDENT["email"]
    assert smtp.messages[-1]["from"] == SENDER and smtp.logins == [SENDER]
    # the code is not kept anywhere in the database
    with connect() as db:
        stored = " ".join(str(x) for row in db.execute("SELECT * FROM password_resets") for x in row)
        stored += " ".join(str(x) for row in db.execute("SELECT * FROM notification_deliveries") for x in row)
    assert code not in stored
    assert reset(client, code, "weak").status_code == 400                      # weak password rejected, code survives
    assert client.post("/api/auth/reset-password", json={"email": STUDENT["email"], "code": code,
                                                         "new_password": "Newpass@123",
                                                         "confirm_password": "Other@1234"}).status_code == 400
    assert reset(client, code).status_code == 200
    assert client.post("/api/auth/login", json={"email": STUDENT["email"], "password": "Fresh@1234"}).status_code == 401
    assert sign_in(client, STUDENT["email"], "Newpass@123")
    assert Session(client, old_token).get("/api/auth/me").status_code == 401       # old sessions end
    assert reset(client, code, "Another@123").status_code == 400                   # a code works once


def test_reset_code_expires_and_locks_after_wrong_guesses(client, student, smtp):
    code, _ = request_code(client, smtp)
    with connect() as db:
        db.execute("UPDATE password_resets SET expires_at='2000-01-01T00:00:00+00:00'")
    assert "expired" in reset(client, code).json["error"]
    code, _ = request_code(client, smtp)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert reset(client, wrong).status_code == 400
    assert reset(client, code).status_code == 400                                   # locked even for the right code
    assert sign_in(client, STUDENT["email"], "Fresh@1234")                          # password unchanged


def test_new_request_replaces_the_old_code(client, student, smtp):
    first, _ = request_code(client, smtp)
    second, _ = request_code(client, smtp)
    if first != second:
        assert reset(client, first).status_code == 400
    assert reset(client, second).status_code == 200


def test_forgot_password_does_not_reveal_accounts(client, student, smtp):
    known = client.post("/api/auth/forgot-password", json={"email": STUDENT["email"]}).json
    unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@example.test"}).json
    delivery.drain()
    assert known == unknown and len(smtp.messages) == 1
    assert reset(client, "123456", email="nobody@example.test").json["error"] == reset(client, "123456").json["error"]


def test_forgot_password_is_for_students_and_rate_limited(client, admin, student, smtp):
    client.post("/api/auth/forgot-password", json={"email": ADMIN["email"]})
    delivery.drain()
    assert smtp.messages == []                                                       # never for the admin account
    for _ in range(5):
        client.post("/api/auth/forgot-password", json={"email": STUDENT["email"]})
    delivery.drain()
    assert len(smtp.messages) == 3                                                   # three codes an hour per account


def test_forgot_password_without_email_service_stays_safe(client, student):
    assert client.post("/api/auth/forgot-password", json={"email": STUDENT["email"]}).status_code == 200
    delivery.drain()
    assert count("notification_deliveries", "status='skipped' AND kind='password_reset'") == 1
    assert client.post("/api/auth/forgot-password", json={}).status_code == 400


# ── 6. Forgot email ID ──────────────────────────────────────────────────────

def test_forgot_email_shows_only_a_masked_hint(client, student):
    found = client.post("/api/auth/forgot-email", json={"name": "asha r", "phone": "+91 98765-43210"}).json
    assert found["found"] is True and found["email_hint"] == "a***a@e***e.test"
    assert STUDENT["email"] not in str(found)
    with_number = client.post("/api/auth/forgot-email", json={"name": "Asha R", "phone": "9876543210",
                                                              "register_no": "R001"}).json
    assert with_number["found"]
    for wrong in ({"name": "Asha R", "phone": "9876543211"}, {"name": "Someone Else", "phone": "9876543210"},
                  {"name": "Asha R", "phone": "9876543210", "register_no": "R999"}):
        result = client.post("/api/auth/forgot-email", json=wrong).json
        assert result["found"] is False and "email_hint" not in result and "asha@" not in str(result)
    assert client.post("/api/auth/forgot-email", json={"name": "Asha R", "phone": "12"}).status_code == 400
    assert client.post("/api/auth/forgot-email", json={"phone": "9876543210"}).status_code == 400


def test_forgot_email_is_rate_limited_and_hides_disabled_accounts(client, admin, student):
    for _ in range(8):
        client.post("/api/auth/forgot-email", json={"name": "Nobody", "phone": "9000000099"})
    assert client.post("/api/auth/forgot-email", json={"name": "Asha R", "phone": "9876543210"}).status_code == 429


def test_forgot_email_ignores_disabled_students(client, admin, student):
    admin.post(f"/api/admin/users/{student.get('/api/auth/me').json['user']['id']}/status", json={"status": "disabled"})
    assert client.post("/api/auth/forgot-email", json={"name": "Asha R", "phone": "9876543210"}).json["found"] is False


def test_recovery_help_reaches_the_admin_only(client, admin):
    assert client.post("/api/auth/recovery-help", json={"name": "Lost Student", "phone": "9000000011",
                                                        "note": "Forgot my email"}).status_code == 200
    notes = admin.get("/api/notifications").json["notifications"]
    assert any(n["title"] == "Account recovery request" and "Lost Student" in n["body"] for n in notes)
    assert client.post("/api/auth/recovery-help", json={"name": "x"}).status_code == 400


# ── 7. Recruiter accepts or rejects the connection ──────────────────────────

def test_connection_is_only_made_after_the_recruiter_accepts(client, admin, world):
    rec, match, student = world["rec"], world["match"], world["student"]
    assert approve(admin, match)["connection_status"] == "requested"
    assert rec.get("/api/recruiter/candidates").json["candidates"] == []
    request_row = rec.get("/api/recruiter/requests").json["requests"][0]
    assert request_row["name"] == "Asha R" and request_row["match_id"] == match
    assert any(n["title"] == "Student connection request" for n in rec.get("/api/notifications").json["notifications"])
    # nothing is exposed yet: no profile, no resume, no interview
    assert rec.get(f"/api/recruiter/candidates/{match}").status_code == 409
    assert rec.post("/api/recruiter/interviews", json={"match_id": match, "round": "HR", "date": tomorrow(),
                                                       "time": "10:00", "mode": "Online"}).status_code == 409
    assert student.get("/api/student/jobs").json["matches"][0]["connection_status"] == "requested"
    assert admin.get("/api/admin/matches?status=approved").json["matches"][0]["connection_status"] == "requested"

    assert rec.post(f"/api/recruiter/requests/{match}/accept", json={}).json["connection_status"] == "accepted"
    assert rec.get("/api/recruiter/requests").json["requests"] == []
    assert rec.get("/api/recruiter/candidates").json["candidates"][0]["name"] == "Asha R"
    assert student.get("/api/student/jobs").json["matches"][0]["connection_status"] == "accepted"
    assert admin.get("/api/admin/matches?status=approved").json["matches"][0]["connection_status"] == "accepted"
    assert any("accepted" in n["title"].lower() for n in student.get("/api/notifications").json["notifications"])
    assert any("accepted" in n["title"].lower() for n in admin.get("/api/notifications").json["notifications"])
    assert rec.post(f"/api/recruiter/requests/{match}/reject").status_code == 409        # already answered


def test_recruiter_can_reject_and_admin_can_send_it_again(admin, world):
    rec, match, student = world["rec"], world["match"], world["student"]
    approve(admin, match)
    assert rec.post(f"/api/recruiter/requests/{match}/reject", json={"note": "Position filled"}).json[
        "connection_status"] == "rejected"
    assert rec.get("/api/recruiter/candidates").json["candidates"] == []
    row = admin.get("/api/admin/matches?status=approved").json["matches"][0]
    assert row["connection_status"] == "rejected" and row["connection_note"] == "Position filled"
    job = student.get("/api/student/jobs").json["matches"][0]
    assert job["connection_status"] == "rejected" and "connection_note" not in job
    assert admin.post(f"/api/admin/matches/{match}/resend").json["connection_status"] == "requested"
    assert rec.post(f"/api/recruiter/requests/{match}/accept").status_code == 200
    assert admin.post(f"/api/admin/matches/{match}/resend").status_code == 409           # nothing open any more
    kinds = [h["new_status"] for h in rec.get(f"/api/recruiter/candidates/{match}").json["history"]]
    assert kinds == ["requested", "rejected", "requested", "accepted"]


def test_another_company_cannot_see_or_answer(client, admin, world):
    other, _ = make_company(client, admin, "Zenith Labs", "rec@zenith.test", with_job=False)
    approve(admin, world["match"])
    assert other.get("/api/recruiter/requests").json["requests"] == []
    assert other.post(f"/api/recruiter/requests/{world['match']}/accept").status_code == 404
    assert other.get(f"/api/recruiter/candidates/{world['match']}").status_code == 404
    assert world["student"].post(f"/api/recruiter/requests/{world['match']}/accept").status_code == 403


def test_company_without_a_recruiter_account_is_connected_directly(admin, ready_student):
    company = admin.post("/api/admin/companies", json={"name": "Admin Run Co"}).json["id"]
    admin.post("/api/admin/jobs", json={"company_id": company, "title": "Tester", "description": "Test things.",
                                        "required_skills": ["SQL"], "min_readiness": 0, "min_cgpa": 0})
    match = ready_student.get("/api/student/jobs").json["matches"][0]["id"]
    assert approve(admin, match)["connection_status"] == "accepted"


# ── 8. Interview status ─────────────────────────────────────────────────────

def test_recruiter_updates_status_and_admin_is_notified_automatically(admin, world):
    connect_student(admin, world)
    rec, match, student = world["rec"], world["match"], world["student"]
    admin.post("/api/admin/delivery/enable", json={"channel": "email", "enabled": False})
    assert rec.post(f"/api/recruiter/candidates/{match}/status", json={"status": "Hired"}).status_code == 400
    assert rec.post(f"/api/recruiter/candidates/{match}/status", json={"status": "Selected",
                                                                         "note": "Strong fundamentals"}).json["changed"]
    notes = [n for n in admin.get("/api/notifications").json["notifications"] if n["title"] == "Interview status updated"]
    assert len(notes) == 1
    body = notes[0]["body"]
    assert "Asha R" in body and "Student ID: R001" in body and "Acme Software Recruiter" in body
    assert "Interview Selected" in body and re.search(r"Updated: \d\d \w{3} \d{4}, \d\d:\d\d [AP]M", body)
    # the latest status is visible to admin and student
    assert admin.get("/api/admin/dashboard").json["counts"]["placed"] == 1
    assert student.get("/api/student/jobs").json["matches"][0]["interview_status"] == "Selected"
    assert rec.get("/api/recruiter/candidates").json["candidates"][0]["interview_status"] == "Selected"
    assert any(n["title"] == "Interview Selected" for n in student.get("/api/notifications").json["notifications"])
    # saying the same thing again is not a change and does not notify again
    assert rec.post(f"/api/recruiter/candidates/{match}/status", json={"status": "Selected"}).json["changed"] is False
    assert len([n for n in admin.get("/api/notifications").json["notifications"]
                if n["title"] == "Interview status updated"]) == 1
    # a changed decision is recorded and notified
    assert rec.post(f"/api/recruiter/candidates/{match}/status", json={"status": "Rejected"}).json["changed"]
    history = rec.get(f"/api/recruiter/candidates/{match}").json["history"]
    assert [h["new_status"] for h in history if h["kind"] == "interview"] == ["Selected", "Rejected"]
    assert history[-1]["changed_by"] == "Acme Software Recruiter" and history[-1]["old_status"] == "Selected"
    assert admin.get("/api/admin/dashboard").json["counts"]["placed"] == 0
    assert len([n for n in admin.get("/api/notifications").json["notifications"]
                if n["title"] == "Interview status updated"]) == 2


def test_status_needs_an_accepted_connection_and_the_right_company(client, admin, world):
    other, _ = make_company(client, admin, "Zenith Labs", "rec@zenith.test", with_job=False)
    approve(admin, world["match"])
    pending = world["rec"].post(f"/api/recruiter/candidates/{world['match']}/status", json={"status": "Selected"})
    assert pending.status_code == 409
    world["rec"].post(f"/api/recruiter/requests/{world['match']}/accept")
    assert other.post(f"/api/recruiter/candidates/{world['match']}/status", json={"status": "Selected"}).status_code == 404


def test_status_moves_the_interview_record_too(admin, world):
    connect_student(admin, world)
    rec, match = world["rec"], world["match"]
    interview = rec.post("/api/recruiter/interviews", json={"match_id": match, "round": "Technical",
                                                            "date": tomorrow(), "time": "10:30", "mode": "Online"}).json["id"]
    rec.post(f"/api/recruiter/candidates/{match}/status", json={"status": "Selected"})
    listed = {i["id"]: i for i in admin.get("/api/admin/interviews").json["interviews"]}[interview]
    assert listed["status"] == "Selected" and listed["interview_status"] == "Selected"
    assert admin.post(f"/api/admin/interviews/{interview}/status", json={"status": "Completed"}).status_code == 409
    department = admin.get("/api/admin/reports/departments").json["departments"][0]
    assert department["placed"] == 1 and department["interviews"]["Selected"] == 1


def test_admin_recorded_outcomes_feed_the_same_status(admin, world):
    connect_student(admin, world)
    rec, match = world["rec"], world["match"]
    interview = rec.post("/api/recruiter/interviews", json={"match_id": match, "round": "HR", "date": tomorrow(),
                                                            "time": "11:00", "mode": "Offline"}).json["id"]
    admin.post(f"/api/admin/interviews/{interview}/status", json={"status": "Completed"})
    admin.post(f"/api/admin/interviews/{interview}/status", json={"status": "Rejected", "outcome": "Not a fit"})
    assert rec.get("/api/recruiter/candidates").json["candidates"][0]["interview_status"] == "Rejected"
    history = rec.get(f"/api/recruiter/candidates/{match}").json["history"]
    assert [h["new_status"] for h in history if h["kind"] == "interview"] == ["Scheduled", "Completed", "Rejected"]


def test_recruiter_profile_view_has_no_secrets(admin, world):
    connect_student(admin, world)
    profile = world["rec"].get(f"/api/recruiter/candidates/{world['match']}").json
    assert profile["name"] == "Asha R" and profile["skills"] == ["Python", "SQL"] and profile["cgpa"] == 8.2
    assert not any(key in str(profile).lower() for key in ("password", "token", "hash"))
    assert world["rec"].get(f"/api/recruiter/candidates/{world['match']}/resume").status_code == 404   # none uploaded


# ── 9. Interview notifications by email and SMS ─────────────────────────────

SCHEDULE = {"round": "Technical Round 1", "mode": "Online", "time": "14:30",
            "venue": "https://meet.example.test/abc", "instructions": "Keep your laptop charged."}


def schedule(world, **change):
    payload = {"match_id": world["match"], "date": tomorrow(5), **SCHEDULE, **change}
    return world["rec"].post("/api/recruiter/interviews", json=payload)


def deliveries(channel=None):
    with connect() as db:
        rows = db.execute("SELECT * FROM notification_deliveries WHERE kind='interview'"
                          + (" AND channel=?" if channel else "") + " ORDER BY id", (channel,) if channel else ()).fetchall()
    return [dict(r) for r in rows]


def test_scheduling_sends_email_and_sms_with_every_detail(client, admin, world, smtp, sms):
    enable(admin, "email")
    enable(admin, "sms")
    connect_student(admin, world)
    smtp.messages.clear()
    assert schedule(world).status_code == 201
    delivery.drain()
    mail = smtp.to(STUDENT["email"])
    assert len(mail) == 1
    message = mail[0]["message"]
    text = message.get_payload()
    assert message["From"] == f"Student Placement Management System <{SENDER}>" and mail[0]["from"] == SENDER
    assert "Interview scheduled" in message["Subject"] and "Acme Software" in message["Subject"]
    for expected in ("Asha R", "Acme Software", "Acme Software Recruiter", "Backend Developer", "Technical Round 1",
                     "2:30 PM", "Online", "https://meet.example.test/abc", "Keep your laptop charged.",
                     date.fromisoformat(tomorrow(5)).strftime("%A, %d %B %Y")):
        assert expected in text, expected
    assert len(sms.requests) == 2                                            # one is the admin's SMS test
    sent = sms.requests[-1]
    assert sent["form"]["To"] == "+919876543210" and sent["form"]["From"] == "+15005550006"
    for expected in ("Acme Software", "Backend Developer", date.fromisoformat(tomorrow(5)).strftime("%d %b %Y"),
                     "2:30 PM", "Online", "https://meet.example.test/abc"):
        assert expected in sent["form"]["Body"], expected
    assert len(sent["form"]["Body"]) < 320
    assert sent["auth"] == "ACtest:secret"
    assert {d["channel"]: d["status"] for d in deliveries()} == {"email": "sent", "sms": "sent"}
    assert all(d["sent_at"] and d["error"] is None and d["attempts"] == 1 for d in deliveries())
    assert any(n["title"] == "Interview scheduled" for n in world["student"].get("/api/notifications").json["notifications"])


def test_admin_scheduling_notifies_the_same_way(admin, world, smtp, sms):
    enable(admin, "email")
    enable(admin, "sms")
    connect_student(admin, world)
    smtp.messages.clear()
    response = admin.post("/api/admin/interviews", json={"match_id": world["match"], "date": tomorrow(), **SCHEDULE})
    assert response.status_code == 201
    delivery.drain()
    assert len(smtp.to(STUDENT["email"])) == 1 and "via the placement office" in smtp.messages[-1]["message"].get_payload()


def test_no_duplicate_messages_for_one_scheduling_event(admin, world, smtp, sms):
    enable(admin, "email")
    enable(admin, "sms")
    connect_student(admin, world)
    interview = schedule(world).json["id"]
    delivery.drain()
    same = {"round": SCHEDULE["round"], "date": tomorrow(5), "time": "14:30", "mode": "Online",
            "venue": SCHEDULE["venue"], "instructions": SCHEDULE["instructions"]}
    assert world["rec"].put(f"/api/recruiter/interviews/{interview}", json=same).status_code == 200   # nothing changed
    delivery.drain()
    assert len(deliveries()) == 2
    assert world["rec"].put(f"/api/recruiter/interviews/{interview}", json={**same, "time": "16:00"}).status_code == 200
    delivery.drain()
    assert len(deliveries()) == 4 and "rescheduled" in smtp.messages[-1]["message"]["Subject"]
    assert schedule(world).status_code == 409                                  # a second open interview is refused
    assert len(deliveries()) == 4


def test_failures_are_recorded_and_do_not_break_scheduling(admin, world, smtp, sms):
    enable(admin, "email")
    enable(admin, "sms")
    connect_student(admin, world)
    smtp.reject_login = True
    sms.fail = "The 'To' number is not a valid phone number"
    assert schedule(world).status_code == 201                                  # the interview is still saved
    delivery.drain()
    rows = {d["channel"]: d for d in deliveries()}
    assert rows["email"]["status"] == "failed" and "App Password" in rows["email"]["error"]
    assert rows["sms"]["status"] == "failed" and "not a valid phone number" in rows["sms"]["error"]
    assert "apppassword" not in str(rows).lower().replace("app password", "")
    log = admin.get("/api/admin/delivery").json["log"]
    assert {r["channel"] for r in log if r["status"] == "failed"} == {"email", "sms"}
    # fix the providers and retry from the log
    smtp.reject_login, sms.fail = False, None
    smtp.messages.clear()
    for row in rows.values():
        assert admin.post(f"/api/admin/delivery/{row['id']}/retry").status_code == 200
    delivery.drain()
    assert {d["channel"]: (d["status"], d["attempts"]) for d in deliveries()} == {"email": ("sent", 2), "sms": ("sent", 2)}
    assert len(smtp.to(STUDENT["email"])) == 1
    assert admin.post(f"/api/admin/delivery/{rows['email']['id']}/retry").status_code == 409


def test_unreachable_gateway_is_a_failure_not_a_crash(admin, world, smtp, sms, monkeypatch):
    enable(admin, "sms")
    connect_student(admin, world)
    monkeypatch.setenv("TWILIO_API_BASE", "http://127.0.0.1:1")
    assert schedule(world).status_code == 201
    delivery.drain()
    row = deliveries("sms")[0]
    assert row["status"] == "failed" and "Could not reach the SMS gateway" in row["error"]


def test_missing_phone_or_switched_off_channels_are_skipped_with_a_reason(admin, world, smtp, sms):
    enable(admin, "sms")                                                       # email stays off
    connect_student(admin, world)
    with connect() as db:
        db.execute("UPDATE student_profiles SET phone=NULL")
    assert schedule(world).status_code == 201
    delivery.drain()
    rows = {d["channel"]: d for d in deliveries()}
    assert rows["email"]["status"] == "skipped" and "switched off" in rows["email"]["error"]
    assert rows["sms"]["status"] == "skipped" and "mobile number" in rows["sms"]["error"]
    assert smtp.to(STUDENT["email"]) == []


def test_nothing_is_sent_when_providers_are_not_configured(admin, world):
    connect_student(admin, world)
    assert schedule(world).status_code == 201
    delivery.drain()
    assert {(d["channel"], d["status"]) for d in deliveries()} == {("email", "skipped"), ("sms", "skipped")}
    assert "not configured" in deliveries("email")[0]["error"]


def test_channels_can_only_be_enabled_after_a_successful_test(admin, smtp, sms):
    overview = admin.get("/api/admin/delivery").json["status"]
    assert overview["email"] == {"configured": True, "sender": SENDER, "from_name": "Student Placement Management System",
                                 "enabled": False, "tested": False}
    assert "apppassword" not in str(overview).lower()
    assert admin.post("/api/admin/delivery/enable", json={"channel": "email", "enabled": True}).status_code == 409
    smtp.reject_login = True
    bad = admin.post("/api/admin/delivery/test", json={"channel": "email", "to": "me@example.test"})
    assert bad.status_code == 502 and "App Password" in bad.json["error"]
    smtp.reject_login = False
    assert admin.post("/api/admin/delivery/test", json={"channel": "email", "to": "me@example.test"}).status_code == 200
    assert smtp.to("me@example.test")[0]["message"]["Subject"].startswith("Test email")
    assert admin.post("/api/admin/delivery/enable", json={"channel": "email", "enabled": True}).json["email"]["enabled"]
    assert admin.post("/api/admin/delivery/test", json={"channel": "sms", "to": "12"}).status_code == 400
    sms.fail = "nope"
    assert admin.post("/api/admin/delivery/test", json={"channel": "sms", "to": "9000000001"}).status_code == 502
    assert admin.get("/api/admin/delivery").json["status"]["sms"]["tested"] is False
    assert admin.put("/api/admin/settings/delivery", json={"value": {}}).status_code == 404   # no bypass through settings


def test_failed_test_switches_a_channel_back_off(admin, smtp):
    enable(admin, "email")
    smtp.reject_login = True
    admin.post("/api/admin/delivery/test", json={"channel": "email", "to": "me@example.test"})
    assert admin.get("/api/admin/delivery").json["status"]["email"]["enabled"] is False


def test_delivery_endpoints_are_admin_only(client, student):
    for method, url in (("get", "/api/admin/delivery"), ("post", "/api/admin/delivery/test"),
                        ("post", "/api/admin/delivery/enable"), ("post", "/api/admin/delivery/1/retry")):
        assert getattr(student, method)(url).status_code == 403
        assert getattr(client, method)(url).status_code == 401


def test_phone_number_normalising():
    cases = {"9876543210": "+919876543210", "09876543210": "+919876543210", "+91 98765-43210": "+919876543210",
             "919876543210": "+919876543210", "+14155552671": "+14155552671", "12345": None, "5876543210": None, "": None}
    assert {k: delivery.normalize_phone(k) for k in cases} == cases


# ── Upgrading an existing database ──────────────────────────────────────────

def test_existing_database_is_upgraded_in_place(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "placement.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    old = sqlite3.connect(config.DB_PATH)
    old.executescript((config.BACKEND / "tests" / "old_schema_v1.sql").read_text(encoding="utf-8"))
    old.executescript("""
        INSERT INTO users(id,role,name,email,password_hash) VALUES (1,'admin','Admin','a@x.test','h'),
            (2,'student','Old Student','s@x.test','h'), (3,'recruiter','Rec','r@x.test','h');
        INSERT INTO student_profiles VALUES (2,'R1','Computer',5,8.0,80,80,0,'9876543210');
        INSERT INTO student_onboarding(user_id,completed) VALUES (2,1);
        INSERT INTO companies(id,name) VALUES (1,'Old Co');
        INSERT INTO job_descriptions(id,company_id,title,description) VALUES (1,1,'Dev','Build'),
            (2,1,'Test','Test'), (3,1,'Ops','Run');
        INSERT INTO job_matches(id,user_id,job_id,eligible,approval_status,connected_at)
            VALUES (1,2,1,1,'approved','2026-01-01 10:00:00'), (2,2,2,1,'pending',NULL);
        INSERT INTO job_matches(id,user_id,job_id,eligible,approval_status) VALUES (3,2,3,1,'approved');
        INSERT INTO interviews(match_id,round,date,time,mode,status) VALUES (1,'HR','2026-02-01','10:00','Online','Selected');
        INSERT INTO assessments(category,title,duration_min,num_questions) VALUES ('aptitude','A',10,5);
        INSERT INTO attempts(user_id,assessment_id,attempt_no,paper,started_at,expires_at)
            VALUES (2,1,1,'[]','2026-01-01','2026-01-01');
        INSERT INTO proctor_events(user_id,assessment_id,attempt_id,type,timestamp,severity)
            VALUES (2,1,1,'tab_switch','2026-01-01','high');
    """)
    old.commit()
    old.close()
    init_db(verbose=False)
    db = connect()
    assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    profile = db.execute("SELECT * FROM student_profiles WHERE user_id=2").fetchone()
    assert (profile["register_no"], profile["cgpa"], profile["phone"], profile["self_registered"]) == ("R1", 8.0, "9876543210", 0)
    states = {r["id"]: (r["connection_status"], r["interview_status"]) for r in db.execute("SELECT * FROM job_matches")}
    assert states == {1: ("accepted", "Selected"), 2: ("none", None), 3: ("accepted", None)}
    assert db.execute("SELECT deleted_at FROM proctor_events").fetchone()[0] is None
    assert db.execute("SELECT COUNT(*) FROM notification_deliveries").fetchone()[0] == 0
    assert list((tmp_path / "backups").glob("before-upgrade-v2-*.db"))           # a backup was taken first
    db.close()
    init_db(verbose=False)                                                          # running again changes nothing
    assert connect().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 3
    shutil.rmtree(tmp_path / "backups")
