"""Lecturer routes.

Everything here is scoped to the signed-in lecturer's own students. A student,
project, proposal or document that belongs to someone else's supervision is
answered with 404, and every decision is validated again in the model layer.
"""

from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, url_for,
)

from auth import role_required
from models import (
    LECTURER_TOPIC_DESC_MAX,
    LECTURER_TOPIC_DESC_MIN,
    LECTURER_TOPIC_TITLE_MAX,
    LECTURER_TOPIC_TITLE_MIN,
    create_lecturer_topic,
    find_duplicate_lecturer_topic,
    get_current_session,
    get_lecturer_own_topic,
    lecturer_topic_block_reason,
    list_lecturer_own_topics,
    set_lecturer_topic_archived,
    update_lecturer_topic,
    DOCUMENT_TYPES,
    LECTURER_TOPIC_TABS,
    SUBMISSION_STATUS_LABELS,
    add_feedback,
    count_unread_notifications,
    get_lecturer_projects,
    get_lecturer_submission,
    get_lecturer_submissions,
    get_lecturer_topic,
    get_project,
    get_project_feedback,
    get_project_submissions,
    get_student_proposals,
    get_topic,
    lecturer_dashboard_stats,
    lecturer_pending_submissions,
    lecturer_pending_topics,
    lecturer_topic_counts,
    lecturer_upcoming_deadline_count,
    list_lecturer_feedback,
    list_lecturer_topics,
    list_milestones,
    list_notifications,
    list_projects,
    mark_all_notifications_read,
    mark_notification_read,
    mark_under_review,
    milestone_progress,
    review_submission,
    review_topic,
    student_topic_state,
    submission_feedback,
    submission_versions,
    upcoming_milestones_for_lecturer,
)
from uploads import send_submission_file

bp = Blueprint("lecturer", __name__, url_prefix="/lecturer")


def _dashboard_page(topic_form=None):
    lecturer_id = g.user["id"]
    stats = lecturer_dashboard_stats(lecturer_id)
    topics = lecturer_pending_topics(lecturer_id)
    stats["pending_topic_reviews"] = len(topics)
    stats["upcoming_deadlines"] = lecturer_upcoming_deadline_count(lecturer_id)

    return render_template(
        "lecturer/dashboard.html",
        stats=stats,
        projects=get_lecturer_projects(lecturer_id),
        upcoming=upcoming_milestones_for_lecturer(lecturer_id),
        topics_waiting=topics[:5],
        submissions_waiting=lecturer_pending_submissions(lecturer_id),
        my_topics=list_lecturer_own_topics(lecturer_id),
        topic_form=topic_form or {},
        topic_block_reason=lecturer_topic_block_reason(),
        topic_title_max=LECTURER_TOPIC_TITLE_MAX,
        topic_desc_max=LECTURER_TOPIC_DESC_MAX,
        topic_desc_min=LECTURER_TOPIC_DESC_MIN,
    )


@bp.route("/")
@role_required("lecturer")
def dashboard():
    return _dashboard_page()


# ---------------------------------------------------------------------------
# Topics proposed by this lecturer for their own students
# ---------------------------------------------------------------------------
def _validate_own_topic(session_id, exclude_id=None):
    # Only title and description are read; owner, status and visibility are
    # always set on the server.
    form = {
        "title": " ".join(request.form.get("title", "").split()),
        "description": request.form.get("description", "").strip(),
    }
    errors = []
    if len(form["title"]) < LECTURER_TOPIC_TITLE_MIN:
        errors.append(f"The title must be at least {LECTURER_TOPIC_TITLE_MIN} characters.")
    elif len(form["title"]) > LECTURER_TOPIC_TITLE_MAX:
        errors.append(f"The title must be {LECTURER_TOPIC_TITLE_MAX} characters or fewer.")
    if len(form["description"]) < LECTURER_TOPIC_DESC_MIN:
        errors.append(f"Describe the topic in at least {LECTURER_TOPIC_DESC_MIN} characters.")
    elif len(form["description"]) > LECTURER_TOPIC_DESC_MAX:
        errors.append(f"The description must be {LECTURER_TOPIC_DESC_MAX} characters or fewer.")
    if form["title"] and find_duplicate_lecturer_topic(
        g.user["id"], form["title"], session_id, exclude_id=exclude_id
    ):
        errors.append("You already have a topic with that title this session.")
    return form, errors


