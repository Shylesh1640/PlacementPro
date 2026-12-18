"""Flask application factory and entry point: python -m backend.app"""
from flask import Flask, g
from werkzeug.exceptions import HTTPException

from . import auth, config
from .auth import roles
from .db import close_db, execute, init_db, query
from .routes import admin, recruiter, student
from .util import ApiError


def create_app() -> Flask:
    init_db()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = (config.MAX_UPLOAD_MB + 1) * 1024 * 1024
    app.teardown_appcontext(close_db)
    for module in (auth, student, admin, recruiter):
        app.register_blueprint(module.bp)

    @app.errorhandler(ApiError)
    def api_error(exc):
        if "db" in g:
            g.db.rollback()  # a refused request must not half-save
            g.pop("deliveries", None)
        return {"error": exc.message, "code": exc.code}, exc.status

    @app.errorhandler(HTTPException)
    def http_error(exc):
        message = f"The file is larger than {config.MAX_UPLOAD_MB} MB." if exc.code == 413 else exc.description
        return {"error": message}, exc.code

    @app.errorhandler(Exception)
    def crash(exc):
        app.logger.exception("Unhandled error")
        return {"error": "Something went wrong on the server."}, 500

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/notifications")
    @roles(allow_unverified=True)
    def notifications():
        rows = query("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (g.user["id"],))
        return {"notifications": rows, "unread": sum(not r["is_read"] for r in rows)}

    @app.post("/api/notifications/read")
    @roles(allow_unverified=True)
    def mark_read():
        execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user["id"],))
        return {"ok": True}

    @app.after_request
    def secure_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=config.PORT, debug=False, threaded=True)
