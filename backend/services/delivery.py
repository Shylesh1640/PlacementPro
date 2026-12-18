"""Email (Gmail SMTP) and SMS (Twilio) delivery, with a log of every attempt.

Credentials come only from environment variables (.env), never from the source code:

    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM_NAME, SMTP_SECURITY (starttls | ssl | none)
    TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM (or TWILIO_MESSAGING_SERVICE_SID)
    SMS_DEFAULT_COUNTRY_CODE (default +91), TWILIO_API_BASE (testing only)

Every message is written to `notification_deliveries` first and sent by a background worker, so a slow or
failing provider never delays or breaks the request that caused it. The outcome (sent, failed, skipped) and
any error text are recorded on the row. `dedupe_key` makes one event produce one message per channel.
"""
import base64
import json
import logging
import os
import re
import smtplib
import sqlite3
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, formatdate

from flask import g, has_app_context

from ..db import connect, get_db, get_setting
from ..util import ApiError

log = logging.getLogger("placementpro.delivery")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="delivery")
_futures: list[Future] = []
_secret_bodies: dict[int, str] = {}      # one-time codes live only in memory, never in the database

# Sent even when the admin has not switched notifications on (a person is locked out without them).
ALWAYS_ON = {"password_reset", "test"}


class DeliveryError(Exception):
    """A failure that is safe to show to the admin."""


# ── Configuration ───────────────────────────────────────────────────────────

def email_config() -> dict | None:
    host, user = os.getenv("SMTP_HOST", "").strip(), os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").replace(" ", "")   # Google shows App Passwords in groups of 4
    if not (host and user and password):
        return None
    security = (os.getenv("SMTP_SECURITY") or "starttls").lower()
    return {"host": host, "user": user, "password": password, "security": security,
            "port": int(os.getenv("SMTP_PORT") or (465 if security == "ssl" else 587)),
            "from_name": os.getenv("SMTP_FROM_NAME") or "Student Placement Management System"}


def sms_config() -> dict | None:
    sid, token = os.getenv("TWILIO_ACCOUNT_SID", "").strip(), os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    sender = os.getenv("TWILIO_FROM", "").strip()
    service = os.getenv("TWILIO_MESSAGING_SERVICE_SID", "").strip()
    if not (sid and token and (sender or service)):
        return None
    return {"sid": sid, "token": token, "from": sender, "service": service,
            "base": (os.getenv("TWILIO_API_BASE") or "https://api.twilio.com").rstrip("/")}


def status() -> dict:
    """What the admin sees: configuration and switches, never the secrets themselves."""
    flags = get_setting("delivery")
    email, sms = email_config(), sms_config()
    return {
        "email": {"configured": bool(email), "sender": email["user"] if email else os.getenv("SMTP_USER") or None,
                  "from_name": email["from_name"] if email else None,
                  "enabled": flags["email_enabled"], "tested": flags["email_tested"]},
        "sms": {"configured": bool(sms), "enabled": flags["sms_enabled"], "tested": flags["sms_tested"]},
    }


def normalize_phone(raw) -> str | None:
    """Return an E.164 number (+919876543210) or None if it cannot be a mobile number."""
    text = re.sub(r"[\s\-().]", "", str(raw or ""))
    if text.startswith("+"):
        return text if re.fullmatch(r"\+[1-9]\d{7,14}", text) else None
    if re.fullmatch(r"0?[6-9]\d{9}", text):
        return (os.getenv("SMS_DEFAULT_COUNTRY_CODE") or "+91") + text[-10:]
    if re.fullmatch(r"91[6-9]\d{9}", text):
        return "+" + text
    return None


def valid_phone_input(raw) -> str:
    """Validate a phone number typed by a user; returns it cleaned for storage."""
    cleaned = re.sub(r"[\s\-().]", "", str(raw or ""))
    if not normalize_phone(cleaned):
        raise ApiError("Enter a valid mobile number, for example 9876543210 or +919876543210.")
    return cleaned


# ── Providers ───────────────────────────────────────────────────────────────

def send_email(to: str, subject: str, body: str):
    cfg = email_config()
    if not cfg:
        raise DeliveryError("Email is not configured (SMTP_HOST, SMTP_USER and SMTP_PASSWORD are missing).")
    message = EmailMessage()
    message["From"] = formataddr((cfg["from_name"], cfg["user"]))   # always the configured sender account
    message["To"], message["Subject"] = to, subject
    message["Date"], message["Message-ID"] = formatdate(localtime=True), make_msgid()
    message.set_content(body)
    try:
        if cfg["security"] == "ssl":
            smtp = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=20, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(cfg["host"], cfg["port"], timeout=20)
        with smtp:
            smtp.ehlo()
            if cfg["security"] == "starttls":
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            smtp.login(cfg["user"], cfg["password"])
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise DeliveryError("The mail server rejected the login. For Gmail, use a 16-character App Password "
                            "(2-Step Verification must be on), not the normal account password.")
    except smtplib.SMTPRecipientsRefused:
        raise DeliveryError("The mail server refused the recipient address.")
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError(f"Could not send the email: {type(exc).__name__}: {str(exc)[:200]}")


