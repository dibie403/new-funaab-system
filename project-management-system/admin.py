"""Administrator routes: dashboard, account management and sessions."""

import re
from datetime import date

from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, url_for,
)

from auth import role_required
from sections import render_section
from models import (
    activate_session,
    assignment_history,
    close_session,
    count_available_topics,
    create_milestone,
    create_milestones_for_session,
    create_project_for_student,
    create_topic,
    find_duplicate_topic,
    get_lecturer_workload,
    get_project_milestones,
    get_milestone,
    get_project,
    get_project_for_student,
    get_project_submissions,
    get_topic,
    get_working_title,
    list_active_lecturers,
    list_active_students,
    list_lecturers_with_workload,
    list_milestones,
    list_projects,
    list_sessions_with_counts,
    list_students_with_projects,
    list_topics,
    lecturer_supervised_projects,
    milestone_exists,
    milestone_summary,
    project_status_summary,
    publish_topic,
    reopen_session,
    session_status,
    set_project_supervisor,
    set_topic_archived,
    topic_summary,
    update_milestone,
    update_project_status,
    update_topic,
    admin_dashboard_stats,
    count_rows,
    count_users,
    create_session,
    create_user,
    get_current_session,
    get_session,
    get_session_by_name,
    get_user_by_email,
    get_user_by_id,
    get_user_by_matric,
    get_user_by_staff_no,
    list_sessions,
    list_users,
    pending_submissions,
    pending_topics,
    recent_accounts,
    set_current_session,
    set_user_active,
    status_counts,
    update_session,
    update_user,
    update_user_password,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MANAGED_ROLES = ("student", "lecturer")
VIEWABLE_ROLES = ("admin", "student", "lecturer")
LEVELS = ("100", "200", "300", "400", "500")


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@bp.route("/")
@role_required("admin")
def dashboard():
    return render_template(
        "admin/dashboard.html",
        stats=admin_dashboard_stats(),
        current_session=get_current_session(),
        recent_users=recent_accounts(),
        topics_waiting=pending_topics(),
        submissions_waiting=pending_submissions(),
    )


# ---------------------------------------------------------------------------
# Account management
# ---------------------------------------------------------------------------
@bp.route("/users")
@role_required("admin")
def users():
    role = request.args.get("role", "").strip().lower()
    status = request.args.get("status", "all").strip().lower()
    search = request.args.get("search", "").strip()

    if role not in VIEWABLE_ROLES:
        role = ""
    if status not in ("all", "active", "inactive"):
        status = "all"

    if role == "student":
        accounts = list_students_with_projects(search=search, status=status)
    elif role == "lecturer":
        accounts = list_lecturers_with_workload(search=search, status=status)
    else:
        accounts = list_users(role=None, search=search, status=status)

    return render_template(
        "admin/users.html",
        users=accounts,
        role=role,
        status=status,
        search=search,
        total_students=count_users("student"),
        total_lecturers=count_users("lecturer"),
        total_admins=count_users("admin"),
    )


def _validate_user_form(role, user_id=None):
    """Validate account data and return (form, errors)."""
    form = {
        "full_name": request.form.get("full_name", "").strip(),
        "email": request.form.get("email", "").strip().lower(),
        "matric_no": request.form.get("matric_no", "").strip().upper(),
        "staff_no": request.form.get("staff_no", "").strip().upper(),
        "department": request.form.get("department", "").strip(),
        "level": request.form.get("level", "").strip(),
        "phone": request.form.get("phone", "").strip(),
        "password": request.form.get("password", ""),
        "confirm_password": request.form.get("confirm_password", ""),
    }
    errors = []

    if len(form["full_name"]) < 3:
        errors.append("Enter the full name (at least 3 characters).")
    if not EMAIL_PATTERN.match(form["email"]):
        errors.append("Enter a valid email address.")
    if not form["department"]:
        errors.append("Department is required.")

    existing_email = get_user_by_email(form["email"])
    if existing_email and existing_email["id"] != user_id:
        errors.append("That email address is already in use.")

    if role == "student":
        if not form["matric_no"]:
            errors.append("Matriculation number is required for students.")
        else:
            existing_matric = get_user_by_matric(form["matric_no"])
            if existing_matric and existing_matric["id"] != user_id:
                errors.append("That matriculation number is already in use.")
        if form["level"] not in LEVELS:
            errors.append("Select a valid level for the student.")
    else:
        if not form["staff_no"]:
            errors.append("Staff number is required for lecturers.")
        else:
            existing_staff = get_user_by_staff_no(form["staff_no"])
            if existing_staff and existing_staff["id"] != user_id:
                errors.append("That staff number is already in use.")
        form["level"] = ""

    password_supplied = bool(form["password"] or form["confirm_password"])
    if user_id is None or password_supplied:
        if len(form["password"]) < 8:
            errors.append("The password must be at least 8 characters.")
        if form["password"] != form["confirm_password"]:
            errors.append("The passwords do not match.")

    return form, errors


@bp.route("/users/create", methods=("GET", "POST"))
@role_required("admin")
def user_create():
    if request.method == "POST":
        role = request.form.get("role", "student").strip().lower()
    else:
        role = request.args.get("role", "student").strip().lower()

    if role not in MANAGED_ROLES:
        role = "student"

    if request.method == "POST":
        form, errors = _validate_user_form(role)

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/user_form.html",
                mode="create",
                role=role,
                form=form,
                levels=LEVELS,
            )

        create_user(
            full_name=form["full_name"],
            email=form["email"],
            password=form["password"],
            role=role,
            matric_no=form["matric_no"] if role == "student" else None,
            staff_no=form["staff_no"] if role == "lecturer" else None,
            department=form["department"],
            level=form["level"] if role == "student" else None,
            phone=form["phone"],
            must_change_password=True,
        )
        flash(
            f"{role.title()} account created for {form['full_name']}. "
            "They must change the temporary password at first login.",
            "success",
        )
        return redirect(url_for("admin.users", role=role))

    return render_template(
        "admin/user_form.html",
        mode="create",
        role=role,
        form={"role": role, "level": ""},
        levels=LEVELS,
    )


