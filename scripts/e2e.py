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
from datetime import date, timedelta
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[1]
BASE = ""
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


def flow(database, admin_email, admin_password):
    login = lambda email, password, role: call("POST", "/api/auth/login",
                                               body={"email": email, "password": password, "role": role})
    admin = login(admin_email, admin_password, "admin")["token"]
    step("Login with role selection (admin)")

    call("POST", "/api/admin/students", admin, {
        "name": "Demo Student", "email": "demo@example.test", "register_no": "E2E001", "department": "Computer",
        "semester": 5, "cgpa": 8.4, "tenth_pct": 85, "twelfth_pct": 81, "password": "Temp@1234"}, expect=201)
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
    events = call("GET", "/api/admin/proctoring/events?reviewed=0", admin)["events"]
    assert {"tab_switch", "no_face", "multiple_faces"} <= {e["type"] for e in events}
    call("POST", f"/api/admin/proctoring/events/{events[0]['id']}/review", admin, {"note": "Reviewed in e2e"})
    assert any(n["title"] == "Proctoring alert" for n in call("GET", "/api/notifications", admin)["notifications"])
    step("4. Proctoring events stored, flagged to the placement team and reviewed")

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
    assert queue[0]["readiness"] and queue[0]["alerts"] and queue[0]["eligibility_reasons"]
    call("POST", f"/api/admin/matches/{match['id']}/approve", admin, {})
    assert call("GET", "/api/recruiter/candidates", recruiter)["candidates"][0]["name"] == "Demo Student"
    step("12 and 13. Approved on the evidence; student connected to company and role")

    when = (date.today() + timedelta(days=3)).isoformat()
    interview = call("POST", "/api/admin/interviews", admin, {
        "match_id": match["id"], "round": "Technical", "date": when, "time": "10:30", "mode": "Online",
        "venue": "https://meet.example.test/x"}, expect=201)["id"]
    notes = call("GET", "/api/notifications", student)["notifications"]
    assert any(n["title"] == "Interview scheduled" and when in n["body"] for n in notes)
    step("14. Interview scheduled; student notified in-app")

    call("POST", f"/api/admin/interviews/{interview}/status", admin, {"status": "Selected"}, expect=409)
    call("POST", f"/api/admin/interviews/{interview}/status", admin, {"status": "Completed"})
    call("POST", f"/api/admin/interviews/{interview}/status", admin, {"status": "Selected", "outcome": "Offer made"})
    assert call("GET", "/api/student/interviews", student)["interviews"][0]["status"] == "Selected"
    step("15. Scheduled -> Completed -> Selected recorded")

    assert call("GET", "/api/student/report.pdf", student).startswith(b"%PDF")
    uid = call("GET", "/api/admin/students", admin)["students"][0]["id"]
    assert call("GET", f"/api/admin/students/{uid}/report.pdf", admin).startswith(b"%PDF")
    department = call("GET", "/api/admin/reports/departments", admin)["departments"][0]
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
        env = {**os.environ, "DATA_DIR": tmp, "PORT": str(port), "PYTHONIOENCODING": "utf-8",
               "ADMIN_EMAIL": "admin@placement.local", "ADMIN_PASSWORD": "Admin@12345", "SMTP_HOST": ""}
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
            for path, content in saved.items():
                path.write_bytes(content)


if __name__ == "__main__":
    main()
