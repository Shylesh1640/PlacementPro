import io
import json
import subprocess
import sys
from collections import Counter

from docx import Document

from backend import config
from backend.db import DEFAULT_SETTINGS, connect
from backend.scoring import eligibility, readiness
from backend.scoring.profile_score import profile_score
from backend.services import exam, matching

from .conftest import STUDENT, sign_in, take


def count(table, where="1=1"):
    with connect() as db:
        return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]


def test_fresh_database_holds_only_admin_questions_resources_and_settings(app):
    assert count("users") == 1 and count("users", "role='admin'") == 1
    for table in ("student_profiles", "recruiter_profiles", "companies", "job_descriptions", "attempts",
                  "readiness_scores", "job_matches", "interviews", "notifications"):
        assert count(table) == 0, table
    assert count("questions", "source='original'") == 446
    for category in ("aptitude", "programming", "communication"):
        assert count("questions", f"category='{category}' AND source='added'") >= 40
    assert count("learning_resources") >= 50


def test_original_questions_are_unchanged(app):
    run = subprocess.run([sys.executable, str(config.BACKEND / "seed" / "verify_questions.py")],
                         capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stdout


def test_added_questions_are_well_formed():
    added = json.loads((config.SEED_DIR / "questions_added.json").read_text(encoding="utf-8"))
    assert all(len(set(q["options"])) == 4 and q["answer"] in "ABCD" for q in added)
    assert min(Counter(q["category"] for q in added).values()) >= 40


def test_role_guards(client, admin, student):
    assert client.get("/api/admin/students").status_code == 401
    assert student.get("/api/admin/students").status_code == 403
    assert admin.get("/api/student/dashboard").status_code == 403
    assert student.get("/api/recruiter/dashboard").status_code == 403
    assert client.post("/api/admin/students", json=STUDENT).status_code == 401


def test_students_cannot_self_register_and_must_change_password(client, admin):
    assert client.post("/api/auth/register", json={}).status_code == 404
    admin.post("/api/admin/students", json=STUDENT)
    first = sign_in(client, STUDENT["email"], STUDENT["password"])
    response = first.get("/api/student/onboarding")
    assert response.status_code == 403 and response.json["code"] == "password_change_required"


def test_onboarding_is_mandatory_and_validated(client, admin):
    admin.post("/api/admin/students", json=STUDENT)
    first = sign_in(client, STUDENT["email"], STUDENT["password"])
    token = first.post("/api/auth/change-password", json={
        "current_password": STUDENT["password"], "new_password": "Fresh@1234"}).json["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/student/dashboard", headers=headers).json["code"] == "onboarding_required"
    assert "resume" in client.post("/api/student/onboarding/complete", headers=headers).json["error"]

    def upload(data, name):
        return client.post("/api/student/onboarding/resume", headers=headers,
                           data={"file": (io.BytesIO(data), name)})

    assert upload(b"hello", "cv.txt").status_code == 400
    assert upload(b"not a pdf", "cv.pdf").status_code == 400
    assert upload(b"0" * (7 * 1024 * 1024), "cv.pdf").status_code == 413
    buffer = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Built a Flask application")
    doc.save(buffer)
    assert upload(buffer.getvalue(), "../../evil name.docx").json["resume_name"] == "evil name.docx"
    stored = [p.name for p in config.UPLOAD_DIR.iterdir()]
    assert len(stored) == 1 and "evil" not in stored[0]


def test_recruiter_blocked_until_approved(client, admin):
    response = client.post("/api/auth/register-recruiter", json={
        "name": "Ravi", "company_name": "Acme", "email": "ravi@acme.test", "password": "Recruit@123"})
    headers = {"Authorization": f"Bearer {response.json['token']}"}
    blocked = client.get("/api/recruiter/dashboard", headers=headers)
    assert blocked.status_code == 403 and blocked.json["code"] == "pending_verification"
    uid = response.json["user"]["id"]
    assert admin.post(f"/api/admin/recruiters/{uid}/approve").status_code == 200
    assert client.get("/api/recruiter/dashboard", headers=headers).status_code == 200


def test_only_one_admin(app):
    import sqlite3

    import pytest
    with connect() as db, pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO users(role,name,email,password_hash) VALUES('admin','x','x@x.test','x')")


def test_below_threshold_gives_videos_and_reattempt(student):
    for category in ("aptitude", "programming", "communication"):
        assert take(student, category, correct=False)["score"] == 0
    recs = student.get("/api/student/recommendations").json["recommendations"]
    assert recs and all(len(r["youtube_id"]) == 11 for r in recs)
    assert student.post(f"/api/student/recommendations/{recs[0]['id']}/watched").status_code == 200
    assert student.get("/api/student/dashboard").json["readiness"]["category"] == "At Risk"
    assert take(student, "aptitude", correct=True)["score"] == 100
    attempts = student.get("/api/student/assessments").json["assessments"][0]["attempts"]
    assert [a["attempt_no"] for a in attempts] == [2, 1]


def test_answers_are_never_sent_to_the_student(student):
    attempt_id = student.post("/api/student/assessments/aptitude/start",
                              json={"camera": "granted"}).json["attempt_id"]
    paper = student.get(f"/api/student/attempts/{attempt_id}").json
    assert len(paper["questions"]) == 20
    assert all("answer" not in q for q in paper["questions"])


def test_late_answers_are_not_counted(student):
    attempt_id = student.post("/api/student/assessments/aptitude/start",
                              json={"camera": "granted"}).json["attempt_id"]
    with connect() as db:
        db.execute("UPDATE attempts SET expires_at='2000-01-01T00:00:00Z'")
        key = dict(db.execute("SELECT id, answer FROM questions").fetchall())
        ids = [r[0] for r in db.execute("SELECT question_id FROM attempt_answers")]
    result = student.post(f"/api/student/attempts/{attempt_id}/submit",
                          json={"answers": {str(i): key[i] for i in ids}})
    assert result.json["score"] == 0


def test_proctoring_events_are_stored_and_reviewable(admin, student):
    attempt_id = student.post("/api/student/assessments/aptitude/start",
                              json={"camera": "denied"}).json["attempt_id"]
    for event in ("tab_switch", "no_face", "multiple_faces", "copy_paste"):
        assert student.post(f"/api/student/attempts/{attempt_id}/events", json={"type": event}).status_code == 200
    assert student.post(f"/api/student/attempts/{attempt_id}/events", json={"type": "nope"}).status_code == 400
    events = admin.get("/api/admin/proctoring/events").json["events"]
    assert {e["type"] for e in events} == {"camera_denied", "tab_switch", "no_face", "multiple_faces", "copy_paste"}
    assert admin.post(f"/api/admin/proctoring/events/{events[0]['id']}/review",
                      json={"note": "checked"}).status_code == 200
    assert admin.get(f"/api/admin/proctoring/attempts/{attempt_id}").json["flagged"]


def test_camera_required_blocks_but_still_logs(admin, student):
    rules = admin.get("/api/admin/settings").json["proctoring"]
    rules["camera_required"] = True
    assert admin.put("/api/admin/settings/proctoring", json={"value": rules}).status_code == 200
    response = student.post("/api/student/assessments/aptitude/start", json={"camera": "denied"})
    assert response.status_code == 403
    assert count("attempts") == 0 and count("proctor_events", "type='camera_denied'") == 1


def test_original_questions_cannot_be_edited_or_deleted(admin):
    original = admin.get("/api/admin/questions?source=original").json["questions"][0]
    assert admin.delete(f"/api/admin/questions/{original['id']}").status_code == 409
    assert admin.put(f"/api/admin/questions/{original['id']}", json=original).status_code == 409
    assert admin.post(f"/api/admin/questions/{original['id']}/active", json={"active": False}).status_code == 200


def test_settings_are_validated(admin):
    value = admin.get("/api/admin/settings").json["readiness"]
    value["ml_blend"] = 3
    assert admin.put("/api/admin/settings/readiness", json={"value": value}).status_code == 400
    assert admin.put("/api/admin/settings/profile_weights", json={"value": {"academics": 1}}).status_code == 400


def test_profile_score_formula():
    weights = DEFAULT_SETTINGS["profile_weights"]
    profile = {"cgpa": 10, "tenth_pct": 100, "twelfth_pct": 100, "backlogs": 0}
    full = {"skills": range(8), "projects": range(3), "internships": range(2), "certifications": range(3),
            "resume_path": "x", "github": "g", "linkedin": "l"}
    assert profile_score(profile, full, weights)["score"] == 100
    assert profile_score(profile, {}, weights)["score"] == 35


def test_readiness_categories_and_blend():
    settings = DEFAULT_SETTINGS["readiness"]
    assert [readiness.category_for(s, settings) for s in (80, 79.9, 60, 59.9)] == \
        ["Ready", "Needs Improvement", "Needs Improvement", "At Risk"]
    assert readiness.final_score(70, 1.0, settings) == 79
    assert readiness.final_score(70, None, settings) == 70


def test_eligibility_criteria():
    job = {"min_readiness": 60, "min_cgpa": 7, "max_backlogs": 0, "eligible_departments": ["Computer"]}
    latest = {"category": "Ready", "final_score": 85}
    good = {"cgpa": 8, "department": "Computer", "backlogs": 0}
    assert eligibility.check(good, latest, job, ["Ready"])[0]
    for change in ({"cgpa": 6}, {"department": "Civil"}, {"backlogs": 1}):
        assert not eligibility.check({**good, **change}, latest, job, ["Ready"])[0]
    assert not eligibility.check(good, None, job, ["Ready"])[0]


def test_skill_overlap_is_exact():
    matched, missing = matching.skill_overlap(["JavaScript", "SQL", "Docker", "Java", "C"], ["JS", "MySQL"],
                                              "Wrote a javascript game")
    assert matched == ["JavaScript", "SQL"] and missing == ["Docker", "Java", "C"]


def test_embedding_model_ranks_related_text_higher():
    assert matching.available(), "run npm run setup"
    job = "Backend developer building REST APIs in Python"
    assert matching.similarity("Python Flask web services", job) > matching.similarity("Civil site surveying", job)


def test_papers_are_random_and_keep_anchored_options():
    rows = [{"id": i, "topic": f"t{i % 10}"} for i in range(200)]
    first, second = ([q["id"] for q in exam.pick_questions(rows, 20)] for _ in range(2))
    assert len(set(first)) == 20 and first != second
    anchored = {"option_a": "1", "option_b": "2", "option_c": "3", "option_d": "All of the above"}
    assert exam.option_order(anchored) == ["A", "B", "C", "D"]


def test_admin_manages_students_and_access(client, admin):
    header = "name,email,register_no,department,semester,cgpa,tenth_pct,twelfth_pct,backlogs,phone,password\n"
    rows = ("Bala K,bala@example.test,R100,Civil,3,7.1,70,68,0,,Temp@1234\n"
            "Bad Row,bad@example.test,R101,Civil,3,17,70,68,0,,Temp@1234\n")
    result = admin.post("/api/admin/students/csv",
                        data={"file": (io.BytesIO((header + rows).encode()), "students.csv")}).json
    assert result["created"] == 1 and result["failed"][0]["row"] == 3
    uid = admin.get("/api/admin/students").json["students"][0]["id"]
    profile = admin.get(f"/api/admin/students/{uid}").json["profile"]
    assert admin.put(f"/api/admin/students/{uid}", json={**profile, "cgpa": 9.1}).status_code == 200
    assert admin.get(f"/api/admin/students/{uid}").json["profile"]["cgpa"] == 9.1

    session = sign_in(client, "bala@example.test", "Temp@1234")
    assert admin.post(f"/api/admin/users/{uid}/status", json={"status": "disabled"}).status_code == 200
    assert session.get("/api/auth/me").status_code == 401
    login = {"email": "bala@example.test", "password": "Temp@1234"}
    assert client.post("/api/auth/login", json=login).status_code == 403
    admin.post(f"/api/admin/users/{uid}/status", json={"status": "active"})
    assert admin.post(f"/api/admin/users/{uid}/reset-password", json={"password": "Other@5678"}).status_code == 200
    assert sign_in(client, "bala@example.test", "Other@5678").get("/api/auth/me").json["user"]["must_change_password"]
    assert admin.delete(f"/api/admin/students/{uid}").status_code == 200
    assert count("users") == 1 and count("student_profiles") == 0


def test_sample_companies_and_erase(admin, student):
    added = admin.post("/api/admin/data/sample-companies").json
    assert added == {"companies": 7, "jobs": 17}
    assert admin.post("/api/admin/data/sample-companies").json == {"companies": 0, "jobs": 0}
    take(student, "aptitude")
    url = "/api/admin/data/erase"
    everything = [c["key"] for c in admin.get("/api/admin/data/choices").json["choices"]]
    good = {"confirm": "ERASE", "password": config.ADMIN_PASSWORD}
    assert student.post(url, json={**good, "items": everything}).status_code == 403
    assert admin.post(url, json={**good, "items": everything, "confirm": "yes"}).status_code == 400
    assert admin.post(url, json={**good, "items": everything, "password": "wrong"}).status_code == 403
    assert admin.post(url, json={**good, "items": []}).status_code == 400
    assert admin.post(url, json={**good, "items": ["questions"]}).status_code == 400
    assert count("companies") == 7 and count("attempts") == 1

    # Only what is ticked goes.
    result = admin.post(url, json={**good, "items": ["companies"]})
    assert result.status_code == 200, result.json
    assert count("companies") == 0 and count("job_descriptions") == 0
    assert count("student_profiles") == 1 and count("attempts") == 1
    assert (config.DATA_DIR / "backups" / result.json["backup"]).exists()

    admin.post("/api/admin/data/sample-companies")
    admin.post(url, json={**good, "items": ["results", "questions"]})
    assert count("attempts") == 0 and count("student_profiles") == 1 and count("companies") == 7

    assert admin.post(url, json={**good, "items": everything}).status_code == 200
    for table in ("student_profiles", "companies", "job_descriptions", "attempts", "job_matches", "notifications"):
        assert count(table) == 0, table
    assert count("users") == 1 and count("questions") == 587 and count("learning_resources") >= 50
    assert count("settings") == 6
