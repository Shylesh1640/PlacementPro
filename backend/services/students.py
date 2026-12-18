"""Creating students: one at a time (admin form) or many (CSV import), with the same checks."""
import csv
import io
import sqlite3

from werkzeug.security import generate_password_hash

from ..auth import check_password_strength
from ..db import execute, get_db, one
from ..util import ApiError, number, require, valid_email
from . import delivery

REQUIRED = ["name", "email", "register_no", "department", "semester", "cgpa", "tenth_pct", "twelfth_pct", "password"]
OPTIONAL = ["backlogs", "phone", "age"]
MAX_ROWS = 500


def check(data: dict, creating: bool = True, own_id: int | None = None) -> tuple[dict, list[str]]:
    """Validate a student's details. Returns (clean values, every problem found)."""
    values, problems = {}, []

    def attempt(key, fn):
        try:
            values[key] = fn()
        except ApiError as exc:
            problems.append(exc.message)

    attempt("name", lambda: require(data, "name", max_len=100))
    attempt("register_no", lambda: require(data, "register_no", max_len=30))
    attempt("department", lambda: require(data, "department", max_len=60))
    attempt("semester", lambda: number(data, "semester", 1, 10, integer=True))
    attempt("cgpa", lambda: number(data, "cgpa", 0, 10))
    attempt("tenth_pct", lambda: number(data, "tenth_pct", 0, 100))
    attempt("twelfth_pct", lambda: number(data, "twelfth_pct", 0, 100))
    attempt("backlogs", lambda: number(data, "backlogs", 0, 60, integer=True, default=0))
    if str(data.get("age") or "").strip():
        attempt("age", lambda: number(data, "age", 15, 60, integer=True))
    phone = str(data.get("phone") or "").strip()
    if phone:
        attempt("phone", lambda: delivery.valid_phone_input(phone))
    else:
        values["phone"] = ""
    if creating:
        def email():
            text = require(data, "email", max_len=150)
            valid_email(text)
            return text
        attempt("email", email)
        def password():
            text = require(data, "password", strip=False)
            check_password_strength(text)
            return text
        attempt("password", password)
    if "register_no" in values and one("SELECT 1 FROM student_profiles WHERE register_no=? AND user_id IS NOT ?",
                                       (values["register_no"], own_id)):
        problems.append(f"Register number {values['register_no']} already exists.")
    if creating and "email" in values and one("SELECT 1 FROM users WHERE email=?", (values["email"],)):
        problems.append(f"A user with email {values['email']} already exists.")
    return values, problems


def create(values: dict) -> int:
    """Insert a validated student (see `check`)."""
    uid = execute("INSERT INTO users(role,status,name,email,password_hash,must_change_password) "
                  "VALUES('student','active',?,?,?,1)",
                  (values["name"], values["email"], generate_password_hash(values["password"])))
    columns = ["register_no", "department", "semester", "cgpa", "tenth_pct", "twelfth_pct", "backlogs", "phone", "age"]
    present = [c for c in columns if c in values]
    execute(f"INSERT INTO student_profiles(user_id,{','.join(present)}) VALUES({','.join('?' * (len(present) + 1))})",
            (uid, *(values[c] for c in present)))
    execute("INSERT INTO student_onboarding(user_id) VALUES(?)", (uid,))
    return uid


TEMPLATE = (",".join(REQUIRED + OPTIONAL) + "\n"
            "Anitha R,anitha@example.com,R2026001,Computer Engineering,3,8.2,85,80,Temp@1234,0,9876543210,19\n")


def _read(raw: bytes) -> tuple[list[str], list[dict]]:
    if not raw.strip():
        raise ApiError("The file is empty.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ApiError("The file is not UTF-8 text. In Excel use Save As > CSV UTF-8.")
    try:
        dialect = csv.Sniffer().sniff(text.split("\n", 1)[0], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    try:
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
        header = [(h or "").strip().lower().replace(" ", "_") for h in (reader.fieldnames or [])]
        reader.fieldnames = header
        rows = list(reader)
    except csv.Error as exc:
        raise ApiError(f"This is not a valid CSV file ({exc}).")
    return header, rows


def import_csv(raw: bytes) -> dict:
    header, rows = _read(raw)
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise ApiError("Missing column(s): " + ", ".join(missing) + ". Required columns are: " + ", ".join(REQUIRED) + ".")
    if len(rows) > MAX_ROWS:
        raise ApiError(f"The file has {len(rows)} rows. Import at most {MAX_ROWS} at a time.")
    ignored = [c for c in header if c and c not in REQUIRED + OPTIONAL]
    warnings = [f"Ignored unknown column(s): {', '.join(ignored)}."] if ignored else []

    db = get_db()
    created, failed, total = 0, [], 0
    seen_emails, seen_numbers = {}, {}
    for line, row in enumerate(rows, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue                                               # skip blank lines
        total += 1
        values, problems = check(row)
        email, number_ = row.get("email", "").lower(), row.get("register_no", "").lower()
        if email and email in seen_emails:
            problems.append(f"Duplicate of row {seen_emails[email]}: the email {row['email']} appears twice in the file.")
        if number_ and number_ in seen_numbers:
            problems.append(f"Duplicate of row {seen_numbers[number_]}: register number {row['register_no']} appears twice in the file.")
        seen_emails.setdefault(email, line)
        seen_numbers.setdefault(number_, line)
        if not problems:
            db.execute("SAVEPOINT student_row")
            try:
                create(values)
                db.execute("RELEASE student_row")
                created += 1
                continue
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK TO student_row")
                db.execute("RELEASE student_row")
                problems.append("This student already exists (duplicate email or register number).")
        failed.append({"row": line, "name": row.get("name", ""), "email": row.get("email", ""), "errors": problems})
    if total == 0:
        raise ApiError("The file has a header but no student rows.")
    return {"total": total, "created": created, "failed": failed, "warnings": warnings}