@bp.route("/users/<int:user_id>/edit", methods=("GET", "POST"))
@role_required("admin")
def user_edit(user_id):
    user = get_user_by_id(user_id)
    if user is None or user["role"] not in MANAGED_ROLES:
        abort(404)

    role = user["role"]
    g.nav_role = role

    if request.method == "POST":
        form, errors = _validate_user_form(role, user_id=user_id)

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/user_form.html",
                mode="edit",
                role=role,
                user=user,
                form=form,
                levels=LEVELS,
            )

        update_user(
            user_id=user_id,
            full_name=form["full_name"],
            email=form["email"],
            department=form["department"],
            matric_no=form["matric_no"] if role == "student" else None,
            staff_no=form["staff_no"] if role == "lecturer" else None,
            level=form["level"] if role == "student" else None,
            phone=form["phone"],
        )

        if form["password"]:
            update_user_password(
                user_id, form["password"], must_change_password=True
            )
            flash(
                "A temporary password was set. The user must change it at "
                "their next login.",
                "info",
            )

        flash(f"Account for {form['full_name']} updated.", "success")
        return redirect(url_for("admin.users", role=role))

    return render_template(
        "admin/user_form.html",
        mode="edit",
        role=role,
        user=user,
        form=user,
        levels=LEVELS,
    )


@bp.post("/users/<int:user_id>/toggle")
@role_required("admin")
def user_toggle(user_id):
    user = get_user_by_id(user_id)
    if user is None or user["role"] not in MANAGED_ROLES:
        abort(404)

    new_state = not bool(user["is_active"])
    set_user_active(user_id, new_state)

    if new_state:
        flash(f"{user['full_name']}'s account has been activated.", "success")
    else:
        flash(f"{user['full_name']}'s account has been deactivated.", "info")
        if user["role"] == "lecturer":
            load = get_lecturer_workload(user_id)
            if load and load["student_count"]:
                flash(
                    f"{user['full_name']} still supervises {load['student_count']} "
                    "student(s). Reassign them from Supervisor Assignments.",
                    "info",
                )

    if request.form.get("next") == "detail":
        return redirect(url_for("admin.user_detail", user_id=user_id))
    return redirect(
        url_for("admin.users", role=user["role"], search=request.args.get("search", ""))
    )


