"""FUNAAB Final-Year Project Management System.

Run locally with:
    python app.py
or:
    flask --app app run --debug
"""

import hmac
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

# Load project environment variables before configuring Flask.
load_dotenv(Path(__file__).resolve().parent / ".env")

from flask import (
    Flask, abort, flash, g, redirect, render_template, request, session,
    url_for,
)

import admin
import auth
import lecturer
import student
from database import init_app as init_database
from database import init_db
from models import count_unread_notifications, get_user_by_id
from navigation import navigation_for


def _load_or_create_secret_key(instance_path):
    """Persist a development secret key so sessions survive a restart."""
    key_path = os.path.join(instance_path, "secret_key")
    if os.path.exists(key_path):
        with open(key_path, "r", encoding="utf-8") as key_file:
            return key_file.read().strip()

    key = secrets.token_hex(32)
    with open(key_path, "w", encoding="utf-8") as key_file:
        key_file.write(key)
    return key


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        SUPABASE_URL=os.environ.get("SUPABASE_URL"),
        SUPABASE_SERVICE_ROLE_KEY=os.environ.get("SUPABASE_SERVICE_ROLE_KEY"),
        SUPABASE_STORAGE_BUCKET=os.environ.get("SUPABASE_STORAGE_BUCKET", "submissions"),
        UPLOAD_FOLDER=os.path.join(app.root_path, "uploads"),
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,  # 16 MB upload limit
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        if app.config.get("TESTING"):
            app.config["SECRET_KEY"] = _load_or_create_secret_key(app.instance_path)
        else:
            raise RuntimeError("SECRET_KEY must be configured in the deployment environment.")

    if not app.config.get("TESTING") and not app.config.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL must point to your Supabase PostgreSQL database.")
    if app.config.get("TESTING"):
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    init_database(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(lecturer.bp)
    app.register_blueprint(student.bp)

    @app.before_request
    def load_logged_in_user_and_protect_forms():
        user_id = session.get("user_id")
        g.user = get_user_by_id(user_id) if user_id else None

        # A deactivated account immediately loses access.
        if g.user is not None and not g.user["is_active"]:
            session.clear()
            g.user = None
            flash(
                "Your account has been deactivated. Contact the administrator.",
                "error",
            )
            return redirect(url_for("auth.login"))

        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)

        if request.method == "POST":
            submitted_token = request.form.get("csrf_token", "")
            expected_token = session.get("csrf_token", "")
            if not submitted_token or not hmac.compare_digest(
                submitted_token, expected_token
            ):
                abort(400, description="Your form session expired. Please try again.")

        # Accounts created with a temporary password must replace it before
        # reaching any dashboard or data page.
        if g.user is not None and g.user["must_change_password"]:
            allowed_endpoints = {
                "auth.change_password",
                "auth.logout",
                "static",
            }
            if request.endpoint not in allowed_endpoints:
                flash(
                    "You must change your temporary password before continuing.",
                    "info",
                )
                return redirect(url_for("auth.change_password"))

    @app.context_processor
    def inject_template_globals():
        context = {
            "csrf_token": session.get("csrf_token", ""),
            "app_name": "FUNAAB FYPMS",
            "nav_items": [],
            "unread_notifications": 0,
        }
        user = g.get("user")
        if user is not None:
            # Only the signed-in role's links are ever built or rendered.
            if not user["must_change_password"]:
                context["nav_items"] = navigation_for(user["role"])
            if user["role"] in ("lecturer", "student"):
                context["unread_notifications"] = count_unread_notifications(
                    user["id"]
                )
        return context

    @app.route("/")
    def index():
        if g.user is not None:
            return redirect(auth.dashboard_url(g.user["role"]))
        return render_template("index.html")

    @app.errorhandler(400)
    def bad_request(error):
        return render_template(
            "error.html",
            code=400,
            title="Invalid request",
            message=getattr(error, "description", "Please try again."),
        ), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template(
            "error.html",
            code=403,
            title="Access denied",
            message="You do not have permission to view this page.",
        ), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template(
            "error.html",
            code=404,
            title="Page not found",
            message="The page you requested does not exist.",
        ), 404

    @app.errorhandler(413)
    def file_too_large(error):
        return render_template(
            "error.html",
            code=413,
            title="File too large",
            message="The uploaded file is larger than the 16 MB limit.",
        ), 413

    with app.app_context():
        init_db()

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
