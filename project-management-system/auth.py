"""Login, logout, password changes and role-based access control."""

import secrets
from functools import wraps

from flask import (
    Blueprint, flash, g, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash

from models import get_user_by_email, update_user_password

bp = Blueprint("auth", __name__)

DASHBOARD_ENDPOINTS = {
    "admin": "admin.dashboard",
    "lecturer": "lecturer.dashboard",
    "student": "student.dashboard",
}


def dashboard_url(role):
    return url_for(DASHBOARD_ENDPOINTS.get(role, "auth.login"))


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in to continue.", "error")
            return redirect(url_for("auth.login"))
        return view(**kwargs)

    return wrapped_view


def role_required(*roles):
    """Allow only logged-in users whose role is in the supplied list."""

    def decorator(view):
        @wraps(view)
        def wrapped_view(**kwargs):
            if g.user is None:
                flash("Please log in to continue.", "error")
                return redirect(url_for("auth.login"))
            if g.user["role"] not in roles:
                return redirect(dashboard_url(g.user["role"]))
            return view(**kwargs)

        return wrapped_view

    return decorator


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user is not None:
        return redirect(dashboard_url(g.user["role"]))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Enter your email address and password.", "error")
            return render_template("login.html", email=email)

        user = get_user_by_email(email)

        if user is None or not check_password_hash(
            user["password_hash"], password
        ):
            flash("Invalid email address or password.", "error")
            return render_template("login.html", email=email)

        if not user["is_active"]:
            flash(
                "This account has been deactivated. Contact the administrator.",
                "error",
            )
            return render_template("login.html", email=email)

        # Start a fresh session after successful authentication.
        session.clear()
        session["user_id"] = user["id"]
        session["csrf_token"] = secrets.token_hex(32)
        session.permanent = True

        if user["must_change_password"]:
            flash(
                "Your account uses a temporary password. "
                "Please choose a new password to continue.",
                "info",
            )
            return redirect(url_for("auth.change_password"))

        flash(f"Welcome back, {user['full_name']}.", "success")
        return redirect(dashboard_url(user["role"]))

    return render_template("login.html", email="")


@bp.post("/logout")
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/account/password", methods=("GET", "POST"))
@login_required
def change_password():
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        errors = []

        if not check_password_hash(
            g.user["password_hash"], current_password
        ):
            errors.append("Your current password is not correct.")
        if len(new_password) < 8:
            errors.append("The new password must be at least 8 characters.")
        if new_password != confirm_password:
            errors.append("The new passwords do not match.")
        if current_password and new_password == current_password:
            errors.append("The new password must be different from the old one.")

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("account/password.html")

        update_user_password(
            g.user["id"], new_password, must_change_password=False
        )
        flash("Your password has been changed successfully.", "success")
        return redirect(dashboard_url(g.user["role"]))

    return render_template("account/password.html")