@bp.route("/users/<int:user_id>")
@role_required("admin")
def user_detail(user_id):
    """Individual student or lecturer page (profile, project, workload)."""
    user = get_user_by_id(user_id)
    if user is None or user["role"] not in MANAGED_ROLES:
        abort(404)
    g.nav_role = user["role"]

    if user["role"] == "student":
        project = get_project_for_student(user_id)
        return render_template(
            "admin/user_detail.html",
            person=user,
            project=project,
            milestones=get_project_milestones(project["id"]) if project else [],
            history=assignment_history(project["id"]) if project else [],
            proposals=[
                t for t in list_topics(source="student", archived="all")
                if t["proposed_by"] == user_id
            ],
        )

    return render_template(
        "admin/user_detail.html",
        person=user,
        workload=get_lecturer_workload(user_id),
        projects=lecturer_supervised_projects(user_id),
    )


# ---------------------------------------------------------------------------
# Academic sessions
# ---------------------------------------------------------------------------
@bp.route("/sessions")
@role_required("admin")
def sessions():
    view = request.args.get("view", "all").strip().lower()
    if view not in ("all", "current", "previous"):
        view = "all"
    rows = list_sessions_with_counts(view)
    for row in rows:
        row["label"] = session_status(row)
    return render_template(
        "admin/sessions.html",
        sessions=rows,
        view=view,
        current_session=get_current_session(),
    )


def _validate_session_form(session_id=None):
    form = {
        "name": request.form.get("name", "").strip(),
        "start_date": request.form.get("start_date", "").strip(),
        "end_date": request.form.get("end_date", "").strip(),
        "is_current": request.form.get("is_current") == "on",
    }
    errors = []
    start = end = None

    if not form["name"]:
        errors.append("Session name is required.")
    else:
        existing = get_session_by_name(form["name"])
        if existing and existing["id"] != session_id:
            errors.append("A session with that name already exists.")

    try:
        start = date.fromisoformat(form["start_date"])
    except ValueError:
        errors.append("Enter a valid start date.")

    try:
        end = date.fromisoformat(form["end_date"])
    except ValueError:
        errors.append("Enter a valid end date.")

    if start and end and end < start:
        errors.append("The end date cannot be before the start date.")

    if len(form["name"]) > 60:
        errors.append("Session name must be 60 characters or fewer.")

    if form["is_current"] and session_id is not None:
        existing = get_session(session_id)
        if existing and existing["is_closed"]:
            errors.append(
                "A closed session cannot be current. Reopen it first."
            )

    return form, errors


@bp.route("/sessions/create", methods=("GET", "POST"))
@role_required("admin")
def session_create():
    if request.method == "POST":
        form, errors = _validate_session_form()

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/session_form.html",
                mode="create",
                form=form,
            )

        create_session(
            name=form["name"],
            start_date=form["start_date"],
            end_date=form["end_date"],
            is_current=form["is_current"],
        )
        flash(f"Academic session {form['name']} created.", "success")
        return redirect(url_for("admin.sessions"))

    return render_template(
        "admin/session_form.html",
        mode="create",
        form={"is_current": False},
    )


@bp.route("/sessions/<int:session_id>/edit", methods=("GET", "POST"))
@role_required("admin")
def session_edit(session_id):
    academic_session = get_session(session_id)
    if academic_session is None:
        abort(404)

    if request.method == "POST":
        form, errors = _validate_session_form(session_id=session_id)

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/session_form.html",
                mode="edit",
                session=academic_session,
                form=form,
            )

        update_session(
            session_id=session_id,
            name=form["name"],
            start_date=form["start_date"],
            end_date=form["end_date"],
            is_current=form["is_current"],
        )
        flash(f"Academic session {form['name']} updated.", "success")
        return redirect(url_for("admin.sessions"))

    form = dict(academic_session)
    form["is_current"] = bool(academic_session["is_current"])
    return render_template(
        "admin/session_form.html",
        mode="edit",
        session=academic_session,
        form=form,
    )


@bp.post("/sessions/<int:session_id>/set-current")
@role_required("admin")
def session_set_current(session_id):
    academic_session = get_session(session_id)
    if academic_session is None:
        abort(404)

    if academic_session["is_closed"]:
        flash(
            f"{academic_session['name']} is closed. Reopen it before "
            "making it the current session.",
            "error",
        )
        return redirect(url_for("admin.sessions"))

    previous = activate_session(session_id)
    message = f"{academic_session['name']} is now the current academic session."
    if previous:
        message += f" {previous['name']} is no longer current."
    flash(message, "success")
    return redirect(url_for("admin.sessions"))