@bp.post("/my-topics")
@role_required("lecturer")
def topic_create():
    reason = lecturer_topic_block_reason()
    if reason:
        flash(reason, "error")
        return redirect(url_for("lecturer.dashboard") + "#my-topics")
    session = get_current_session()
    form, errors = _validate_own_topic(session["id"])
    if errors:
        for message in errors:
            flash(message, "error")
        return _dashboard_page(form)
    create_lecturer_topic(g.user["id"], form["title"], form["description"])
    flash(f"Your topic \"{form['title']}\" was published to your assigned students.",
          "success")
    return redirect(url_for("lecturer.dashboard") + "#my-topics")


@bp.route("/my-topics/<int:topic_id>/edit", methods=("GET", "POST"))
@role_required("lecturer")
def my_topic_edit(topic_id):
    topic = get_lecturer_own_topic(g.user["id"], topic_id)
    if topic is None:
        abort(404)  # also hides other lecturers' topics
    if topic["chosen_by_id"]:
        flash("A student has already chosen this topic, so it can no longer be edited.",
              "error")
        return redirect(url_for("lecturer.dashboard") + "#my-topics")
    if request.method == "POST":
        form, errors = _validate_own_topic(topic["session_id"], exclude_id=topic_id)
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("lecturer/my_topic_edit.html", topic=topic, form=form,
                                   title_max=LECTURER_TOPIC_TITLE_MAX,
                                   desc_max=LECTURER_TOPIC_DESC_MAX)
        ok, message = update_lecturer_topic(
            g.user["id"], topic_id, form["title"], form["description"])
        flash("Topic updated." if ok else message, "success" if ok else "error")
        return redirect(url_for("lecturer.dashboard") + "#my-topics")
    return render_template("lecturer/my_topic_edit.html", topic=topic, form=topic,
                           title_max=LECTURER_TOPIC_TITLE_MAX,
                           desc_max=LECTURER_TOPIC_DESC_MAX)


@bp.post("/my-topics/<int:topic_id>/archive")
@role_required("lecturer")
def my_topic_archive(topic_id):
    if get_lecturer_own_topic(g.user["id"], topic_id) is None:
        abort(404)
    ok, message = set_lecturer_topic_archived(g.user["id"], topic_id, True)
    flash(f"\"{message}\" is hidden from students." if ok else message,
          "success" if ok else "error")
    return redirect(url_for("lecturer.dashboard") + "#my-topics")


@bp.post("/my-topics/<int:topic_id>/restore")
@role_required("lecturer")
def my_topic_restore(topic_id):
    if get_lecturer_own_topic(g.user["id"], topic_id) is None:
        abort(404)
    ok, message = set_lecturer_topic_archived(g.user["id"], topic_id, False)
    flash(f"\"{message}\" is visible to your students again." if ok else message,
          "success" if ok else "error")
    return redirect(url_for("lecturer.dashboard") + "#my-topics")


# ---------------------------------------------------------------------------
# My students and my projects
# ---------------------------------------------------------------------------
def _supervised(search="", status=""):
    if status not in ("pending", "active", "completed"):
        status = ""
    return list_projects(
        lecturer_id=str(g.user["id"]), student=search, status=status,
        order="student",
    ), status


@bp.route("/students")
@role_required("lecturer")
def students():
    search = request.args.get("search", "").strip()
    rows, _ = _supervised(search)
    return render_template(
        "lecturer/students.html", projects=rows, search=search,
        total=len(list_projects(lecturer_id=str(g.user["id"]))),
    )


