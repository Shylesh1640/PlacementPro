"""JWT authentication and role guards."""
import re
import time
from functools import wraps

import jwt
from flask import Blueprint, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from . import config
from .db import execute, one
from .util import ApiError, body, require, valid_email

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