@bp.post("/sessions/<int:session_id>/close")
@role_required("admin")
def session_close(session_id):
    academic_session = get_session(session_id)
    if academic_session is None:
        abort(404)
    if academic_session["is_closed"]:
        flash(f"{academic_session['name']} is already closed.", "info")
    else:
        close_session(session_id)
        flash(
            f"{academic_session['name']} has been closed"
            + (" and is no longer current." if academic_session["is_current"] else "."),
            "success",
        )
    return redirect(url_for("admin.sessions"))


@bp.post("/sessions/<int:session_id>/reopen")
@role_required("admin")
def session_reopen(session_id):
    academic_session = get_session(session_id)
    if academic_session is None:
        abort(404)
    if not academic_session["is_closed"]:
        flash(f"{academic_session['name']} is not closed.", "info")
    else:
        reopen_session(session_id)
        flash(f"{academic_session['name']} has been reopened.", "success")
    return redirect(url_for("admin.sessions"))


# ---------------------------------------------------------------------------
# Shared helpers for the Stage 4 forms
# ---------------------------------------------------------------------------
TOPIC_STATUS_FILTERS = (
    "draft", "published", "pending", "approved", "rejected",
    "revision_requested", "withdrawn",
)
SUBMISSION_STATUSES = ("submitted", "under_review", "approved", "rejected", "revision_requested")


def _int_arg(name, source=None):
    """Positive integer from the query string/form, or None if invalid."""
    source = source if source is not None else request.args
    value = (source.get(name, "") or "").strip()
    return int(value) if value.isdigit() and int(value) > 0 else None


def _id_filter(name):
    """A numeric id filter kept as a string for the SQL helpers ('' = off)."""
    value = _int_arg(name)
    return str(value) if value else ""


def _parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Project topics
# ---------------------------------------------------------------------------
@bp.route("/topics")
@role_required("admin")
def topics():
    status = request.args.get("status", "").strip().lower()
    source = request.args.get("source", "").strip().lower()
    archived = request.args.get("archived", "active").strip().lower()
    search = request.args.get("search", "").strip()
    session_id = _int_arg("session_id")

    if status not in TOPIC_STATUS_FILTERS:
        status = ""
    if source not in ("admin", "student"):
        source = ""
    if archived not in ("active", "archived", "all"):
        archived = "active"

    return render_template(
        "admin/topics.html",
        topics=list_topics(
            session_id=session_id, status=status, source=source,
            archived=archived, search=search,
        ),
        summary=topic_summary(),
        sessions=list_sessions(),
        status=status, source=source, archived=archived, search=search,
        session_id=session_id,
        status_filters=TOPIC_STATUS_FILTERS,
    )


def _validate_topic_form(topic=None):
    form = {
        "title": " ".join(request.form.get("title", "").split()),
        "description": request.form.get("description", "").strip(),
        "session_id": request.form.get("session_id", "").strip(),
        "publish": request.form.get("publish") == "on",
    }
    errors = []

    if len(form["title"]) < 5:
        errors.append("The topic title must be at least 5 characters.")
    elif len(form["title"]) > 200:
        errors.append("The topic title must be 200 characters or fewer.")

    if len(form["description"]) < 10:
        errors.append("Add a topic description of at least 10 characters.")
    elif len(form["description"]) > 5000:
        errors.append("The description must be 5000 characters or fewer.")

    session_id = int(form["session_id"]) if form["session_id"].isdigit() else None
    chosen = get_session(session_id) if session_id else None
    if chosen is None:
        errors.append("Select a valid academic session for this topic.")
        session_id = None
    elif chosen["is_closed"] and not (topic and topic["session_id"] == session_id):
        errors.append(
            f"{chosen['name']} is closed. Choose an open academic session."
        )

    if session_id and form["title"]:
        duplicate = find_duplicate_topic(
            form["title"], session_id, exclude_id=topic["id"] if topic else None
        )
        if duplicate:
            errors.append(
                "A topic with that title already exists in this session."
            )

    form["session_id"] = session_id
    return form, errors


