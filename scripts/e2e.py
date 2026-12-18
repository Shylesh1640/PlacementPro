"""Scripted end-to-end run of the whole flow diagram over real HTTP.

Starts its own backend on a free port with a temporary database, so your data is not touched.
Run:  npm run e2e
"""
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import re
from datetime import date, timedelta
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.tests.fakes import SmsGateway, SmtpSink  # noqa: E402  stand-ins for Gmail and the SMS gateway

BASE = ""
SINK: SmtpSink
GATEWAY: SmsGateway
PASSED = []


def call(method, path, token=None, body=None, file=None, expect=200):
    headers, data = {}, None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if file:
        boundary = uuid.uuid4().hex
        name, content = file
        data = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            status, raw, kind = response.status, response.read(), response.headers.get_content_type()
    except urllib.error.HTTPError as exc:
        status, raw, kind = exc.code, exc.read(), exc.headers.get_content_type()
    assert status == expect, f"{method} {path}: {status} {raw[:300]}"
    return json.loads(raw) if kind == "application/json" else raw


def step(text):
    PASSED.append(text)
    print(f"  PASS  {text}", flush=True)


def take(token, database, category, correct):
    attempt = call("POST", f"/api/student/assessments/{category}/start", token, {"camera": "granted"})["attempt_id"]
    paper = call("GET", f"/api/student/attempts/{attempt}", token)
    with sqlite3.connect(database) as db:
        key = dict(db.execute("SELECT id, answer FROM questions").fetchall())
    answers = {str(q["id"]): key[q["id"]] if correct else next(k for k in "ABCD" if k != key[q["id"]])
               for q in paper["questions"]}
    return attempt, call("POST", f"/api/student/attempts/{attempt}/submit", token, {"answers": answers})


