import pytest

from backend import auth, config
from backend.app import create_app
from backend.db import connect

ADMIN = {"email": config.ADMIN_EMAIL, "password": config.ADMIN_PASSWORD}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "placement.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    auth._failures.clear()
    return create_app()


@pytest.fixture
def client(app):
    return app.test_client()


class Session:
    def __init__(self, client, token):
        self.client, self.headers = client, {"Authorization": f"Bearer {token}"}

    def __getattr__(self, method):
        def call(url, **kwargs):
            return getattr(self.client, method)(url, headers=self.headers, **kwargs)
        return call


def sign_in(client, email, password):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.json
    return Session(client, response.json["token"])


STUDENT = {"name": "Asha R", "email": "asha@example.test", "register_no": "R001", "department": "Computer",
           "semester": 5, "cgpa": 8.2, "tenth_pct": 82, "twelfth_pct": 79, "phone": "9876543210",
           "password": "Temp@1234"}


@pytest.fixture
def admin(client):
    return sign_in(client, **ADMIN)


@pytest.fixture
def student(client, admin):
    """A student who has changed the temporary password and finished onboarding."""
    assert admin.post("/api/admin/students", json=STUDENT).status_code == 201
    first = sign_in(client, STUDENT["email"], STUDENT["password"])
    token = first.post("/api/auth/change-password",
                       json={"current_password": STUDENT["password"], "new_password": "Fresh@1234"}).json["token"]
    session = Session(client, token)
    session.put("/api/student/onboarding", json={"skills": ["Python", "SQL"], "communication_rating": 4,
                                                 "preferred_roles": ["Developer"]})
    with connect() as db:
        db.execute("UPDATE student_onboarding SET resume_path='test.pdf', resume_name='test.pdf'")
    assert session.post("/api/student/onboarding/complete").status_code == 200
    return session


def take(session, category, correct=True):
    """Sit a whole assessment, answering everything right or everything wrong."""
    attempt_id = session.post(f"/api/student/assessments/{category}/start",
                              json={"camera": "granted"}).json["attempt_id"]
    paper = session.get(f"/api/student/attempts/{attempt_id}").json
    with connect() as db:
        key = dict(db.execute("SELECT id, answer FROM questions").fetchall())
    answers = {str(q["id"]): key[q["id"]] if correct else next(k for k in "ABCD" if k != key[q["id"]])
               for q in paper["questions"]}
    result = session.post(f"/api/student/attempts/{attempt_id}/submit", json={"answers": answers})
    assert result.status_code == 200, result.json
    return result.json


# ── Email and SMS stand-ins ──────────────────────────────────────────────────

from .fakes import SmsGateway, SmtpSink  # noqa: E402

SENDER = "sender@example.test"


@pytest.fixture
def smtp(monkeypatch):
    sink = SmtpSink((SENDER, "apppassword1234"))
    for key, value in {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(sink.port), "SMTP_SECURITY": "none",
                       "SMTP_USER": SENDER, "SMTP_PASSWORD": "apppa ssword 1234",   # spaces are ignored
                       "SMTP_FROM_NAME": "Student Placement Management System"}.items():
        monkeypatch.setenv(key, value)
    yield sink
    sink.close()


@pytest.fixture
def sms(monkeypatch):
    gateway = SmsGateway()
    for key, value in {"TWILIO_ACCOUNT_SID": "ACtest", "TWILIO_AUTH_TOKEN": "secret", "TWILIO_FROM": "+15005550006",
                       "TWILIO_API_BASE": gateway.url}.items():
        monkeypatch.setenv(key, value)
    yield gateway
    gateway.close()


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """No real credentials leak in from .env, and rate limits start fresh."""
    from backend import util
    from backend.services import delivery
    for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM",
                "TWILIO_MESSAGING_SERVICE_SID"):
        monkeypatch.delenv(key, raising=False)
    util._hits.clear()
    yield
    delivery.drain()