@bp.route("/projects")
@role_required("lecturer")
def projects():
    search = request.args.get("search", "").strip()
    rows, status = _supervised(search, request.args.get("status", "").strip().lower())
    everything = list_projects(lecturer_id=str(g.user["id"]))
    return render_template(
        "lecturer/projects.html",
        projects=rows, search=search, status=status, total=len(everything),
        summary={
            "pending": sum(1 for p in everything if p["status"] == "pending"),
            "active": sum(1 for p in everything if p["status"] == "active"),
            "completed": sum(1 for p in everything if p["status"] == "completed"),
        },
    )


def _own_project_or_404(project_id):
    project = get_project(project_id)
    if project is None or project["lecturer_id"] != g.user["id"]:
        abort(404)
    return project


@bp.route("/projects/<int:project_id>")
@role_required("lecturer")
def project_detail(project_id):
    project = _own_project_or_404(project_id)
    topic = (get_topic(project["topic_id"], include_lecturer=True)
             if project["topic_id"] else None)
    proposals = get_student_proposals(project["student_id"])
    for item in proposals:
        item["state"] = student_topic_state(item)
    if topic is None and proposals:
        topic = proposals[0]
    milestones = list_milestones(project_id=str(project_id))
    return render_template(
        "lecturer/project_detail.html",
        project=project,
        topic=topic,
        topic_state=student_topic_state(topic) if topic else None,
        proposals=proposals,
        milestones=milestones,
        progress=milestone_progress(milestones),
        submissions=get_project_submissions(project_id),
        feedback=get_project_feedback(project_id),
    )


@bp.post("/projects/<int:project_id>/feedback")
@role_required("lecturer")
def project_feedback(project_id):
    _own_project_or_404(project_id)
    ok, message = add_feedback(project_id, g.user["id"], request.form.get("message", ""))
    flash(message, "success" if ok else "error")
    return redirect(url_for("lecturer.project_detail", project_id=project_id) + "#feedback")


# ---------------------------------------------------------------------------
# Topic reviews
# ---------------------------------------------------------------------------
@bp.route("/topic-reviews")
@role_required("lecturer")
def topic_reviews():
    tab = request.args.get("tab", "pending").strip().lower()
    valid = {key for key, _ in LECTURER_TOPIC_TABS}
    if tab != "all" and tab not in valid:
        tab = "pending"
    search = request.args.get("search", "").strip()
    return render_template(
        "lecturer/topic_reviews.html",
        topics=list_lecturer_topics(g.user["id"], "" if tab == "all" else tab, search),
        counts=lecturer_topic_counts(g.user["id"]),
        tabs=LECTURER_TOPIC_TABS,
        tab=tab, search=search,
    )


@bp.route("/topic-reviews/<int:topic_id>")
@role_required("lecturer")
def topic_review(topic_id):
    # Only proposals from students currently assigned to this lecturer.
    topic = get_lecturer_topic(g.user["id"], topic_id)
    if topic is None:
        abort(404)
    history = [p for p in get_student_proposals(topic["proposed_by"]) if p["id"] != topic_id]
    for item in history:
        item["state"] = student_topic_state(item)
    return render_template(
        "lecturer/topic_review.html",
        topic=topic,
        history=history,
        can_decide=topic["tab"] == "pending",
    )


@bp.post("/topic-reviews/<int:topic_id>/review")
@role_required("lecturer")
def topic_decide(topic_id):
    if get_lecturer_topic(g.user["id"], topic_id) is None:
        abort(404)
    ok, message = review_topic(
        topic_id, g.user["id"],
        request.form.get("decision", "").strip(),
        request.form.get("comment", ""),
    )
    flash(f"Saved: {message}." if ok else message, "success" if ok else "error")
    return redirect(url_for("lecturer.topic_review", topic_id=topic_id))