def wait_for(check, what, seconds=15):
    """Messages are sent by a background worker: wait for them to arrive."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.2)
    raise AssertionError(f"Timed out waiting for {what}")


def flow(database, admin_email, admin_password):
    login = lambda email, password, role: call("POST", "/api/auth/login",
                                               body={"email": email, "password": password, "role": role})
    admin = login(admin_email, admin_password, "admin")["token"]
    step("Login with role selection (admin)")

    # Email and SMS: send a real test through each channel, then switch them on.
    call("POST", "/api/admin/delivery/enable", admin, {"channel": "email", "enabled": True}, expect=409)
    call("POST", "/api/admin/delivery/test", admin, {"channel": "email", "to": "admin-inbox@example.test"})
    call("POST", "/api/admin/delivery/test", admin, {"channel": "sms", "to": "9000000001"})
    call("POST", "/api/admin/delivery/enable", admin, {"channel": "email", "enabled": True})
    call("POST", "/api/admin/delivery/enable", admin, {"channel": "sms", "enabled": True})
    assert SINK.to("admin-inbox@example.test") and GATEWAY.requests
    step("Email (Gmail SMTP) and SMS tested, then switched on")

    # 1. CSV import: bad file explained, good rows saved.
    header = "name,email,register_no,department,semester,cgpa,tenth_pct,twelfth_pct,password,phone\n"
    call("POST", "/api/admin/students/csv", admin, file=("bad.csv", b"name,email\nA,a@example.test\n"), expect=400)
    summary = call("POST", "/api/admin/students/csv", admin, file=("students.csv", (
        header + "Csv One,csv1@example.test,C001,Civil,3,7.2,70,66,Temp@1234,9000000011\n"
        "Csv Bad,not-an-email,C002,Civil,3,7.2,70,66,Temp@1234,\n").encode()))
    assert (summary["total"], summary["created"], len(summary["failed"])) == (2, 1, 1)
    step("CSV import: one row saved, one rejected with a reason")

    # 5. A student creates their own account and completes the profile wizard.
    call("POST", "/api/auth/register-student", body={"name": "Self Student", "age": 20, "email": "self@example.test",
                                                      "password": "Selfpass@1", "confirm_password": "Selfpass@1"}, expect=201)
    call("POST", "/api/auth/register-student", body={"name": "Self Student", "age": 20, "email": "SELF@example.test",
                                                      "password": "Selfpass@1", "confirm_password": "Selfpass@1"}, expect=409)
    own = login("self@example.test", "Selfpass@1", "student")["token"]
    call("GET", "/api/student/dashboard", own, expect=403)
    call("PUT", "/api/student/details", own, {"register_no": "S100", "department": "Computer", "semester": 5, "cgpa": 7.9,
                                              "tenth_pct": 80, "twelfth_pct": 75, "backlogs": 0, "phone": "9000000022"})
    step("5. Student self-registration: duplicate refused, academic details entered in the wizard")

    # 6. Forgot password through the emailed code, and the masked email hint.
    call("POST", "/api/auth/forgot-password", body={"email": "self@example.test"})
    mail = wait_for(lambda: SINK.to("self@example.test"), "the reset email")[0]["message"]
    code = re.search(r"code is (\d{6})", mail.get_payload()).group(1)
    call("POST", "/api/auth/reset-password", body={"email": "self@example.test", "code": "000000",
                                                  "new_password": "Brandnew@1", "confirm_password": "Brandnew@1"}, expect=400)
    call("POST", "/api/auth/reset-password", body={"email": "self@example.test", "code": code,
                                                  "new_password": "Brandnew@1", "confirm_password": "Brandnew@1"})
    call("POST", "/api/auth/login", body={"email": "self@example.test", "password": "Selfpass@1"}, expect=401)
    login("self@example.test", "Brandnew@1", "student")
    hint = call("POST", "/api/auth/forgot-email", body={"name": "self student", "phone": "9000000022"})
    assert hint["found"] and hint["email_hint"] == "s***f@e***e.test" and "self@example" not in str(hint)
    step("6. Forgot password (emailed code, wrong code refused) and Forgot email ID (masked hint)")

    call("POST", "/api/admin/students", admin, {
        "name": "Demo Student", "email": "demo@example.test", "register_no": "E2E001", "department": "Computer",
        "semester": 5, "cgpa": 8.4, "tenth_pct": 85, "twelfth_pct": 81, "phone": "9876543210",
        "password": "Temp@1234"}, expect=201)
    first = login("demo@example.test", "Temp@1234", "student")
    assert first["user"]["must_change_password"] and not first["user"]["onboarding_completed"]
    student = call("POST", "/api/auth/change-password", first["token"],
                   {"current_password": "Temp@1234", "new_password": "Fresh@1234"})["token"]
    step("1. Admin creates student; student signs in and must change the password")

    fields = call("GET", "/api/student/onboarding", student)["admin_fields"]
    assert fields["register_no"] == "E2E001" and fields["cgpa"] == 8.4
    buffer = io.BytesIO()
    resume = Document()
    resume.add_paragraph("Built a Flask REST API with SQLite for a library. Comfortable with Git.")
    resume.save(buffer)
    call("POST", "/api/student/onboarding/resume", student, file=("resume.docx", buffer.getvalue()))
    call("PUT", "/api/student/onboarding", student, {
        "skills": ["Python", "SQL", "HTML", "JavaScript"], "preferred_roles": ["Backend Developer"],
        "communication_rating": 4, "github": "github.com/demo",
        "projects": [{"title": "Library system", "tech": "Flask, SQLite", "description": "REST API"}],
        "internships": [{"company": "Local Software Co", "role": "Intern", "duration": "1 month"}],
        "certifications": [{"name": "Python Basics", "issuer": "College", "year": "2026"}]})
    score = call("POST", "/api/student/onboarding/complete", student)["profile_score"]["score"]
    assert call("GET", "/api/student/profile-score/report.pdf", student).startswith(b"%PDF")
    step(f"2. Onboarding wizard completed; Profile Score {score} with PDF report")

    for category in ("aptitude", "programming", "communication"):
        attempt, result = take(student, database, category, correct=False)
        assert result["score"] == 0
    step("3 and 5. Three assessments sat and auto-evaluated")

    attempt = call("POST", "/api/student/assessments/aptitude/start", student, {"camera": "granted"})["attempt_id"]
    for event in ("tab_switch", "no_face", "multiple_faces"):
        call("POST", f"/api/student/attempts/{attempt}/events", student, {"type": event})
    call("POST", f"/api/student/attempts/{attempt}/submit", student, {"answers": {}})
    pending = call("GET", "/api/admin/proctoring/events?section=not_reviewed", admin)
    assert {"tab_switch", "no_face", "multiple_faces"} <= {e["type"] for e in pending["events"]}
    one, two, three = (e["id"] for e in pending["events"][:3])
    call("POST", f"/api/admin/proctoring/events/{one}/review", admin, {"note": "Reviewed in e2e"})
    call("POST", f"/api/admin/proctoring/events/{two}/delete", admin)
    counts = call("GET", "/api/admin/proctoring/events?section=reviewed", admin)["counts"]
    assert (counts["reviewed"], counts["deleted"]) == (1, 1) and counts["not_reviewed"] >= 1
    call("POST", f"/api/admin/proctoring/events/{one}/unreview", admin)
    call("POST", f"/api/admin/proctoring/events/{two}/keep", admin)
    call("POST", f"/api/admin/proctoring/events/{three}/review", admin, {"note": "Reviewed in e2e"})
    assert [e["id"] for e in call("GET", "/api/admin/proctoring/events?section=reviewed", admin)["events"]] == [three]
    assert any(n["title"] == "Proctoring alert" for n in call("GET", "/api/notifications", admin)["notifications"])
    step("4. Proctoring alerts: Reviewed / Not Reviewed sections, Delete (archive) and Keep (restore)")

    dashboard = call("GET", "/api/student/dashboard", student)
    low = dashboard["readiness"]
    assert low["category"] == "At Risk" and low["ml_probability"] is not None and low["model_version"]
    step(f"6 and 7. Readiness {low['final_score']} ({low['category']}) with model {low['model_version']}")
    assert call("GET", "/api/student/skill-gaps", student)["gaps"]
    recs = call("GET", "/api/student/recommendations", student)["recommendations"]
    assert recs and recs[0]["youtube_id"]
    call("POST", f"/api/student/recommendations/{recs[0]['id']}/watched", student)
    step(f"8 and 9. Skill gaps found; {len(recs)} embedded videos recommended; one marked watched")

    for category in ("aptitude", "programming", "communication"):
        _, result = take(student, database, category, correct=True)
        assert result["score"] == 100
    ready = call("GET", "/api/student/dashboard", student)["readiness"]
    assert ready["category"] == "Ready", ready
    step(f"Reattempt after training raises readiness to {ready['final_score']} ({ready['category']})")

    registered = call("POST", "/api/auth/register-recruiter", body={
        "name": "Rec One", "company_name": "Acme Software", "email": "rec@example.test",
        "password": "Recruit@123"}, expect=201)
    recruiter = registered["token"]
    call("GET", "/api/recruiter/dashboard", recruiter, expect=403)
    call("POST", f"/api/admin/recruiters/{registered['user']['id']}/approve", admin)
    call("GET", "/api/recruiter/dashboard", recruiter)
    step("Recruiter blocked while pending, works after admin approval")

    call("PUT", "/api/recruiter/company", recruiter, {"name": "Acme Software", "industry": "IT"})
    job = {"title": "Backend Developer", "description": "Build REST APIs in Python with a SQL database.",
           "required_skills": ["Python", "SQL", "Flask", "Docker"], "min_readiness": 70, "min_cgpa": 7,
           "eligible_departments": ["Computer"], "openings": 2}
    job_id = call("POST", "/api/recruiter/jobs", recruiter, job, expect=201)["id"]
    assert not call("GET", "/api/student/jobs", student)["matches"]
    call("POST", f"/api/admin/jobs/{job_id}/status", admin, {"status": "active"})
    match = call("GET", "/api/student/jobs", student)["matches"][0]
    assert match["eligible"] and match["matched_skills"] == ["Python", "SQL", "Flask"]
    assert match["missing_skills"] == ["Docker"] and match["similarity"] is not None
    step(f"10 and 11. Eligible; match {match['match_score']}% (matched {', '.join(match['matched_skills'])}; "
         f"missing {', '.join(match['missing_skills'])})")

    call("POST", f"/api/admin/matches/{match['id']}/reject", admin, {"note": "Practise once more."})
    dashboard = call("GET", "/api/student/dashboard", student)
    assert dashboard["rejected"] and any(s["link"] == "/student/training" for s in dashboard["next_steps"])
    assert call("GET", "/api/student/recommendations", student)["recommendations"]
    time.sleep(1.1)  # the re-assessment must be later than the review
    take(student, database, "programming", correct=True)
    assert call("GET", "/api/student/jobs", student)["matches"][0]["approval_status"] == "pending"
    step("12. Not approved: back to training and re-assessment, then returns to the review queue")

    queue = call("GET", "/api/admin/matches?status=pending", admin)["matches"]
    assert queue[0]["readiness"] and queue[0]["eligibility_reasons"] and "alerts" not in queue[0]
    assert call("POST", f"/api/admin/matches/{match['id']}/approve", admin, {})["connection_status"] == "requested"
    assert call("GET", "/api/recruiter/candidates", recruiter)["candidates"] == []
    request_row = call("GET", "/api/recruiter/requests", recruiter)["requests"][0]
    assert request_row["name"] == "Demo Student"
    call("POST", f"/api/recruiter/candidates/{match['id']}/status", recruiter, {"status": "Selected"}, expect=409)
    call("POST", f"/api/recruiter/requests/{match['id']}/accept", recruiter, {})
    assert call("GET", "/api/recruiter/candidates", recruiter)["candidates"][0]["name"] == "Demo Student"
    assert call("GET", "/api/student/jobs", student)["matches"][0]["connection_status"] == "accepted"
    step("12 and 13. Approved; recruiter received the request and accepted; only then is the student connected")

    when = (date.today() + timedelta(days=3)).isoformat()
    interview = call("POST", "/api/recruiter/interviews", recruiter, {
        "match_id": match["id"], "round": "Technical", "date": when, "time": "10:30", "mode": "Online",
        "venue": "https://meet.example.test/x", "instructions": "Keep your resume ready."}, expect=201)["id"]
    notes = call("GET", "/api/notifications", student)["notifications"]
    assert any(n["title"] == "Interview scheduled" and when in n["body"] for n in notes)
    mail = wait_for(lambda: [m for m in SINK.to("demo@example.test") if m["message"]["Subject"].startswith("Interview scheduled")],
                    "the interview email")[0]["message"]
    text = mail.get_payload()
    assert "Demo Student" in text and "Acme Software" in text and date.fromisoformat(when).strftime("%d %B %Y") in text
    assert "10:30 AM" in text and "Online" in text and "https://meet.example.test/x" in text and "Keep your resume ready." in text
    assert "Student Placement Management System" in mail["From"]
    sms = wait_for(lambda: [r for r in GATEWAY.requests if r["form"].get("To") == "+919876543210"], "the interview SMS")[0]
    assert "Acme Software" in sms["form"]["Body"] and "10:30 AM" in sms["form"]["Body"] and "Online" in sms["form"]["Body"]
    log = call("GET", "/api/admin/delivery", admin)["log"]
    assert {(d["channel"], d["status"]) for d in log if d["kind"] == "interview"} == {("email", "sent"), ("sms", "sent")}
    call("PUT", f"/api/recruiter/interviews/{interview}", recruiter, {  # saving the same details again sends nothing new
        "round": "Technical", "date": when, "time": "10:30", "mode": "Online", "venue": "https://meet.example.test/x",
        "instructions": "Keep your resume ready."})
    time.sleep(1)
    assert len([d for d in call("GET", "/api/admin/delivery", admin)["log"] if d["kind"] == "interview"]) == 2
    step("9 and 14. Recruiter scheduled the interview: student got the details by email and SMS, once each")

    call("POST", f"/api/admin/interviews/{interview}/status", admin, {"status": "Completed"})
    call("POST", f"/api/recruiter/candidates/{match['id']}/status", recruiter, {"status": "Rejected"})
    call("POST", f"/api/recruiter/candidates/{match['id']}/status", recruiter, {"status": "Selected", "note": "Offer made"})
    assert call("GET", "/api/student/interviews", student)["interviews"][0]["status"] == "Selected"
    assert call("GET", "/api/student/jobs", student)["matches"][0]["interview_status"] == "Selected"
    updates = [n for n in call("GET", "/api/notifications", admin)["notifications"] if n["title"] == "Interview status updated"]
    assert len(updates) == 2 and "Demo Student" in updates[0]["body"] and "E2E001" in updates[0]["body"]
    assert "Rec One" in updates[0]["body"] and "Interview Selected" in updates[0]["body"]
    step("8 and 15. Recruiter set Interview Rejected then Selected; admin notified with name, ID, recruiter, status and time")

    assert call("GET", "/api/student/report.pdf", student).startswith(b"%PDF")
    students = {s["register_no"]: s["id"] for s in call("GET", "/api/admin/students", admin)["students"]}
    assert call("GET", f"/api/admin/students/{students['E2E001']}/report.pdf", admin).startswith(b"%PDF")
    assert call("GET", f"/api/admin/students/{students['C001']}/report.pdf", admin).startswith(b"%PDF")
    department = next(d for d in call("GET", "/api/admin/reports/departments", admin)["departments"] if d["department"] == "Computer")
    assert department["placed"] == 1 and department["categories"]["Ready"] == 1
    assert call("GET", "/api/admin/reports/departments.pdf", admin).startswith(b"%PDF")
    assert b"Computer" in call("GET", "/api/admin/reports/departments.csv", admin)
    step("16. Individual and department reports (PDF and CSV)")

    retrained = call("POST", "/api/admin/model/retrain", admin,
                     file=("validated.csv", b"ssc_p,hsc_p,degree_p,etest_p,workex,status\n80,80,78,90,Yes,Placed\n"))
    assert retrained["metrics"]["validated_local_rows"] == 2
    step("Admin retrained the model with validated data")


def main():
    global BASE
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    BASE = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        global SINK, GATEWAY
        SINK, GATEWAY = SmtpSink(("sender@example.test", "e2e-app-password")), SmsGateway()
        env = {**os.environ, "DATA_DIR": tmp, "PORT": str(port), "PYTHONIOENCODING": "utf-8",
               "ADMIN_EMAIL": "admin@placement.local", "ADMIN_PASSWORD": "Admin@12345",
               # the fake Gmail and SMS servers started above
               "SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(SINK.port), "SMTP_SECURITY": "none",
               "SMTP_USER": "sender@example.test", "SMTP_PASSWORD": "e2e-app-password",
               "TWILIO_ACCOUNT_SID": "ACtest", "TWILIO_AUTH_TOKEN": "secret", "TWILIO_FROM": "+15005550006",
               "TWILIO_API_BASE": GATEWAY.url}
        # The retrain step overwrites the model, so keep copies and put them back.
        keep = [ROOT / "models" / "readiness" / "model.joblib", ROOT / "ml" / "artifacts" / "metrics.json",
                *(ROOT / "ml" / "artifacts").glob("*.png")]
        saved = {p: p.read_bytes() for p in keep if p.exists()}
        log_path = Path(tmp) / "server.log"
        log = log_path.open("wb")  # a file, not a pipe: an unread pipe would stall the server
        server = subprocess.Popen([sys.executable, "-m", "backend.app"], cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=log)
        try:
            for _ in range(100):
                try:
                    call("GET", "/api/health")
                    break
                except (urllib.error.URLError, ConnectionError):
                    assert server.poll() is None, log_path.read_text(errors="replace")
                    time.sleep(0.2)
            print(f"End-to-end run against {BASE}")
            flow(os.path.join(tmp, "placement.db"), env["ADMIN_EMAIL"], env["ADMIN_PASSWORD"])
            print(f"\nAll {len(PASSED)} checks passed.")
        finally:
            server.terminate()
            server.wait(timeout=15)
            log.close()
            SINK.close()
            GATEWAY.close()
            for path, content in saved.items():
                path.write_bytes(content)


if __name__ == "__main__":
    main()
