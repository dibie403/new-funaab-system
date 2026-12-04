"""Student routes.

Every page here is scoped to the signed-in student: no route takes a student
or project id, and proposals and notifications are looked up by owner.
Document upload and the feedback inbox are added in later stages.
"""

from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, url_for,
)

from auth import role_required
from models import (
    DOCUMENT_TYPES,
    SUBMISSION_STATUS_LABELS,
    create_submission,
    document_overview,
    get_student_submission,
    get_student_submissions,
    latest_submission_of_type,
    list_student_feedback,
    upload_block_reason,
    ensure_deadline_notifications,
    find_duplicate_proposal,
    get_current_session,
    get_project_feedback,
    get_project_submissions,
    get_published_topic,
    get_supervisor_topic,
    list_supervisor_topics,
    get_student_proposal,
    get_student_proposals,
    list_notifications,
    list_published_topics,
    mark_all_notifications_read,
    mark_notification_read,
    milestone_progress,
    proposal_block_reason,
    resubmit_proposal,
    select_block_reason,
    select_topic,
    student_topic_state,
    submit_proposal,
    withdraw_proposal,
    today_iso,
    count_student_rows,
    count_unread_notifications,
    get_project_milestones,
    get_student_feedback,
    get_student_latest_submission,
    get_student_latest_topic,
    get_student_project,
    get_student_submission_summary,
    get_student_topic,
    count_available_topics,
    upcoming_milestones_for_student,
)
from sections import render_section
from uploads import (
    delete_stored_file, max_upload_bytes, send_submission_file, store_upload,
    validate_upload,
)

bp = Blueprint("student", __name__, url_prefix="/student")

PROPOSAL_TITLE_MIN, PROPOSAL_TITLE_MAX = 5, 200
PROPOSAL_DESC_MIN, PROPOSAL_DESC_MAX = 20, 5000


@bp.before_request
def refresh_deadline_reminders():
    """Turn real milestones due within a week into notifications."""
    user = g.get("user")
    if user is not None and user["role"] == "student" \
            and not user["must_change_password"]:
        ensure_deadline_notifications(user["id"])


@bp.route("/")
@role_required("student")
def dashboard():
    student_id = g.user["id"]
    project = get_student_project(student_id)
    milestones = get_project_milestones(project["id"]) if project else []
    completed = sum(1 for item in milestones if item["status"] == "completed")
    progress = round(completed * 100 / len(milestones)) if milestones else 0

    # The approved topic linked to the project wins; otherwise show the most
    # recent proposal so the student can see where it stands.
    topic = get_student_topic(project["topic_id"]) if project else None
    if topic is None:
        topic = get_student_latest_topic(student_id)

    return render_template(
        "student/dashboard.html",
        project=project,
        topic=topic,
        milestones=milestones,
        completed_milestones=completed,
        progress=progress,
        upcoming=upcoming_milestones_for_student(project["id"]) if project else [],
        feedback=get_student_feedback(student_id),
        submission_summary=get_student_submission_summary(student_id),
        latest_submission=get_student_latest_submission(student_id),
    )


# ---------------------------------------------------------------------------
# Available topics
# ---------------------------------------------------------------------------
@bp.route("/topics")
@role_required("student")
def topics():
    search = request.args.get("search", "").strip()
    availability = request.args.get("availability", "").strip().lower()
    if availability not in ("available", "taken", "mine", "closed"):
        availability = ""
    rows = list_published_topics(g.user["id"], search=search,
                                 availability=availability)
    return render_template(
        "student/topics.html",
        topics=rows,
        search=search,
        availability=availability,
        published_total=count_available_topics(),
        current_session=get_current_session(),
        project=get_student_project(g.user["id"]),
        supervisor_topics=list_supervisor_topics(
            g.user["id"], search=search, availability=availability),
    )


@bp.route("/topics/<int:topic_id>")
@role_required("student")
def topic_detail(topic_id):
    topic = (get_published_topic(g.user["id"], topic_id)
             or get_supervisor_topic(g.user["id"], topic_id))
    if topic is None:
        abort(404)
    return render_template(
        "student/topic_detail.html",
        topic=topic,
        block_reason=select_block_reason(g.user["id"], topic),
    )


@bp.post("/topics/<int:topic_id>/select")
@role_required("student")
def topic_select(topic_id):
    ok, message = select_topic(g.user["id"], topic_id)
    if ok:
        flash(f"You chose the topic \"{message}\". It is now your project topic.",
              "success")
        return redirect(url_for("student.project"))
    flash(message, "error")
    if (get_published_topic(g.user["id"], topic_id) is None
            and get_supervisor_topic(g.user["id"], topic_id) is None):
        return redirect(url_for("student.topics"))
    return redirect(url_for("student.topic_detail", topic_id=topic_id))


