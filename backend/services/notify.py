"""In-app notifications. With email=True the same message is also queued as an email."""
from ..db import execute, one
from . import delivery


def notify(user_id, title, body, link=None, email=False):
    execute("INSERT INTO notifications(user_id,title,body,link) VALUES(?,?,?,?)", (user_id, title, body, link))
    if email:
        row = one("SELECT email FROM users WHERE id=?", (user_id,))
        if row:
            delivery.queue("notification", "email", row["email"], body, subject=title, user_id=user_id)


def notify_admin(title, body, link=None):
    admin = one("SELECT id FROM users WHERE role='admin'")
    if admin:
        notify(admin["id"], title, body, link)
