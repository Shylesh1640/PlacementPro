"""SQLite access, schema creation and first-run seeding."""
import json
import re
import sqlite3

from flask import g, has_app_context
from werkzeug.security import generate_password_hash

from . import config, migrations

DEFAULT_SETTINGS = {
    "profile_weights": {"academics": 35, "skills": 20, "projects": 15,
                        "internships": 15, "certifications": 10, "resume_links": 5},
    "readiness": {
        "weights": {"profile": 25, "aptitude": 25, "programming": 30, "communication": 20},
        "ml_blend": 0.30,            # share of the ML probability in the final score
        "ready_min": 80,
        "needs_improvement_min": 60,
    },
    "assessment": {"score_policy": "best", "gap_threshold": 60},
    "proctoring": {
        "camera_required": False,
        "debounce_seconds": 3,
        "flag_points": 6,
        "rules": {
            "tab_switch":      {"enabled": True, "severity": "high",   "weight": 3},
            "fullscreen_exit": {"enabled": True, "severity": "medium", "weight": 2},
            "copy_paste":      {"enabled": True, "severity": "medium", "weight": 2},
            "no_face":         {"enabled": True, "severity": "high",   "weight": 3},
            "multiple_faces":  {"enabled": True, "severity": "high",   "weight": 4},
            "camera_denied":   {"enabled": True, "severity": "high",   "weight": 4},
        },
    },
    "matching": {"similarity_weight": 50, "skill_weight": 50,
                 "eligible_categories": ["Ready", "Needs Improvement"]},
    # Email and SMS stay off until the admin has sent a successful test message.
    "delivery": {"email_enabled": False, "email_tested": False, "sms_enabled": False, "sms_tested": False},
}

ASSESSMENTS = [
    ("aptitude", "Aptitude Assessment", 25, 20),
    ("programming", "Programming Assessment", 30, 20),
    ("communication", "Communication Assessment", 20, 20),
]

FALLBACK_NUMBERING = re.compile(r"Q\d+\.\s")

TOPIC_ALIASES = {
    "Work & Time": "Time & Work",
    "Simple Interest": "Simple & Compound Interest",
    "Sorting": "Sorting & Searching",
    "OS Concepts": "Operating Systems",
}


def connect(path=None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if not has_app_context():
        return connect()
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(exc=None):
    conn = g.pop("db", None)
    pending = g.pop("deliveries", [])
    if conn is not None:
        if exc is None:
            conn.commit()
        else:
            conn.rollback()
            pending = []
        conn.close()
    if pending:
        from .services import delivery
        delivery.dispatch_async(pending)


def query(sql, args=()):
    return [dict(r) for r in get_db().execute(sql, args).fetchall()]


def one(sql, args=()):
    row = get_db().execute(sql, args).fetchone()
    return dict(row) if row else None


def execute(sql, args=()) -> int:
    return get_db().execute(sql, args).lastrowid


def get_setting(key, conn=None):
    row = (conn or get_db()).execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else DEFAULT_SETTINGS[key]


def set_setting(key, value):
    execute("INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))


def load_json(name):
    path = config.SEED_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def seed_questions(conn):
    for q in load_json("questions.json") + load_json("questions_added.json"):
        conn.execute(
            "INSERT INTO questions(category,topic,difficulty,question,option_a,option_b,"
            "option_c,option_d,answer,source,active) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (q["category"], TOPIC_ALIASES.get(q["topic"], q["topic"]), q["difficulty"],
             q["question"], *q["options"], q["answer"], q["source"],
             # The old offline fallback list carries "Q1." numbering in its text. It is
             # kept word for word, but left out of papers until an admin activates it.
             0 if FALLBACK_NUMBERING.match(q["question"]) else 1))


def init_db(verbose=True) -> bool:
    """Create the database if needed and seed it. Returns True when the admin was created."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    existing = config.DB_PATH.exists() and config.DB_PATH.stat().st_size > 0
    if existing:
        migrations.migrate(config.DB_PATH)          # upgrade an older database before the schema runs
    conn = connect()
    created_admin = False
    try:
        conn.executescript((config.BACKEND / "schema.sql").read_text(encoding="utf-8"))
        conn.execute(f"PRAGMA user_version = {migrations.LATEST}")
        if not conn.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            conn.execute(
                "INSERT INTO users(role,status,name,email,password_hash) VALUES('admin','active',?,?,?)",
                ("Placement Officer", config.ADMIN_EMAIL, generate_password_hash(config.ADMIN_PASSWORD)))
            created_admin = True
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value)))
        for row in ASSESSMENTS:
            conn.execute("INSERT OR IGNORE INTO assessments(category,title,duration_min,num_questions) "
                         "VALUES(?,?,?,?)", row)
        if not conn.execute("SELECT 1 FROM questions LIMIT 1").fetchone():
            seed_questions(conn)
        for r in load_json("resources.json"):
            conn.execute(
                "INSERT OR IGNORE INTO learning_resources(category,topic,band,title,channel,youtube_id) "
                "VALUES(?,?,?,?,?,?)",
                (r["category"], r["topic"], r["band"], r["title"], r.get("channel"), r["youtube_id"]))
        conn.commit()
    finally:
        conn.close()
    if created_admin and verbose:
        line = "=" * 56
        print(f"\n{line}\n  Admin account created\n  Email:    {config.ADMIN_EMAIL}\n"
              f"  Password: {config.ADMIN_PASSWORD}\n{line}\n", flush=True)
    return created_admin