@bp.route("/topics/create", methods=("GET", "POST"))
@role_required("admin")
def topic_create():
    current = get_current_session()
    open_sessions = [s for s in list_sessions() if not s["is_closed"]]

    if request.method == "POST":
        form, errors = _validate_topic_form()
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/topic_form.html", mode="create", form=form,
                sessions=open_sessions,
            )
        create_topic(
            form["title"], form["description"], form["session_id"],
            publish=form["publish"],
        )
        if form["publish"]:
            flash(f"Topic \"{form['title']}\" created and published.", "success")
        else:
            flash(
                f"Topic \"{form['title']}\" saved as a draft. "
                "Publish it when it is ready for students.",
                "success",
            )
        return redirect(url_for("admin.topics"))

    return render_template(
        "admin/topic_form.html", mode="create",
        form={"session_id": current["id"] if current else None,
              "publish": False},
        sessions=open_sessions,
    )


@bp.route("/topics/<int:topic_id>")
@role_required("admin")
def topic_detail(topic_id):
    topic = get_topic(topic_id)
    if topic is None:
        abort(404)
    linked = [p for p in list_projects() if p["topic_id"] == topic_id]
    return render_template("admin/topic_detail.html", topic=topic, projects=linked)


@bp.route("/topics/<int:topic_id>/edit", methods=("GET", "POST"))
@role_required("admin")
def topic_edit(topic_id):
    topic = get_topic(topic_id)
    if topic is None:
        abort(404)
    if topic["is_student_proposal"]:
        flash(
            "Student proposals can only be viewed. They are reviewed by "
            "the supervising lecturer.",
            "info",
        )
        return redirect(url_for("admin.topic_detail", topic_id=topic_id))
    if topic["is_archived"]:
        flash("Restore this archived topic before editing it.", "info")
        return redirect(url_for("admin.topic_detail", topic_id=topic_id))

    sessions_open = [
        s for s in list_sessions()
        if not s["is_closed"] or s["id"] == topic["session_id"]
    ]

    if request.method == "POST":
        form, errors = _validate_topic_form(topic)
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/topic_form.html", mode="edit", topic=topic, form=form,
                sessions=sessions_open,
            )
        update_topic(topic_id, form["title"], form["description"],
                     form["session_id"])
        flash(f"Topic \"{form['title']}\" updated.", "success")
        return redirect(url_for("admin.topic_detail", topic_id=topic_id))

    return render_template(
        "admin/topic_form.html", mode="edit", topic=topic, form=dict(topic),
        sessions=sessions_open,
    )


@bp.post("/topics/<int:topic_id>/publish")
@role_required("admin")
def topic_publish(topic_id):
    topic = get_topic(topic_id)
    if topic is None:
        abort(404)
    if topic["display_status"] != "draft":
        flash("Only draft topics can be published.", "error")
    elif topic["is_archived"]:
        flash("Restore this topic before publishing it.", "error")
    elif topic["session_closed"]:
        flash("The topic's session is closed. Edit the topic to pick an open session.", "error")
    else:
        publish_topic(topic_id, g.user["id"])
        flash(f"Topic \"{topic['title']}\" is now published.", "success")
    next_url = request.form.get("next_url")
    return redirect(next_url if _safe_next(next_url) else url_for("admin.topics"))


def _safe_next(target):
    """Only allow redirects back into the admin area."""
    return bool(target) and target.startswith("/admin/") and "//" not in target


@bp.post("/topics/<int:topic_id>/archive")
@role_required("admin")
def topic_archive(topic_id):
    topic = get_topic(topic_id)
    if topic is None:
        abort(404)
    if topic["is_archived"]:
        flash("That topic is already archived.", "info")
    else:
        set_topic_archived(topic_id, True)
        flash(
            f"Topic \"{topic['title']}\" archived. It is no longer offered to students.",
            "success",
        )
    return redirect(url_for("admin.topics"))


@bp.post("/topics/<int:topic_id>/restore")
@role_required("admin")
def topic_restore(topic_id):
    topic = get_topic(topic_id)
    if topic is None:
        abort(404)
    if not topic["is_archived"]:
        flash("That topic is not archived.", "info")
    elif find_duplicate_topic(topic["title"], topic["session_id"], exclude_id=topic_id):
        flash("An active topic with the same title already exists in this session.", "error")
    else:
        set_topic_archived(topic_id, False)
        flash(f"Topic \"{topic['title']}\" restored.", "success")
    return redirect(url_for("admin.topics", archived="archived"))