# ---------------------------------------------------------------------------
# Document review
# ---------------------------------------------------------------------------
@bp.route("/submissions")
@role_required("lecturer")
def submissions():
    status = request.args.get("status", "").strip().lower()
    document_type = request.args.get("type", "").strip()
    search = request.args.get("search", "").strip()
    if status not in SUBMISSION_STATUS_LABELS:
        status = ""
    if document_type not in DOCUMENT_TYPES:
        document_type = ""
    rows = get_lecturer_submissions(g.user["id"], status, document_type, search)
    everything = get_lecturer_submissions(g.user["id"])
    return render_template(
        "lecturer/submissions.html",
        submissions=rows,
        waiting=sum(1 for r in everything if r["status"] in ("submitted", "under_review")),
        total=len(everything),
        document_types=DOCUMENT_TYPES,
        statuses=SUBMISSION_STATUS_LABELS,
        status=status, document_type=document_type, search=search,
    )


@bp.route("/submissions/<int:submission_id>")
@role_required("lecturer")
def submission_review(submission_id):
    # Only documents of students currently assigned to this lecturer.
    submission = get_lecturer_submission(g.user["id"], submission_id)
    if submission is None:
        abort(404)
    # Opening a newly submitted document starts the review.
    if mark_under_review(g.user["id"], submission_id):
        submission = get_lecturer_submission(g.user["id"], submission_id)
    return render_template(
        "lecturer/submission_review.html",
        submission=submission,
        versions=submission_versions(submission["project_id"],
                                     submission["document_type"]),
        feedback=submission_feedback(submission_id),
        can_decide=submission["status"] in ("submitted", "under_review"),
    )


@bp.post("/submissions/<int:submission_id>/review")
@role_required("lecturer")
def submission_decide(submission_id):
    if get_lecturer_submission(g.user["id"], submission_id) is None:
        abort(404)
    ok, message = review_submission(
        g.user["id"], submission_id,
        request.form.get("action", "").strip(),
        request.form.get("comment", ""),
    )
    flash(message if not ok else f"Saved: {message}.", "success" if ok else "error")
    return redirect(url_for("lecturer.submission_review", submission_id=submission_id))


@bp.route("/submissions/<int:submission_id>/download")
@role_required("lecturer")
def submission_download(submission_id):
    submission = get_lecturer_submission(g.user["id"], submission_id)
    if submission is None:
        abort(404)
    response = send_submission_file(submission)
    if response is None:
        abort(404)
    mark_under_review(g.user["id"], submission_id)
    return response


@bp.route("/feedback")
@role_required("lecturer")
def feedback():
    decision = request.args.get("decision", "").strip().lower()
    if decision not in ("approved", "rejected", "revision_requested", "comment"):
        decision = ""
    search = request.args.get("search", "").strip()
    return render_template(
        "lecturer/feedback.html",
        feedback=list_lecturer_feedback(g.user["id"], decision, search),
        total=len(list_lecturer_feedback(g.user["id"])),
        decision=decision, search=search,
    )


@bp.route("/notifications")
@role_required("lecturer")
def notifications():
    category = request.args.get("category", "").strip().lower()
    if category not in ("topic", "submission", "assignment"):
        category = ""
    return render_template(
        "lecturer/notifications.html",
        notifications=list_notifications(g.user["id"], category),
        category=category,
        unread=count_unread_notifications(g.user["id"]),
    )


@bp.post("/notifications/<int:notification_id>/read")
@role_required("lecturer")
def notification_read(notification_id):
    if not mark_notification_read(g.user["id"], notification_id):
        abort(404)
    return redirect(url_for("lecturer.notifications"))


@bp.post("/notifications/read-all")
@role_required("lecturer")
def notifications_read_all():
    count = mark_all_notifications_read(g.user["id"])
    flash(f"Marked {count} notification(s) as read." if count
          else "You have no unread notifications.", "info")
    return redirect(url_for("lecturer.notifications"))