def send_sms(to: str, body: str):
    cfg = sms_config()
    if not cfg:
        raise DeliveryError("SMS is not configured (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM are missing).")
    number = normalize_phone(to)
    if not number:
        raise DeliveryError("The mobile number is not valid.")
    form = {"To": number, "Body": body}
    form["MessagingServiceSid" if cfg["service"] else "From"] = cfg["service"] or cfg["from"]
    request = urllib.request.Request(
        f"{cfg['base']}/2010-04-01/Accounts/{cfg['sid']}/Messages.json", data=urllib.parse.urlencode(form).encode(),
        headers={"Authorization": "Basic " + base64.b64encode(f"{cfg['sid']}:{cfg['token']}".encode()).decode()})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("message", "")
        except ValueError:
            detail = ""
        raise DeliveryError(f"The SMS gateway refused the message ({exc.code}). {detail[:200]}".strip())
    except (urllib.error.URLError, OSError) as exc:
        raise DeliveryError(f"Could not reach the SMS gateway: {str(exc)[:200]}")


# ── Queue and worker ────────────────────────────────────────────────────────

def queue(kind, channel, recipient, body, *, subject=None, user_id=None, interview_id=None, dedupe_key=None,
          secret=False):
    """Record a message to send. Returns its id, or None if this event was already queued.
    With secret=True the text (a one-time code) is kept out of the database and the log."""
    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO notification_deliveries(dedupe_key,kind,channel,user_id,interview_id,recipient,subject,body) "
            "VALUES(?,?,?,?,?,?,?,?)", (dedupe_key, kind, channel, user_id, interview_id, recipient, subject,
                                        "[hidden: contains a one-time code]" if secret else body))
    except sqlite3.IntegrityError:
        return None
    delivery_id = cursor.lastrowid
    if secret:
        _secret_bodies[delivery_id] = body
    if has_app_context():
        g.setdefault("deliveries", []).append(delivery_id)   # sent after the request is committed
    else:
        db.commit()
        dispatch_async([delivery_id])
    return delivery_id


def dispatch_async(ids):
    for delivery_id in ids:
        _futures.append(_pool.submit(_deliver, delivery_id))


def drain(timeout=30):
    """Wait for queued deliveries to finish (used by tests and scripts)."""
    for future in list(_futures):
        future.result(timeout=timeout)
    _futures.clear()


def _deliver(delivery_id: int):
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM notification_deliveries WHERE id=?", (delivery_id,)).fetchone()
        if not row or row["status"] in ("sent",):
            return
        outcome, error = "sent", None
        flags = get_setting("delivery", conn)
        try:
            if not row["recipient"]:
                outcome, error = "skipped", "No " + ("email address" if row["channel"] == "email" else "mobile number") + " on file."
            elif row["channel"] == "email" and not email_config():
                outcome, error = "skipped", "Email is not configured."
            elif row["channel"] == "sms" and not sms_config():
                outcome, error = "skipped", "SMS is not configured."
            elif row["kind"] not in ALWAYS_ON and not flags[f"{row['channel']}_enabled"]:
                outcome, error = "skipped", f"{row['channel'].upper()} notifications are switched off."
            elif row["channel"] == "email":
                send_email(row["recipient"], row["subject"] or "Notification",
                           _secret_bodies.get(delivery_id, row["body"]))
            else:
                send_sms(row["recipient"], _secret_bodies.get(delivery_id, row["body"]))
        except DeliveryError as exc:
            outcome, error = "failed", str(exc)
        except Exception as exc:  # never let a worker thread die silently
            log.exception("Unexpected delivery error")
            outcome, error = "failed", f"Unexpected error: {type(exc).__name__}"
        _secret_bodies.pop(delivery_id, None)
        conn.execute("UPDATE notification_deliveries SET status=?, error=?, attempts=attempts+1, "
                     "sent_at=CASE WHEN ?='sent' THEN datetime('now') END WHERE id=?",
                     (outcome, error, outcome, delivery_id))
        conn.commit()
        if outcome != "sent":
            log.warning("Delivery %s (%s %s) %s: %s", delivery_id, row["kind"], row["channel"], outcome, error)
    finally:
        conn.close()


def retry(delivery_id: int) -> bool:
    row = get_db().execute("SELECT status, kind FROM notification_deliveries WHERE id=?", (delivery_id,)).fetchone()
    if not row or row["status"] not in ("failed", "skipped") or row["kind"] == "password_reset":
        return False
    get_db().execute("UPDATE notification_deliveries SET status='queued', error=NULL WHERE id=?", (delivery_id,))
    if has_app_context():
        g.setdefault("deliveries", []).append(delivery_id)
    else:
        get_db().commit()
        dispatch_async([delivery_id])
    return True


def send_test(channel: str, recipient: str) -> None:
    """Send a test message right now and report the real outcome (used before switching a channel on)."""
    if channel == "email":
        send_email(recipient, "Test email from the Student Placement Management System",
                   "This is a test message. If you can read it, email delivery is working.")
    else:
        send_sms(recipient, "Test SMS from the Student Placement Management System. Delivery is working.")