# ---------------------------------------------------------------------------
# Project monitoring
# ---------------------------------------------------------------------------
@bp.route("/projects")
@role_required("admin")
def projects():
    status = request.args.get("status", "").strip().lower()
    topic_status = request.args.get("topic_status", "").strip().lower()
    submission_status = request.args.get("submission_status", "").strip().lower()
    student = request.args.get("student", "").strip()
    lecturer = request.args.get("lecturer_id", "").strip()

    if status not in ("pending", "active", "completed"):
        status = ""
    if topic_status not in ("none", "pending", "published", "approved",
                            "rejected", "revision_requested"):
        topic_status = ""
    if submission_status not in ("none",) + SUBMISSION_STATUSES:
        submission_status = ""
    lecturer = "none" if lecturer == "none" else _id_filter("lecturer_id")
    session_id = _id_filter("session_id")

    rows = list_projects(
        session_id=session_id, student=student, lecturer_id=lecturer,
        status=status, topic_status=topic_status,
        submission_status=submission_status,
    )
    return render_template(
        "admin/projects.html",
        projects=rows,
        summary=project_status_summary(),
        sessions=list_sessions(),
        lecturers=list_users(role="lecturer"),
        status=status, topic_status=topic_status,
        submission_status=submission_status, student=student,
        lecturer=lecturer, session_id=session_id,
        filtered=any((status, topic_status, submission_status, student,
                      lecturer, session_id)),
    )


@bp.route("/projects/<int:project_id>")
@role_required("admin")
def project_detail(project_id):
    project = get_project(project_id)
    if project is None:
        abort(404)
    return render_template(
        "admin/project_detail.html",
        project=project,
        milestones=list_milestones(project_id=str(project_id)),
        submissions=get_project_submissions(project_id),
        history=assignment_history(project_id),
    )


@bp.post("/projects/<int:project_id>/status")
@role_required("admin")
def project_status(project_id):
    project = get_project(project_id)
    if project is None:
        abort(404)
    new_status = request.form.get("status", "").strip().lower()
    if new_status not in ("pending", "active", "completed"):
        flash("Choose a valid project status.", "error")
    elif new_status == project["status"]:
        flash("The project already has that status.", "info")
    else:
        update_project_status(project_id, new_status)
        flash(f"Project status changed to {new_status}.", "success")
    return redirect(url_for("admin.project_detail", project_id=project_id))


# ---------------------------------------------------------------------------
# Supervisor assignments
# ---------------------------------------------------------------------------
def _active_lecturer_or_error(lecturer_id, errors):
    lecturer = get_user_by_id(lecturer_id) if lecturer_id else None
    if lecturer is None or lecturer["role"] != "lecturer":
        errors.append("Select a valid lecturer.")
        return None
    if not lecturer["is_active"]:
        errors.append(
            f"{lecturer['full_name']} is deactivated and cannot be assigned."
        )
        return None
    return lecturer


@bp.route("/assignments")
@role_required("admin")
def assignments():
    state = request.args.get("state", "").strip().lower()
    if state not in ("assigned", "unassigned", "inactive"):
        state = ""
    search = request.args.get("search", "").strip()
    lecturer = "none" if request.args.get("lecturer_id") == "none" else _id_filter("lecturer_id")
    session_id = _id_filter("session_id")

    rows = list_projects(
        session_id=session_id, student=search, lecturer_id=lecturer,
        order="student",
    )
    if state == "assigned":
        rows = [r for r in rows if r["lecturer_id"]]
    elif state == "unassigned":
        rows = [r for r in rows if not r["lecturer_id"]]
    elif state == "inactive":
        rows = [r for r in rows if r["lecturer_id"] and not r["lecturer_active"]]

    return render_template(
        "admin/assignments.html",
        projects=rows,
        workloads=list_lecturers_with_workload(),
        lecturers=list_active_lecturers(),
        students=list_active_students(),
        sessions=list_sessions(),
        state=state, search=search, lecturer=lecturer, session_id=session_id,
        prefill_student=_int_arg("student_id"),
        current_session=get_current_session(),
        form={},
    )