# ---------------------------------------------------------------------------
# Topic proposals
# ---------------------------------------------------------------------------
def _validate_proposal(exclude_id=None, session_id=None):
    # Only these two fields are read; status, owner and reviewer can never be
    # set from the form.
    form = {
        "title": " ".join(request.form.get("title", "").split()),
        "description": request.form.get("description", "").strip(),
    }
    errors = []
    if len(form["title"]) < PROPOSAL_TITLE_MIN:
        errors.append(f"The title must be at least {PROPOSAL_TITLE_MIN} characters.")
    elif len(form["title"]) > PROPOSAL_TITLE_MAX:
        errors.append(f"The title must be {PROPOSAL_TITLE_MAX} characters or fewer.")
    if len(form["description"]) < PROPOSAL_DESC_MIN:
        errors.append(
            f"Describe the project in at least {PROPOSAL_DESC_MIN} characters."
        )
    elif len(form["description"]) > PROPOSAL_DESC_MAX:
        errors.append(
            f"The description must be {PROPOSAL_DESC_MAX} characters or fewer."
        )
    if form["title"] and find_duplicate_proposal(
        form["title"], session_id, exclude_id=exclude_id
    ):
        errors.append("A topic with that title already exists this session.")
    return form, errors


def _proposal_page(form=None, **extra):
    project = get_student_project(g.user["id"])
    proposals = get_student_proposals(g.user["id"])
    for item in proposals:
        item["state"] = student_topic_state(item)
    return render_template(
        "student/propose.html",
        form=form or {},
        proposals=proposals,
        block_reason=proposal_block_reason(g.user["id"]),
        has_supervisor=bool(project and project["lecturer_id"]),
        **extra,
    )


@bp.route("/propose-topic", methods=("GET", "POST"))
@role_required("student")
def propose_topic():
    if request.method == "POST":
        reason = proposal_block_reason(g.user["id"])
        if reason:
            flash(reason, "error")
            return redirect(url_for("student.propose_topic"))
        session = get_current_session()
        form, errors = _validate_proposal(session_id=session["id"])
        if errors:
            for message in errors:
                flash(message, "error")
            return _proposal_page(form)
        submit_proposal(g.user["id"], form["title"], form["description"])
        flash(
            f"Your topic \"{form['title']}\" was submitted and is Pending Review.",
            "success",
        )
        return redirect(url_for("student.propose_topic"))
    return _proposal_page()


@bp.route("/proposals/<int:topic_id>/edit", methods=("GET", "POST"))
@role_required("student")
def proposal_edit(topic_id):
    proposal = get_student_proposal(g.user["id"], topic_id)
    if proposal is None:
        abort(404)  # also hides other students' proposals

    if proposal["status"] != "revision_requested":
        messages = {
            "approved": "Approved topics cannot be changed without "
                        "authorization from the project office.",
            "pending": "This proposal is under review and cannot be edited now.",
            "rejected": "This proposal was "
                        + ("withdrawn" if proposal["withdrawn_at"] else "rejected")
                        + ". Submit a new proposal instead.",
        }
        flash(messages.get(proposal["status"], "This proposal cannot be edited."),
              "error")
        return redirect(url_for("student.propose_topic"))

    if request.method == "POST":
        form, errors = _validate_proposal(
            exclude_id=topic_id, session_id=proposal["session_id"]
        )
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("student/proposal_edit.html",
                                   proposal=proposal, form=form)
        if not resubmit_proposal(g.user["id"], topic_id, form["title"],
                                 form["description"]):
            flash("This proposal can no longer be edited.", "error")
            return redirect(url_for("student.propose_topic"))
        flash("Your topic was updated and resubmitted. It is Pending Review.",
              "success")
        return redirect(url_for("student.propose_topic"))

    return render_template("student/proposal_edit.html", proposal=proposal,
                           form=proposal)


@bp.post("/proposals/<int:topic_id>/withdraw")
@role_required("student")
def proposal_withdraw(topic_id):
    if get_student_proposal(g.user["id"], topic_id) is None:
        abort(404)  # not theirs, or does not exist
    ok, message = withdraw_proposal(g.user["id"], topic_id)
    if ok:
        flash(f"Your proposal \"{message}\" was withdrawn. You can now submit "
              "a new proposal or choose a published topic.", "success")
    else:
        flash(message, "error")
    return redirect(url_for("student.propose_topic"))


