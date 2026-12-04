"""Role-based sidebar navigation.

Every link is declared once here and resolved with ``url_for`` so a link can
never point at a route that does not exist. Only the list for the signed-in
user's role is ever sent to the template.
"""

from flask import g, request, url_for

# (label, endpoint, url kwargs, icon name)
NAVIGATION = {
    "admin": [
        ("Dashboard", "admin.dashboard", {}, "home"),
        ("Students", "admin.users", {"role": "student"}, "students"),
        ("Lecturers", "admin.users", {"role": "lecturer"}, "lecturers"),
        ("Academic Sessions", "admin.sessions", {}, "calendar"),
        ("Project Topics", "admin.topics", {}, "topic"),
        ("Projects", "admin.projects", {}, "folder"),
        ("Supervisor Assignments", "admin.assignments", {}, "link"),
        ("Deadlines", "admin.deadlines", {}, "clock"),
        ("Reports", "admin.reports", {}, "chart"),
    ],
    "lecturer": [
        ("Dashboard", "lecturer.dashboard", {}, "home"),
        ("My Students", "lecturer.students", {}, "students"),
        ("My Projects", "lecturer.projects", {}, "folder"),
        ("Topic Reviews", "lecturer.topic_reviews", {}, "topic"),
        ("Submissions", "lecturer.submissions", {}, "upload"),
        ("Feedback", "lecturer.feedback", {}, "message"),
        ("Notifications", "lecturer.notifications", {}, "bell"),
    ],
    "student": [
        ("Dashboard", "student.dashboard", {}, "home"),
        ("Available Topics", "student.topics", {}, "topic"),
        ("Propose Topic", "student.propose_topic", {}, "plus"),
        ("My Project", "student.project", {}, "folder"),
        ("Submit Documents", "student.submit_documents", {}, "upload"),
        ("Submission History", "student.submission_history", {}, "history"),
        ("Feedback", "student.feedback", {}, "message"),
        ("Notifications", "student.notifications", {}, "bell"),
    ],
}

# Pages that belong under a sidebar item without being the item itself.
RELATED_ENDPOINTS = {
    "admin.users": {"admin.user_create", "admin.user_edit", "admin.user_detail"},
    "admin.sessions": {"admin.session_create", "admin.session_edit"},
    "admin.topics": {"admin.topic_create", "admin.topic_edit", "admin.topic_detail"},
    "admin.projects": {"admin.project_detail"},
    "admin.assignments": {"admin.assignment_change"},
    "admin.deadlines": {"admin.milestone_create", "admin.milestone_edit"},
    "lecturer.dashboard": {"lecturer.my_topic_edit"},
    "lecturer.submissions": {"lecturer.submission_review"},
    "lecturer.topic_reviews": {"lecturer.topic_review"},
    "lecturer.projects": {"lecturer.project_detail"},
    "student.topics": {"student.topic_detail"},
    "student.propose_topic": {"student.proposal_edit"},
}


def navigation_for(role):
    """Return the sidebar items (with url and active flag) for a role."""
    items = []
    current = request.endpoint
    for label, endpoint, kwargs, icon in NAVIGATION.get(role, []):
        url = url_for(endpoint, **kwargs)
        endpoints = {endpoint} | RELATED_ENDPOINTS.get(endpoint, set())
        active = current in endpoints

        # Students/Lecturers share one endpoint: the role filter decides which
        # of the two items is highlighted.
        if endpoint == "admin.users" and kwargs.get("role"):
            list_role = request.args.get("role", "")
            if current == "admin.users":
                active = list_role == kwargs["role"]
            elif current in ("admin.user_edit", "admin.user_detail"):
                # The route records which role's page is being shown.
                active = g.get("nav_role") == kwargs["role"]
            elif current in ("admin.user_create",):
                active = request.args.get("role", "student") == kwargs["role"] \
                    or request.form.get("role") == kwargs["role"]
            else:
                active = False

        items.append(
            {"label": label, "url": url, "icon": icon, "active": active}
        )
    return items
