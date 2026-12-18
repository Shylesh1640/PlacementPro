"""JWT authentication and role guards."""
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Blueprint, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import config
from .db import execute, one, query
from .util import ApiError, body, number, rate_limit, require, valid_email

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
TOKEN_HOURS = 12
_failures: dict[str, list[float]] = {}


def issue_token(user) -> str:
    return jwt.encode({"sub": str(user["id"]), "v": user["token_version"],
                       "exp": int(time.time()) + TOKEN_HOURS * 3600},
                      config.secret_key(), algorithm="HS256")


def current_user():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        raise ApiError("Please sign in.", 401)
    try:
        claims = jwt.decode(header[7:], config.secret_key(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise ApiError("Your session has expired. Please sign in again.", 401)
    user = one("SELECT * FROM users WHERE id=?", (claims["sub"],))
    if not user or user["token_version"] != claims["v"] or user["status"] == "disabled":
        raise ApiError("Your session is no longer valid. Please sign in again.", 401)
    return user


def roles(*allowed, allow_password_change=False, allow_unverified=False, allow_onboarding=True):
    """Guard an endpoint by role and account state."""
    def wrap(fn):
        @wraps(fn)
        def inner(*args, **kwargs):
            user = current_user()
            if allowed and user["role"] not in allowed:
                raise ApiError("You do not have access to this.", 403)
            if user["must_change_password"] and not allow_password_change:
                raise ApiError("Change your temporary password first.", 403, code="password_change_required")
            if user["role"] == "recruiter" and user["status"] != "active" and not allow_unverified:
                raise ApiError("Your account is awaiting verification.", 403, code="pending_verification")
            if user["role"] == "student" and not allow_onboarding:
                row = one("SELECT completed FROM student_onboarding WHERE user_id=?", (user["id"],))
                if not row or not row["completed"]:
                    raise ApiError("Complete your onboarding first.", 403, code="onboarding_required")
            g.user = user
            return fn(*args, **kwargs)
        return inner
    return wrap


def check_password_strength(password: str):
    if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ApiError("Password needs at least 8 characters with a letter and a number.")


def session_user(user) -> dict:
    out = {k: user[k] for k in ("id", "role", "status", "name", "email")}
    out["must_change_password"] = bool(user["must_change_password"])
    if user["role"] == "student":
        row = one("SELECT completed FROM student_onboarding WHERE user_id=?", (user["id"],))
        out["onboarding_completed"] = bool(row and row["completed"])
    return out


@bp.post("/login")
def login():
    data = body()
    email, password = require(data, "email"), require(data, "password", strip=False)
    key = f"{request.remote_addr}|{email.lower()}"
    recent = [t for t in _failures.get(key, []) if time.time() - t < 300]
    if len(recent) >= 8:
        raise ApiError("Too many failed attempts. Try again in a few minutes.", 429)
    user = one("SELECT * FROM users WHERE email=?", (email,))
    if not user or not check_password_hash(user["password_hash"], password):
        _failures[key] = recent + [time.time()]
        raise ApiError("Incorrect email or password.", 401)
    if user["status"] == "disabled":
        raise ApiError("This account has been disabled. Contact the placement office.", 403)
    role = data.get("role")
    if role and role != user["role"]:
        raise ApiError(f"This account is not a {role} account. Choose the right role.", 403)
    _failures.pop(key, None)
    return {"token": issue_token(user), "user": session_user(user)}


@bp.post("/register-recruiter")
def register_recruiter():
    data = body()
    name, company = require(data, "name", max_len=100), require(data, "company_name", max_len=120)
    email, password = require(data, "email", max_len=150), require(data, "password", strip=False)
    valid_email(email)
    check_password_strength(password)
    if one("SELECT 1 FROM users WHERE email=?", (email,)):
        raise ApiError("An account with this email already exists.", 409)
    uid = execute("INSERT INTO users(role,status,name,email,password_hash) VALUES('recruiter','pending',?,?,?)",
                  (name, email, generate_password_hash(password)))
    execute("INSERT INTO recruiter_profiles(user_id,company_name,designation,phone) VALUES(?,?,?,?)",
            (uid, company, str(data.get("designation") or "")[:100], str(data.get("phone") or "")[:20]))
    from .services.notify import notify_admin
    notify_admin("New recruiter awaiting verification", f"{name} from {company} registered.",
                 "/admin/recruiters")
    user = one("SELECT * FROM users WHERE id=?", (uid,))
    return {"token": issue_token(user), "user": session_user(user)}, 201


@bp.get("/me")
@roles(allow_password_change=True, allow_unverified=True)
def me():
    return {"user": session_user(g.user)}


@bp.post("/change-password")
@roles(allow_password_change=True, allow_unverified=True)
def change_password():
    data = body()
    current = require(data, "current_password", strip=False)
    new = require(data, "new_password", strip=False)
    if not check_password_hash(g.user["password_hash"], current):
        raise ApiError("Current password is incorrect.")
    check_password_strength(new)
    if new == current:
        raise ApiError("Choose a password different from the current one.")
    execute("UPDATE users SET password_hash=?, must_change_password=0, token_version=token_version+1 WHERE id=?",
            (generate_password_hash(new), g.user["id"]))
    user = one("SELECT * FROM users WHERE id=?", (g.user["id"],))
    return {"token": issue_token(user), "user": session_user(user)}


# ── Student sign-up and account recovery ────────────────────────────────────

CODE_MINUTES = 10
MAX_CODE_TRIES = 5
GENERIC_RESET = ("If a student account with that email exists, a 6-digit code has been sent to it. "
                 f"The code expires in {CODE_MINUTES} minutes.")


def _ip() -> str:
    return request.remote_addr or "unknown"


def _code_hash(user_id: int, code: str) -> str:
    return hmac.new(config.secret_key().encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _active_student(email: str):
    return one("SELECT * FROM users WHERE email=? AND role='student' AND status='active'", (email,))


@bp.post("/register-student")
def register_student():
    """Students create their own account. Academic details are completed in the first-login wizard."""
    rate_limit(f"signup:{_ip()}", 10, 3600, "Too many sign-ups from this device. Please try again later.")
    data = body()
    name = require(data, "name", max_len=100)
    age = number(data, "age", 15, 60, integer=True)
    email = require(data, "email", max_len=150)
    valid_email(email)
    password, confirm = require(data, "password", strip=False), require(data, "confirm_password", strip=False)
    if password != confirm:
        raise ApiError("Password and Confirm Password do not match.")
    check_password_strength(password)
    if one("SELECT 1 FROM users WHERE email=?", (email,)):
        raise ApiError("An account with this email already exists. Sign in, or use Forgot password.", 409)
    uid = execute("INSERT INTO users(role,status,name,email,password_hash) VALUES('student','active',?,?,?)",
                  (name, email, generate_password_hash(password)))
    execute("INSERT INTO student_profiles(user_id,age,self_registered) VALUES(?,?,1)", (uid, age))
    execute("INSERT INTO student_onboarding(user_id) VALUES(?)", (uid,))
    from .services.notify import notify_admin
    notify_admin("New student registered", f"{name} created an account and will complete their profile.", "/admin/students")
    return {"registered": True, "message": "Account created. You can now sign in."}, 201


@bp.post("/forgot-password")
def forgot_password():
    """Email a one-time code. The answer is the same whether or not the account exists."""
    from .services import delivery
    data = body()
    email = require(data, "email", max_len=150)
    rate_limit(f"forgot:{_ip()}", 10, 3600)
    user = _active_student(email)
    if user:
        try:
            rate_limit(f"forgot-user:{user['id']}", 3, 3600)
        except ApiError:
            return {"message": GENERIC_RESET}          # stay silent: do not reveal the account exists
        execute("UPDATE password_resets SET used=1 WHERE user_id=?", (user["id"],))
        code = f"{secrets.randbelow(10**6):06d}"
        expires = (datetime.now(timezone.utc) + timedelta(minutes=CODE_MINUTES)).isoformat(timespec="seconds")
        execute("INSERT INTO password_resets(user_id,code_hash,expires_at) VALUES(?,?,?)",
                (user["id"], _code_hash(user["id"], code), expires))
        delivery.queue("password_reset", "email", user["email"], "\n".join([
            f"Hello {user['name']},", "",
            f"Your password reset code is {code}.", f"It expires in {CODE_MINUTES} minutes and works once.", "",
            "If you did not ask for this, ignore this email: your password has not changed.", "",
            "Student Placement Management System"]),
            subject="Your password reset code", user_id=user["id"], secret=True)
    return {"message": GENERIC_RESET}


@bp.post("/reset-password")
def reset_password():
    data = body()
    email, code = require(data, "email", max_len=150), require(data, "code", max_len=10)
    new, confirm = require(data, "new_password", strip=False), require(data, "confirm_password", strip=False)
    rate_limit(f"reset:{_ip()}", 20, 3600)
    if new != confirm:
        raise ApiError("The new password and its confirmation do not match.")
    check_password_strength(new)
    failure = ApiError("The code is incorrect or has expired. Request a new one.")
    user = _active_student(email)
    if not user:
        raise failure
    row = one("SELECT * FROM password_resets WHERE user_id=? AND used=0 ORDER BY id DESC LIMIT 1", (user["id"],))
    if not row or row["attempts"] >= MAX_CODE_TRIES or datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        raise failure
    if not hmac.compare_digest(row["code_hash"], _code_hash(user["id"], code.strip())):
        execute("UPDATE password_resets SET attempts=attempts+1 WHERE id=?", (row["id"],))
        from .db import get_db
        get_db().commit()                              # count the wrong guess although the request is refused
        raise failure
    execute("UPDATE password_resets SET used=1 WHERE user_id=?", (user["id"],))
    execute("UPDATE users SET password_hash=?, must_change_password=0, token_version=token_version+1 WHERE id=?",
            (generate_password_hash(new), user["id"]))
    from .services.notify import notify
    notify(user["id"], "Password changed", "Your password was changed using a reset code.")
    return {"message": "Password updated. You can now sign in."}


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    name, _, tld = domain.rpartition(".")
    hide = lambda t: (t[0] + "***" + (t[-1] if len(t) > 2 else "")) if t else ""
    return f"{hide(local)}@{hide(name)}.{tld}"


@bp.post("/forgot-email")
def forgot_email():
    """Self-service recovery: the student proves who they are with their name and registered mobile number
    (plus register number if they gave one). Only a masked hint of the email is shown, never the full address."""
    from .services import delivery
    data = body()
    name = require(data, "name", max_len=100)
    phone = delivery.normalize_phone(require(data, "phone", max_len=30))
    register_no = str(data.get("register_no") or "").strip()
    rate_limit(f"forgot-email:{_ip()}", 8, 3600, "Too many attempts. Ask the placement office for help instead.")
    if not phone:
        raise ApiError("Enter a valid registered mobile number.")
    rate_limit(f"forgot-email-phone:{phone}", 5, 3600, "Too many attempts. Ask the placement office for help instead.")
    candidates = query("SELECT u.email, p.phone, p.register_no FROM users u JOIN student_profiles p ON p.user_id=u.id "
                       "WHERE u.role='student' AND u.status='active' AND p.phone IS NOT NULL AND lower(u.name)=lower(?)",
                       (name,))
    found = [c for c in candidates if delivery.normalize_phone(c["phone"]) == phone
             and (not register_no or (c["register_no"] or "").lower() == register_no.lower())]
    if len(found) != 1:
        return {"found": False, "message": "We could not match those details. Check them, or ask the placement office to help."}
    return {"found": True, "email_hint": _mask_email(found[0]["email"])}


@bp.post("/recovery-help")
def recovery_help():
    """Administrator-assisted recovery: the request goes to the placement office, who verify the person."""
    data = body()
    name, phone = require(data, "name", max_len=100), require(data, "phone", max_len=30)
    note = str(data.get("note") or "").strip()[:500]
    rate_limit(f"recovery-help:{_ip()}", 3, 3600, "You have already sent requests. Please wait for the placement office.")
    from .services.notify import notify_admin
    notify_admin("Account recovery request",
                 f"Name: {name} | Mobile: {phone} | Note: {note or '-'}. Verify who this is before sharing the email "
                 f"or resetting the password.", "/admin/students")
    return {"message": "Your request was sent to the placement office. They will contact you."}