# ---------------------------------------------------------------------------
# My project
# ---------------------------------------------------------------------------
@bp.route("/project")
@role_required("student")
def project():
    student_id = g.user["id"]
    current = get_student_project(student_id)
    today = today_iso()

    topic = get_student_topic(current["topic_id"]) if current else None
    if topic is None:
        topic = get_student_latest_topic(student_id)
    milestones = get_project_milestones(current["id"]) if current else []
    for item in milestones:
        item["overdue"] = item["status"] == "pending" and item["due_date"] < today

    return render_template(
        "student/project.html",
        project=current,
        topic=topic,
        topic_state=student_topic_state(topic),
        milestones=milestones,
        progress=milestone_progress(milestones, today),
        deadlines=[m for m in milestones if m["status"] == "pending"],
        submissions=get_project_submissions(current["id"]) if current else [],
        feedback=get_project_feedback(current["id"]) if current else [],
        today=today,
    )


# ---------------------------------------------------------------------------
# Documents: upload, history, download, feedback
# ---------------------------------------------------------------------------
def _submit_page(selected_type=""):
    project = get_student_project(g.user["id"])
    return render_template(
        "student/submit.html",
        project=project,
        overview=document_overview(project),
        document_types=DOCUMENT_TYPES,
        selected_type=selected_type if selected_type in DOCUMENT_TYPES else "",
        max_mb=max_upload_bytes() / (1024 * 1024),
        no_project_reason=upload_block_reason(None, None) if project is None else None,
    )


@bp.route("/submit", methods=("GET", "POST"))
@role_required("student")
def submit_documents():
    if request.method == "GET":
        return _submit_page(request.args.get("type", ""))

    student_id = g.user["id"]
    document_type = request.form.get("document_type", "").strip()
    if document_type not in DOCUMENT_TYPES:
        flash("Choose a valid document type.", "error")
        return _submit_page()

    # Check the rules before touching the disk, so a refused upload leaves
    # no file behind.
    project = get_student_project(student_id)
    reason = upload_block_reason(
        project,
        latest_submission_of_type(project["id"], document_type) if project else None,
    )
    if reason:
        flash(reason, "error")
        return _submit_page(document_type)

    error, ext, size, display_name = validate_upload(request.files.get("file"))
    if error:
        flash(error, "error")
        return _submit_page(document_type)

    stored_name = store_upload(request.files["file"], ext)
    ok, message, _, version = create_submission(
        student_id, document_type, display_name, stored_name, size
    )
    if not ok:
        delete_stored_file(stored_name)  # never keep a file with no record
        flash(message, "error")
        return _submit_page(document_type)

    flash(f"{document_type} (version {version}) was uploaded and sent to your "
          "supervisor for review.", "success")
    return redirect(url_for("student.submission_history"))


@bp.route("/submissions")
@role_required("student")
def submission_history():
    status = request.args.get("status", "").strip().lower()
    document_type = request.args.get("type", "").strip()
    if status not in SUBMISSION_STATUS_LABELS:
        status = ""
    if document_type not in DOCUMENT_TYPES:
        document_type = ""
    project = get_student_project(g.user["id"])
    overview = {row["document_type"]: row for row in document_overview(project)}
    return render_template(
        "student/submissions.html",
        submissions=get_student_submissions(g.user["id"], status, document_type),
        overview=overview,
        document_types=DOCUMENT_TYPES,
        statuses=SUBMISSION_STATUS_LABELS,
        status=status,
        document_type=document_type,
        total=len(get_student_submissions(g.user["id"])),
    )


@bp.route("/submissions/<int:submission_id>/download")
@role_required("student")
def submission_download(submission_id):
    # Looked up by owner: another student's id is simply "not found".
    submission = get_student_submission(g.user["id"], submission_id)
    if submission is None:
        abort(404)
    response = send_submission_file(submission)
    if response is None:
        abort(404)
    return response


@bp.route("/feedback")
@role_required("student")
def feedback():
    decision = request.args.get("decision", "").strip().lower()
    if decision not in ("approved", "rejected", "revision_requested", "comment"):
        decision = ""
    return render_template(
        "student/feedback.html",
        feedback=list_student_feedback(g.user["id"], decision),
        decision=decision,
    )


@bp.route("/notifications")
@role_required("student")
def notifications():
    category = request.args.get("category", "").strip().lower()
    if category not in ("topic", "assignment", "feedback", "deadline", "submission"):
        category = ""
    return render_template(
        "student/notifications.html",
        notifications=list_notifications(g.user["id"], category),
        category=category,
        unread=count_unread_notifications(g.user["id"]),
    )


@bp.post("/notifications/<int:notification_id>/read")
@role_required("student")
def notification_read(notification_id):
    # The query is restricted to the signed-in student's own rows.
    if not mark_notification_read(g.user["id"], notification_id):
        abort(404)
    return redirect(url_for("student.notifications"))


@bp.post("/notifications/read-all")
@role_required("student")
def notifications_read_all():
    count = mark_all_notifications_read(g.user["id"])
    flash(f"Marked {count} notification(s) as read." if count
          else "You have no unread notifications.", "info")
    return redirect(url_for("student.notifications"))
