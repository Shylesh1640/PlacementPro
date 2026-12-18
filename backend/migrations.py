"""Database versions. `PRAGMA user_version` records how far a database has been upgraded.

A new database is created straight from schema.sql (the latest shape) and stamped with LATEST.
A database made by an older release is upgraded in place by the steps below, after a backup.
"""
import shutil
import sqlite3
from datetime import datetime

from . import config

LATEST = 2


def _columns(conn, table):
    return {r[1]: r for r in conn.execute(f"PRAGMA table_info({table})")}


def _add(conn, table, name, definition):
    if name not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def _v2(conn):
    """Self-registration, alert archiving, recruiter acceptance, interview details, delivery log."""
    if _columns(conn, "student_profiles")["register_no"][3]:        # register_no was NOT NULL: rebuild
        for statement in (
            """CREATE TABLE student_profiles_new (
                 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                 register_no TEXT UNIQUE, department TEXT, semester INTEGER, cgpa REAL,
                 tenth_pct REAL, twelfth_pct REAL, backlogs INTEGER NOT NULL DEFAULT 0, phone TEXT,
                 age INTEGER, self_registered INTEGER NOT NULL DEFAULT 0)""",
            """INSERT INTO student_profiles_new(user_id,register_no,department,semester,cgpa,tenth_pct,
                 twelfth_pct,backlogs,phone)
               SELECT user_id,register_no,department,semester,cgpa,tenth_pct,twelfth_pct,backlogs,phone
               FROM student_profiles""",
            "DROP TABLE student_profiles",
            "ALTER TABLE student_profiles_new RENAME TO student_profiles",
        ):
            conn.execute(statement)
    _add(conn, "proctor_events", "deleted_at", "TEXT")
    _add(conn, "proctor_events", "deleted_by", "INTEGER REFERENCES users(id)")
    _add(conn, "job_matches", "connection_status",
         "TEXT NOT NULL DEFAULT 'none' CHECK (connection_status IN ('none','requested','accepted','rejected'))")
    _add(conn, "job_matches", "connection_note", "TEXT")
    _add(conn, "job_matches", "connection_at", "TEXT")
    _add(conn, "job_matches", "interview_status", "TEXT CHECK (interview_status IN ('Selected','Rejected'))")
    _add(conn, "job_matches", "interview_status_by", "INTEGER REFERENCES users(id)")
    _add(conn, "job_matches", "interview_status_at", "TEXT")
    _add(conn, "interviews", "instructions", "TEXT")
    _add(conn, "interviews", "created_by", "INTEGER REFERENCES users(id) ON DELETE SET NULL")
    # Connections made before recruiter acceptance existed are already in effect.
    conn.execute("UPDATE job_matches SET connection_status='accepted', connection_at=connected_at "
                 "WHERE approval_status='approved' AND connection_status='none'")
    # Outcomes already recorded on interviews carry over to the connection.
    conn.execute("""UPDATE job_matches SET interview_status = (
                      SELECT i.status FROM interviews i WHERE i.match_id=job_matches.id
                      AND i.status IN ('Selected','Rejected') ORDER BY i.id DESC LIMIT 1)
                    WHERE interview_status IS NULL""")


STEPS = {2: _v2}


def migrate(path) -> int:
    """Bring an existing database up to date. Returns the version it started from."""
    conn = sqlite3.connect(path, isolation_level=None)  # autocommit, so PRAGMA foreign_keys applies
    try:
        start = conn.execute("PRAGMA user_version").fetchone()[0]
        if start >= LATEST:
            return start
        backups = config.DATA_DIR / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backups / f"before-upgrade-v{LATEST}-{datetime.now():%Y%m%d-%H%M%S}.db")
        conn.execute("PRAGMA foreign_keys = OFF")
        for version in range(start + 1, LATEST + 1):
            if version in STEPS:
                conn.execute("BEGIN")
                try:
                    STEPS[version](conn)
                    conn.execute(f"PRAGMA user_version = {version}")
                    conn.execute("COMMIT")
                except Exception:
                    conn.execute("ROLLBACK")
                    raise
        conn.execute("PRAGMA foreign_keys = ON")
        return start
    finally:
        conn.close()
