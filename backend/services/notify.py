"""In-app notifications, plus optional email when SMTP is configured in .env."""
import os
import smtplib
import threading
from email.message import EmailMessage

from ..db import execute, one


def notify(user_id, title, body, link=None, email=False):
    execute("INSERT INTO notifications(user_id,title,body,link) VALUES(?,?,?,?)", (user_id, title, body, link))
    if email and os.getenv("SMTP_HOST"):
        row = one("SELECT email FROM users WHERE id=?", (user_id,))
        if row:
            threading.Thread(target=_send, args=(row["email"], title, body), daemon=True).start()


def notify_admin(title, body, link=None):
    admin = one("SELECT id FROM users WHERE role='admin'")
    if admin:
        notify(admin["id"], title, body, link)


def _send(to, subject, body):
    msg = EmailMessage()
    msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER")
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(os.getenv("SMTP_HOST"), int(os.getenv("SMTP_PORT") or 587), timeout=15) as smtp:
            smtp.starttls()
            if os.getenv("SMTP_USER"):
                smtp.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(msg)
    except Exception as exc:  # email is best-effort; the in-app notification already exists
        print(f"[email] could not send to {to}: {exc}")