@bp.post("/assignments/assign")
@role_required("admin")
def assignment_create():
    errors = []
    student_id = _int_arg("student_id", request.form)
    lecturer_id = _int_arg("lecturer_id", request.form)
    title = " ".join(request.form.get("project_title", "").split())

    student = get_user_by_id(student_id) if student_id else None
    if student is None or student["role"] != "student":
        errors.append("Select a valid student.")
        student = None
    elif not student["is_active"]:
        errors.append(f"{student['full_name']}'s account is deactivated.")
        student = None

    lecturer = _active_lecturer_or_error(lecturer_id, errors)

    project = get_project_for_student(student["id"]) if student else None
    if student and project is None and title:
        # The title is optional: it is only an override of the working title.
        if len(title) < 5:
            errors.append("A project title must be at least 5 characters.")
        elif len(title) > 200:
            errors.append("The project title must be 200 characters or fewer.")

    if project and lecturer:
        if project["lecturer_id"] == lecturer["id"]:
            errors.append(
                f"{lecturer['full_name']} is already supervising "
                f"{project['student_name']}. No duplicate assignment was made."
            )
        elif project["lecturer_id"]:
            errors.append(
                f"{project['student_name']} is already supervised by "
                f"{project['lecturer_name']}. Use Change supervisor instead."
            )
        elif project["status"] == "completed":
            errors.append("This project is completed and cannot be assigned.")

    if errors:
        for message in errors:
            flash(message, "error")
        return redirect(url_for("admin.assignments", student_id=student_id or ""))

    if project is None:
        current = get_current_session()
        # Working title: what the admin typed, else the student's own pending
        # proposal, else a placeholder. It is replaced when a topic is chosen
        # or approved.
        working_title = (
            title
            or get_working_title(student["id"])
            or f"Untitled project ({student['full_name']})"
        )
        project_id = create_project_for_student(
            student["id"], working_title, current["id"] if current else None
        )
    else:
        project_id = project["id"]
    set_project_supervisor(project_id, lecturer["id"], g.user["id"])
    flash(
        f"{lecturer['full_name']} is now supervising {student['full_name']}.",
        "success",
    )
    return redirect(url_for("admin.assignments"))


@bp.route("/assignments/<int:project_id>/change", methods=("GET", "POST"))
@role_required("admin")
def assignment_change(project_id):
    project = get_project(project_id)
    if project is None:
        abort(404)

    if request.method == "POST":
        errors = []
        lecturer = _active_lecturer_or_error(_int_arg("lecturer_id", request.form), errors)
        if project["status"] == "completed":
            errors.append("A completed project's supervisor cannot be changed.")
        if lecturer and not project["lecturer_id"]:
            errors.append("This project has no supervisor yet. Assign one instead.")
        elif lecturer and lecturer["id"] == project["lecturer_id"]:
            errors.append(
                f"{lecturer['full_name']} is already the supervisor. "
                "Choose a different lecturer."
            )
        if errors:
            for message in errors:
                flash(message, "error")
        else:
            set_project_supervisor(project_id, lecturer["id"], g.user["id"])
            flash(
                f"Supervisor for {project['student_name']} changed to "
                f"{lecturer['full_name']}.",
                "success",
            )
            return redirect(url_for("admin.assignments"))

    return render_template(
        "admin/assignment_change.html",
        project=project,
        lecturers=[l for l in list_active_lecturers()
                   if l["id"] != project["lecturer_id"]],
        history=assignment_history(project_id),
    )


# ---------------------------------------------------------------------------
# Deadlines and milestones
# ---------------------------------------------------------------------------
@bp.route("/deadlines")
@role_required("admin")
def deadlines():
    status = request.args.get("status", "").strip().lower()
    if status not in ("overdue", "upcoming", "pending", "completed"):
        status = ""
    search = request.args.get("search", "").strip()
    session_id = _id_filter("session_id")
    return render_template(
        "admin/deadlines.html",
        milestones=list_milestones(status=status, session_id=session_id, search=search),
        summary=milestone_summary(),
        sessions=list_sessions(),
        status=status, search=search, session_id=session_id,
    )


def _validate_milestone_form(milestone=None, creating=True):
    form = {
        "scope": request.form.get("scope", "project").strip().lower(),
        "project_id": request.form.get("project_id", "").strip(),
        "session_id": request.form.get("session_id", "").strip(),
        "title": " ".join(request.form.get("title", "").split()),
        "description": request.form.get("description", "").strip(),
        "due_date": request.form.get("due_date", "").strip(),
        "status": request.form.get("status", "pending").strip().lower(),
    }
    errors = []

    if len(form["title"]) < 3:
        errors.append("The milestone name must be at least 3 characters.")
    elif len(form["title"]) > 150:
        errors.append("The milestone name must be 150 characters or fewer.")
    if len(form["description"]) > 1000:
        errors.append("The description must be 1000 characters or fewer.")
    if _parse_date(form["due_date"]) is None:
        errors.append("Enter a valid due date.")
    if not creating and form["status"] not in ("pending", "completed"):
        errors.append("Choose a valid milestone status.")

    target_project = None
    target_session = None
    if creating:
        if form["scope"] not in ("project", "session"):
            form["scope"] = "project"
            errors.append("Choose whether the deadline is for one project or a session.")
        elif form["scope"] == "project":
            pid = int(form["project_id"]) if form["project_id"].isdigit() else None
            target_project = get_project(pid) if pid else None
            if target_project is None:
                errors.append("Select a valid project.")
            elif target_project["status"] == "completed":
                errors.append("Deadlines cannot be added to a completed project.")
            elif form["title"] and milestone_exists(target_project["id"], form["title"]):
                errors.append(
                    f"{target_project['student_name']} already has a milestone "
                    "with that name."
                )
        else:
            sid = int(form["session_id"]) if form["session_id"].isdigit() else None
            target_session = get_session(sid) if sid else None
            if target_session is None:
                errors.append("Select a valid academic session.")
            elif target_session["is_closed"]:
                errors.append(f"{target_session['name']} is closed.")
    elif form["title"] and milestone_exists(
        milestone["project_id"], form["title"], exclude_id=milestone["id"]
    ):
        errors.append("This project already has a milestone with that name.")

    return form, errors, target_project, target_session


def _milestone_form_context(**extra):
    open_projects = [p for p in list_projects(order="student")
                     if p["status"] != "completed"]
    context = {
        "projects": open_projects,
        "sessions": [s for s in list_sessions() if not s["is_closed"]],
    }
    context.update(extra)
    return context


@bp.route("/deadlines/create", methods=("GET", "POST"))
@role_required("admin")
def milestone_create():
    if request.method == "POST":
        form, errors, project, session = _validate_milestone_form()
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/milestone_form.html", mode="create", form=form,
                **_milestone_form_context(),
            )
        if project:
            create_milestone(project["id"], form["title"], form["description"],
                             form["due_date"])
            flash(
                f"Milestone \"{form['title']}\" created for {project['student_name']}.",
                "success",
            )
        else:
            created, skipped = create_milestones_for_session(
                session["id"], form["title"], form["description"], form["due_date"]
            )
            if not created and not skipped:
                flash(f"{session['name']} has no open projects yet, so nothing was created.", "error")
                return render_template(
                    "admin/milestone_form.html", mode="create", form=form,
                    **_milestone_form_context(),
                )
            message = f"Milestone \"{form['title']}\" created for {created} project(s) in {session['name']}."
            if skipped:
                message += f" {skipped} project(s) already had it and were skipped."
            flash(message, "success")
        return redirect(url_for("admin.deadlines"))

    return render_template(
        "admin/milestone_form.html", mode="create",
        form={"scope": "project", "project_id": request.args.get("project_id", "")},
        **_milestone_form_context(),
    )


@bp.route("/deadlines/<int:milestone_id>/edit", methods=("GET", "POST"))
@role_required("admin")
def milestone_edit(milestone_id):
    milestone = get_milestone(milestone_id)
    if milestone is None:
        abort(404)

    if request.method == "POST":
        form, errors, _, _ = _validate_milestone_form(milestone, creating=False)
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template(
                "admin/milestone_form.html", mode="edit", milestone=milestone,
                form=form,
            )
        update_milestone(milestone_id, form["title"], form["description"],
                         form["due_date"], form["status"])
        flash(f"Milestone \"{form['title']}\" updated.", "success")
        return redirect(url_for("admin.deadlines"))

    return render_template(
        "admin/milestone_form.html", mode="edit", milestone=milestone,
        form=dict(milestone),
    )


@bp.route("/reports")
@role_required("admin")
def reports():
    stats = admin_dashboard_stats()
    return render_section(
        "Reports",
        "Administration",
        "Summaries and exports for the project office.",
        stats=[
            ("Students", stats["students"], "Registered"),
            ("Projects", stats["projects"], "All statuses"),
            ("Submissions awaiting review", stats["pending_submissions"], "Status: submitted"),
        ],
        coming="Printable and exportable reports are added in a later stage.",
    )
