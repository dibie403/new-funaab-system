"""Database query helpers used by the routes.

Keeping SQL in one module makes the routes easier to read and keeps the
queries reusable across the administrator, lecturer and student areas.
"""

from werkzeug.security import generate_password_hash

from database import get_db, INTEGRITY_ERRORS


def _one(row):
    return dict(row) if row is not None else None


def _many(rows):
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def get_user_by_id(user_id):
    row = get_db().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    return _one(row)


def get_user_by_email(email):
    row = get_db().execute(
        "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)
    ).fetchone()
    return _one(row)


def get_user_by_matric(matric_no):
    row = get_db().execute(
        "SELECT * FROM users WHERE matric_no = ? COLLATE NOCASE", (matric_no,)
    ).fetchone()
    return _one(row)


def get_user_by_staff_no(staff_no):
    row = get_db().execute(
        "SELECT * FROM users WHERE staff_no = ? COLLATE NOCASE", (staff_no,)
    ).fetchone()
    return _one(row)


def create_user(full_name, email, password, role, matric_no=None,
                staff_no=None, department=None, level=None, phone=None,
                must_change_password=False):
    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO users
            (full_name, email, password_hash, role, matric_no,
             staff_no, department, level, phone, must_change_password)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            full_name,
            email,
            generate_password_hash(password),
            role,
            matric_no or None,
            staff_no or None,
            department or None,
            level or None,
            phone or None,
            1 if must_change_password else 0,
        ),
    )
    db.commit()
    return cursor.lastrowid


def update_user(user_id, full_name, email, department,
                matric_no=None, staff_no=None, level=None, phone=None):
    db = get_db()
    db.execute(
        """
        UPDATE users
        SET full_name = ?, email = ?, department = ?, matric_no = ?,
            staff_no = ?, level = ?, phone = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            full_name,
            email,
            department or None,
            matric_no or None,
            staff_no or None,
            level or None,
            phone or None,
            user_id,
        ),
    )
    db.commit()


def update_user_password(user_id, password, must_change_password=False):
    db = get_db()
    db.execute(
        """
        UPDATE users
        SET password_hash = ?, must_change_password = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            generate_password_hash(password),
            1 if must_change_password else 0,
            user_id,
        ),
    )
    db.commit()


def set_user_active(user_id, active):
    db = get_db()
    db.execute(
        "UPDATE users SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (1 if active else 0, user_id),
    )
    db.commit()


def list_users(role=None, search="", status="all"):
    sql = "SELECT * FROM users WHERE 1 = 1"
    params = []

    if role in ("admin", "student", "lecturer"):
        sql += " AND role = ?"
        params.append(role)

    if status == "active":
        sql += " AND is_active = 1"
    elif status == "inactive":
        sql += " AND is_active = 0"

    if search:
        sql += """
            AND (full_name LIKE ? OR email LIKE ?
                 OR IFNULL(matric_no, '') LIKE ? OR IFNULL(staff_no, '') LIKE ?)
        """
        like = f"%{search}%"
        params.extend([like, like, like, like])

    sql += """
        ORDER BY CASE role
                    WHEN 'admin' THEN 0
                    WHEN 'lecturer' THEN 1
                    ELSE 2
                 END,
                 full_name ASC
    """
    return _many(get_db().execute(sql, params).fetchall())


def count_users(role=None, only_active=False):
    sql = "SELECT COUNT(*) AS total FROM users WHERE 1 = 1"
    params = []

    if role:
        sql += " AND role = ?"
        params.append(role)
    if only_active:
        sql += " AND is_active = 1"

    row = get_db().execute(sql, params).fetchone()
    return row["total"] if row else 0


def recent_accounts(limit=6):
    rows = get_db().execute(
        """
        SELECT * FROM users
        WHERE role IN ('student', 'lecturer')
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return _many(rows)


# ---------------------------------------------------------------------------
# Academic sessions
# ---------------------------------------------------------------------------
def list_sessions():
    rows = get_db().execute(
        """
        SELECT * FROM academic_sessions
        ORDER BY is_current DESC, start_date DESC, id DESC
        """
    ).fetchall()
    return _many(rows)


def get_session(session_id):
    row = get_db().execute(
        "SELECT * FROM academic_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return _one(row)


def get_session_by_name(name):
    row = get_db().execute(
        "SELECT * FROM academic_sessions WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    return _one(row)


def get_current_session():
    row = get_db().execute(
        "SELECT * FROM academic_sessions WHERE is_current = 1 LIMIT 1"
    ).fetchone()
    return _one(row)


def create_session(name, start_date, end_date, is_current=False):
    db = get_db()
    if is_current:
        db.execute("UPDATE academic_sessions SET is_current = 0")
    cursor = db.execute(
        """
        INSERT INTO academic_sessions (name, start_date, end_date, is_current)
        VALUES (?, ?, ?, ?)
        """,
        (name, start_date, end_date, 1 if is_current else 0),
    )
    db.commit()
    return cursor.lastrowid


def update_session(session_id, name, start_date, end_date, is_current=False):
    db = get_db()
    if is_current:
        db.execute(
            "UPDATE academic_sessions SET is_current = 0 WHERE id != ?",
            (session_id,),
        )
    db.execute(
        """
        UPDATE academic_sessions
        SET name = ?, start_date = ?, end_date = ?, is_current = ?
        WHERE id = ?
        """,
        (name, start_date, end_date, 1 if is_current else 0, session_id),
    )
    db.commit()


def set_current_session(session_id):
    db = get_db()
    db.execute("UPDATE academic_sessions SET is_current = 0")
    db.execute(
        "UPDATE academic_sessions SET is_current = 1 WHERE id = ?", (session_id,)
    )
    db.commit()


# ---------------------------------------------------------------------------
# Dashboard data
# ---------------------------------------------------------------------------
def admin_dashboard_stats():
    db = get_db()

    def scalar(sql, params=()):
        row = db.execute(sql, params).fetchone()
        return row[0] if row else 0

    return {
        "students": scalar("SELECT COUNT(*) FROM users WHERE role = 'student'"),
        "lecturers": scalar("SELECT COUNT(*) FROM users WHERE role = 'lecturer'"),
        "projects": scalar("SELECT COUNT(*) FROM projects"),
        "active_projects": scalar(
            "SELECT COUNT(*) FROM projects WHERE status = 'active'"
        ),
        "pending_topics": scalar(
            "SELECT COUNT(*) FROM project_topics "
            "WHERE status = 'pending' AND proposed_by IS NOT NULL "
            "AND is_archived = 0"
        ),
        "pending_submissions": scalar(
            "SELECT COUNT(*) FROM submissions "
            "WHERE status IN ('submitted', 'under_review')"
        ),
        "published_topics": scalar(
            "SELECT COUNT(*) FROM project_topics "
            "WHERE status = 'published' AND is_archived = 0 "
            "AND lecturer_id IS NULL"
        ),
        "inactive_accounts": scalar(
            """
            SELECT COUNT(*) FROM users
            WHERE role IN ('student', 'lecturer') AND is_active = 0
            """
        ),
        "unassigned_projects": scalar(
            "SELECT COUNT(*) FROM projects WHERE lecturer_id IS NULL"
        ),
    }


def pending_topics(limit=5):
    rows = get_db().execute(
        """
        SELECT t.*, u.full_name AS proposer_name
        FROM project_topics t
        LEFT JOIN users u ON u.id = t.proposed_by
        WHERE t.status = 'pending' AND t.proposed_by IS NOT NULL
          AND t.is_archived = 0
        ORDER BY t.created_at DESC, t.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return _many(rows)


def pending_submissions(limit=5):
    rows = get_db().execute(
        """
        SELECT sub.*, s.full_name AS student_name, p.title AS project_title
        FROM submissions sub
        JOIN users s ON s.id = sub.student_id
        JOIN projects p ON p.id = sub.project_id
        WHERE sub.status IN ('submitted', 'under_review')
        ORDER BY sub.submitted_at DESC, sub.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return _many(rows)


def get_lecturer_projects(lecturer_id):
    rows = get_db().execute(
        """
        SELECT p.*, s.full_name AS student_name, s.matric_no
        FROM projects p
        JOIN users s ON s.id = p.student_id
        WHERE p.lecturer_id = ?
           OR EXISTS (
                SELECT 1 FROM lecturer_assignments la
                WHERE la.project_id = p.id
                  AND la.lecturer_id = ?
                  AND la.is_active = 1
           )
        ORDER BY p.created_at DESC
        """,
        (lecturer_id, lecturer_id),
    ).fetchall()
    return _many(rows)


def lecturer_dashboard_stats(lecturer_id):
    db = get_db()

    def scalar(sql, params=()):
        row = db.execute(sql, params).fetchone()
        return row[0] if row else 0

    return {
        "assigned_students": scalar(
            """
            SELECT COUNT(DISTINCT p.student_id)
            FROM projects p
            WHERE p.lecturer_id = ?
               OR EXISTS (
                    SELECT 1 FROM lecturer_assignments la
                    WHERE la.project_id = p.id
                      AND la.lecturer_id = ?
                      AND la.is_active = 1
               )
            """,
            (lecturer_id, lecturer_id),
        ),
        "assigned_projects": scalar(
            """
            SELECT COUNT(DISTINCT p.id)
            FROM projects p
            WHERE p.lecturer_id = ?
               OR EXISTS (
                    SELECT 1 FROM lecturer_assignments la
                    WHERE la.project_id = p.id
                      AND la.lecturer_id = ?
                      AND la.is_active = 1
               )
            """,
            (lecturer_id, lecturer_id),
        ),
        "pending_reviews": scalar(
            """
            SELECT COUNT(*)
            FROM submissions sub
            JOIN projects p ON p.id = sub.project_id
            WHERE sub.status IN ('submitted', 'under_review')
              AND (p.lecturer_id = ? OR EXISTS (
                    SELECT 1 FROM lecturer_assignments la
                    WHERE la.project_id = p.id
                      AND la.lecturer_id = ?
                      AND la.is_active = 1
              ))
            """,
            (lecturer_id, lecturer_id),
        ),
    }


def upcoming_milestones_for_lecturer(lecturer_id, limit=5):
    rows = get_db().execute(
        """
        SELECT m.*, p.title AS project_title, s.full_name AS student_name
        FROM milestones m
        JOIN projects p ON p.id = m.project_id
        JOIN users s ON s.id = p.student_id
        WHERE m.status = 'pending'
          AND date(m.due_date) >= date('now')
          AND (p.lecturer_id = ? OR EXISTS (
                SELECT 1 FROM lecturer_assignments la
                WHERE la.project_id = p.id
                  AND la.lecturer_id = ?
                  AND la.is_active = 1
          ))
        ORDER BY date(m.due_date) ASC
        LIMIT ?
        """,
        (lecturer_id, lecturer_id, limit),
    ).fetchall()
    return _many(rows)


def get_student_project(student_id):
    row = get_db().execute(
        """
        SELECT p.*, l.full_name AS lecturer_name, l.email AS lecturer_email,
               l.department AS lecturer_department,
               ses.name AS session_name
        FROM projects p
        LEFT JOIN users l ON l.id = p.lecturer_id
        LEFT JOIN academic_sessions ses ON ses.id = p.session_id
        WHERE p.student_id = ?
        """,
        (student_id,),
    ).fetchone()
    return _one(row)


def get_project_milestones(project_id):
    rows = get_db().execute(
        """
        SELECT * FROM milestones
        WHERE project_id = ?
        ORDER BY date(due_date) ASC, id ASC
        """,
        (project_id,),
    ).fetchall()
    return _many(rows)


def get_student_feedback(student_id, limit=5):
    rows = get_db().execute(
        """
        SELECT f.*, l.full_name AS lecturer_name, p.title AS project_title
        FROM feedback f
        JOIN users l ON l.id = f.lecturer_id
        JOIN projects p ON p.id = f.project_id
        WHERE f.student_id = ?
        ORDER BY f.created_at DESC, f.id DESC
        LIMIT ?
        """,
        (student_id, limit),
    ).fetchall()
    return _many(rows)


def get_student_submission_summary(student_id):
    row = get_db().execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN status = 'approved' THEN 1 ELSE 0 END) AS approved,
               SUM(CASE WHEN status = 'revision_requested' THEN 1 ELSE 0 END)
                   AS needs_revision
        FROM submissions
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()
    return {
        "total": row["total"] or 0,
        "approved": row["approved"] or 0,
        "needs_revision": row["needs_revision"] or 0,
    }


# ---------------------------------------------------------------------------
# Lecturer dashboard extras
# ---------------------------------------------------------------------------
_LECTURER_OWNS_PROJECT = """
    (p.lecturer_id = :lid OR EXISTS (
        SELECT 1 FROM lecturer_assignments la
        WHERE la.project_id = p.id AND la.lecturer_id = :lid
          AND la.is_active = 1))
"""


def lecturer_pending_topics(lecturer_id, limit=None):
    """Pending topics proposed by students this lecturer supervises."""
    sql = f"""
        SELECT DISTINCT t.*, s.full_name AS proposer_name, s.matric_no
        FROM project_topics t
        JOIN users s ON s.id = t.proposed_by
        JOIN projects p ON p.student_id = t.proposed_by
        WHERE t.status = 'pending' AND t.is_archived = 0
          AND {_LECTURER_OWNS_PROJECT}
        ORDER BY t.created_at DESC, t.id DESC
    """
    params = {"lid": lecturer_id}
    if limit:
        sql += " LIMIT :limit"
        params["limit"] = limit
    return _many(get_db().execute(sql, params).fetchall())


def lecturer_pending_submissions(lecturer_id, limit=5):
    rows = get_db().execute(
        f"""
        SELECT sub.*, s.full_name AS student_name, p.title AS project_title
        FROM submissions sub
        JOIN projects p ON p.id = sub.project_id
        JOIN users s ON s.id = sub.student_id
        WHERE sub.status IN ('submitted', 'under_review') AND {_LECTURER_OWNS_PROJECT}
        ORDER BY sub.submitted_at ASC, sub.id ASC
        LIMIT :limit
        """,
        {"lid": lecturer_id, "limit": limit},
    ).fetchall()
    return _many(rows)


def lecturer_upcoming_deadline_count(lecturer_id):
    row = get_db().execute(
        f"""
        SELECT COUNT(*) FROM milestones m
        JOIN projects p ON p.id = m.project_id
        WHERE m.status = 'pending'
          AND date(m.due_date) >= date('now')
          AND {_LECTURER_OWNS_PROJECT}
        """,
        {"lid": lecturer_id},
    ).fetchone()
    return row[0] if row else 0


# ---------------------------------------------------------------------------
# Student dashboard extras
# ---------------------------------------------------------------------------
def get_student_latest_topic(student_id):
    """The student's most recent proposed topic, if any."""
    row = get_db().execute(
        """
        SELECT * FROM project_topics
        WHERE proposed_by = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (student_id,),
    ).fetchone()
    return _one(row)


def get_student_topic(topic_id):
    if topic_id is None:
        return None
    row = get_db().execute(
        "SELECT * FROM project_topics WHERE id = ?", (topic_id,)
    ).fetchone()
    return _one(row)


def get_student_latest_submission(student_id):
    row = get_db().execute(
        """
        SELECT * FROM submissions
        WHERE student_id = ?
        ORDER BY submitted_at DESC, id DESC
        LIMIT 1
        """,
        (student_id,),
    ).fetchone()
    return _one(row)


def upcoming_milestones_for_student(project_id, limit=5):
    rows = get_db().execute(
        """
        SELECT * FROM milestones
        WHERE project_id = ?
          AND status = 'pending'
          AND date(due_date) >= date('now')
        ORDER BY date(due_date) ASC, id ASC
        LIMIT ?
        """,
        (project_id, limit),
    ).fetchall()
    return _many(rows)


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def count_unread_notifications(user_id):
    row = get_db().execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
        (user_id,),
    ).fetchone()
    return row[0] if row else 0


def count_rows(table):
    """Row count for a known table (names are fixed in code, never user input)."""
    allowed = {
        "project_topics", "projects", "lecturer_assignments", "milestones",
        "submissions", "feedback", "notifications",
    }
    if table not in allowed:
        raise ValueError("Unknown table")
    return get_db().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def status_counts(table, where="", params=()):
    """Counts grouped by status for a known table, e.g. {'pending': 2}."""
    allowed = {"project_topics", "projects", "submissions"}
    if table not in allowed:
        raise ValueError("Unknown table")
    rows = get_db().execute(
        f"SELECT status, COUNT(*) AS total FROM {table} {where} GROUP BY status",
        params,
    ).fetchall()
    return {row["status"]: row["total"] for row in rows}


def count_student_rows(table, student_id):
    allowed = {"submissions", "feedback"}
    if table not in allowed:
        raise ValueError("Unknown table")
    return get_db().execute(
        f"SELECT COUNT(*) FROM {table} WHERE student_id = ?", (student_id,)
    ).fetchone()[0]


def count_lecturer_feedback(lecturer_id):
    return get_db().execute(
        "SELECT COUNT(*) FROM feedback WHERE lecturer_id = ?", (lecturer_id,)
    ).fetchone()[0]


# ===========================================================================
# Stage 4: administrator management
# ===========================================================================
from datetime import date as _date


def today_iso():
    return _date.today().isoformat()


def like_pattern(term):
    """Escape LIKE wildcards so a search for '%' or '_' matches literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _scalar(sql, params=()):
    row = get_db().execute(sql, params).fetchone()
    return row[0] if row else 0


# ---------------------------------------------------------------------------
# Students and lecturers
# ---------------------------------------------------------------------------
def _user_search_clause(search, status, alias="u"):
    """Return (sql, params) using the named parameter :q."""
    sql, params = "", {}
    if status == "active":
        sql += f" AND {alias}.is_active = 1"
    elif status == "inactive":
        sql += f" AND {alias}.is_active = 0"
    if search:
        sql += f"""
            AND ({alias}.full_name LIKE :q ESCAPE '\\'
                 OR {alias}.email LIKE :q ESCAPE '\\'
                 OR IFNULL({alias}.matric_no, '') LIKE :q ESCAPE '\\'
                 OR IFNULL({alias}.staff_no, '') LIKE :q ESCAPE '\\'
                 OR IFNULL({alias}.department, '') LIKE :q ESCAPE '\\')
        """
        params["q"] = like_pattern(search)
    return sql, params


def list_students_with_projects(search="", status="all"):
    clause, params = _user_search_clause(search, status)
    rows = get_db().execute(
        f"""
        SELECT u.*, p.id AS project_id, p.title AS project_title,
               p.status AS project_status, p.lecturer_id AS supervisor_id,
               l.full_name AS supervisor_name,
               l.is_active AS supervisor_active,
               ses.name AS session_name
        FROM users u
        LEFT JOIN projects p ON p.student_id = u.id
        LEFT JOIN users l ON l.id = p.lecturer_id
        LEFT JOIN academic_sessions ses ON ses.id = p.session_id
        WHERE u.role = 'student' {{clause}}
        ORDER BY u.full_name COLLATE NOCASE ASC
        """.replace("{clause}", clause),
        params,
    ).fetchall()
    return _many(rows)


_WORKLOAD_COLUMNS = """
    (SELECT COUNT(*) FROM projects p WHERE p.lecturer_id = u.id)
        AS student_count,
    (SELECT COUNT(*) FROM projects p
        WHERE p.lecturer_id = u.id AND p.status = 'active') AS active_count,
    (SELECT COUNT(*) FROM projects p
        WHERE p.lecturer_id = u.id AND p.status = 'completed')
        AS completed_count,
    (SELECT COUNT(*) FROM milestones m JOIN projects p ON p.id = m.project_id
        WHERE p.lecturer_id = u.id AND m.status = 'pending'
          AND m.due_date < :today) AS overdue_count,
    (SELECT COUNT(*) FROM submissions sub
        JOIN projects p ON p.id = sub.project_id
        WHERE p.lecturer_id = u.id AND sub.status IN ('submitted', 'under_review'))
        AS pending_reviews
"""


def list_lecturers_with_workload(search="", status="all"):
    clause, params = _user_search_clause(search, status)
    params["today"] = today_iso()
    sql = (
        "SELECT u.*, " + _WORKLOAD_COLUMNS + " FROM users u "
        "WHERE u.role = 'lecturer' " + clause +
        " ORDER BY u.full_name COLLATE NOCASE ASC"
    )
    return _many(get_db().execute(sql, params).fetchall())


def get_lecturer_workload(lecturer_id):
    row = get_db().execute(
        f"SELECT u.id, {_WORKLOAD_COLUMNS} FROM users u WHERE u.id = :id",
        {"id": lecturer_id, "today": today_iso()},
    ).fetchone()
    return _one(row)


def list_active_lecturers():
    return _many(get_db().execute(
        """
        SELECT * FROM users
        WHERE role = 'lecturer' AND is_active = 1
        ORDER BY full_name COLLATE NOCASE
        """
    ).fetchall())


def list_active_students():
    return _many(get_db().execute(
        """
        SELECT u.*, p.id AS project_id, p.title AS project_title,
               p.lecturer_id AS supervisor_id
        FROM users u LEFT JOIN projects p ON p.student_id = u.id
        WHERE u.role = 'student' AND u.is_active = 1
        ORDER BY u.full_name COLLATE NOCASE
        """
    ).fetchall())


def lecturer_supervised_projects(lecturer_id):
    """Every project a lecturer currently supervises, with progress."""
    return list_projects(lecturer_id=str(lecturer_id), order="student")


# ---------------------------------------------------------------------------
# Academic sessions
# ---------------------------------------------------------------------------
def list_sessions_with_counts(view="all"):
    today = today_iso()
    where = ""
    if view == "current":
        where = "WHERE s.is_current = 1"
    elif view == "previous":
        where = ("WHERE s.is_current = 0 AND "
                 "(s.is_closed = 1 OR s.end_date < :today)")
    rows = get_db().execute(
        f"""
        SELECT s.*,
               (SELECT COUNT(*) FROM projects p WHERE p.session_id = s.id)
                   AS project_count,
               (SELECT COUNT(*) FROM project_topics t
                    WHERE t.session_id = s.id
                        AND t.lecturer_id IS NULL) AS topic_count
        FROM academic_sessions s
        {where}
        ORDER BY s.is_current DESC, s.start_date DESC, s.id DESC
        """,
        {"today": today},
    ).fetchall()
    return _many(rows)


def session_status(session, today=None):
    """Human label used across the interface."""
    today = today or today_iso()
    if session["is_closed"]:
        return "closed"
    if session["is_current"]:
        return "current"
    if session["end_date"] < today:
        return "ended"
    if session["start_date"] > today:
        return "upcoming"
    return "inactive"


def activate_session(session_id):
    """Make one session current. Returns the previous current session."""
    db = get_db()
    previous = get_current_session()
    db.execute("UPDATE academic_sessions SET is_current = 0 WHERE is_current = 1")
    db.execute(
        "UPDATE academic_sessions SET is_current = 1, is_closed = 0 WHERE id = ?",
        (session_id,),
    )
    db.commit()
    return previous if previous and previous["id"] != session_id else None


def close_session(session_id):
    db = get_db()
    db.execute(
        "UPDATE academic_sessions SET is_closed = 1, is_current = 0 WHERE id = ?",
        (session_id,),
    )
    db.commit()


def reopen_session(session_id):
    db = get_db()
    db.execute(
        "UPDATE academic_sessions SET is_closed = 0 WHERE id = ?", (session_id,)
    )
    db.commit()


# ---------------------------------------------------------------------------
# Project topics
# ---------------------------------------------------------------------------
def topic_display_status(topic):
    """Admin-authored topics that are not yet published are drafts."""
    if topic.get("withdrawn_at"):
        return "withdrawn"
    if topic["proposed_by"] is None and topic["status"] == "pending":
        return "draft"
    return topic["status"]


def _decorate_topic(topic):
    topic["display_status"] = topic_display_status(topic)
    topic["is_student_proposal"] = topic["proposed_by"] is not None
    return topic


def list_topics(session_id=None, status="", source="", archived="active",
                search=""):
    sql = """
        SELECT t.*, ses.name AS session_name, ses.is_closed AS session_closed,
               pu.full_name AS proposer_name, pu.matric_no AS proposer_matric,
               ru.full_name AS reviewer_name,
               (SELECT COUNT(*) FROM projects p WHERE p.topic_id = t.id)
                   AS project_count
        FROM project_topics t
        LEFT JOIN academic_sessions ses ON ses.id = t.session_id
        LEFT JOIN users pu ON pu.id = t.proposed_by
        LEFT JOIN users ru ON ru.id = t.reviewed_by
        WHERE t.lecturer_id IS NULL
    """
    params = []
    if session_id:
        sql += " AND t.session_id = ?"
        params.append(session_id)
    if status == "draft":
        sql += " AND t.proposed_by IS NULL AND t.status = 'pending'"
    elif status == "pending":
        sql += " AND t.proposed_by IS NOT NULL AND t.status = 'pending'"
    elif status == "withdrawn":
        sql += " AND t.withdrawn_at IS NOT NULL"
    elif status in ("published", "approved", "rejected", "revision_requested"):
        sql += " AND t.status = ?"
        params.append(status)
        if status == "rejected":
            sql += " AND t.withdrawn_at IS NULL"
    if source == "admin":
        sql += " AND t.proposed_by IS NULL"
    elif source == "student":
        sql += " AND t.proposed_by IS NOT NULL"
    if archived == "active":
        sql += " AND t.is_archived = 0"
    elif archived == "archived":
        sql += " AND t.is_archived = 1"
    if search:
        like = like_pattern(search)
        sql += """ AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\'
                        OR IFNULL(pu.full_name, '') LIKE ? ESCAPE '\\'
                        OR IFNULL(pu.matric_no, '') LIKE ? ESCAPE '\\')"""
        params.extend([like] * 4)
    sql += " ORDER BY t.created_at DESC, t.id DESC"
    return [_decorate_topic(t) for t in _many(get_db().execute(sql, params).fetchall())]


def get_topic(topic_id, include_lecturer=False):
    """One topic. Lecturer-proposed topics are private to the lecturer and
    their students, so they are hidden unless ``include_lecturer`` is set."""
    row = get_db().execute(
        f"""
        SELECT t.*, ses.name AS session_name, ses.is_closed AS session_closed,
               pu.full_name AS proposer_name, pu.matric_no AS proposer_matric,
               ru.full_name AS reviewer_name
        FROM project_topics t
        LEFT JOIN academic_sessions ses ON ses.id = t.session_id
        LEFT JOIN users pu ON pu.id = t.proposed_by
        LEFT JOIN users ru ON ru.id = t.reviewed_by
        WHERE t.id = ?
        {"" if include_lecturer else "AND t.lecturer_id IS NULL"}
        """,
        (topic_id,),
    ).fetchone()
    return _decorate_topic(_one(row)) if row else None


def find_duplicate_topic(title, session_id, exclude_id=None):
    row = get_db().execute(
        """
        SELECT id FROM project_topics
        WHERE title = ? COLLATE NOCASE AND session_id IS ?
          AND is_archived = 0 AND id != ? AND lecturer_id IS NULL
        """,
        (title, session_id, exclude_id or 0),
    ).fetchone()
    return _one(row)


def create_topic(title, description, session_id, publish=False):
    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO project_topics (title, description, session_id, status)
        VALUES (?, ?, ?, ?)
        """,
        (title, description, session_id, "published" if publish else "pending"),
    )
    db.commit()
    return cursor.lastrowid


def update_topic(topic_id, title, description, session_id):
    db = get_db()
    db.execute(
        """
        UPDATE project_topics SET title = ?, description = ?, session_id = ?
        WHERE id = ?
        """,
        (title, description, session_id, topic_id),
    )
    db.commit()


def publish_topic(topic_id, admin_id):
    db = get_db()
    db.execute(
        """
        UPDATE project_topics
        SET status = 'published', reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (admin_id, topic_id),
    )
    db.commit()


def set_topic_archived(topic_id, archived):
    db = get_db()
    db.execute(
        "UPDATE project_topics SET is_archived = ? WHERE id = ?",
        (1 if archived else 0, topic_id),
    )
    db.commit()


def count_available_topics():
    """Published topics that students can choose (not archived)."""
    return _scalar(
        "SELECT COUNT(*) FROM project_topics t "
        "JOIN academic_sessions s ON s.id = t.session_id "
        "WHERE t.status = 'published' AND t.is_archived = 0 "
        "AND t.proposed_by IS NULL AND t.lecturer_id IS NULL "
        "AND s.is_closed = 0"
    )


def topic_summary():
    db = get_db()
    return {
        "drafts": _scalar("SELECT COUNT(*) FROM project_topics WHERE proposed_by IS NULL AND status = 'pending' AND is_archived = 0 AND lecturer_id IS NULL"),
        "published": count_available_topics(),
        "proposals_pending": _scalar("SELECT COUNT(*) FROM project_topics WHERE proposed_by IS NOT NULL AND status = 'pending' AND is_archived = 0 AND lecturer_id IS NULL"),
        "approved": _scalar("SELECT COUNT(*) FROM project_topics WHERE status = 'approved' AND is_archived = 0 AND lecturer_id IS NULL"),
        "rejected": _scalar("SELECT COUNT(*) FROM project_topics WHERE status IN ('rejected', 'revision_requested') AND withdrawn_at IS NULL AND is_archived = 0 AND lecturer_id IS NULL"),
        "archived": _scalar("SELECT COUNT(*) FROM project_topics WHERE is_archived = 1 AND lecturer_id IS NULL"),
    }


# ---------------------------------------------------------------------------
# Projects and monitoring
# ---------------------------------------------------------------------------
_PROJECT_SELECT = """
    SELECT p.*, s.full_name AS student_name, s.matric_no, s.email AS student_email,
           s.is_active AS student_active,
           l.full_name AS lecturer_name, l.is_active AS lecturer_active,
           ses.name AS session_name,
           t.title AS topic_title,
           COALESCE(t.status,
                    (SELECT CASE WHEN pt.withdrawn_at IS NOT NULL
                                 THEN 'withdrawn' ELSE pt.status END
                     FROM project_topics pt
                     WHERE pt.proposed_by = p.student_id
                     ORDER BY pt.created_at DESC, pt.id DESC LIMIT 1))
               AS topic_status,
           (SELECT COUNT(*) FROM milestones m WHERE m.project_id = p.id)
               AS milestone_total,
           (SELECT COUNT(*) FROM milestones m
                WHERE m.project_id = p.id AND m.status = 'completed')
               AS milestone_done,
           (SELECT COUNT(*) FROM milestones m
                WHERE m.project_id = p.id AND m.status = 'pending'
                  AND m.due_date < :today) AS milestone_overdue,
           (SELECT COUNT(*) FROM submissions sub WHERE sub.project_id = p.id)
               AS submission_count,
           (SELECT COUNT(*) FROM submissions sub
                WHERE sub.project_id = p.id
                  AND sub.status IN ('submitted', 'under_review'))
               AS pending_documents,
           (SELECT pt.id FROM project_topics pt
                WHERE pt.proposed_by = p.student_id AND pt.status = 'pending'
                  AND pt.withdrawn_at IS NULL AND pt.is_archived = 0
                ORDER BY pt.id DESC LIMIT 1) AS pending_topic_id,
           (SELECT sub.status FROM submissions sub WHERE sub.project_id = p.id
                ORDER BY sub.submitted_at DESC, sub.id DESC LIMIT 1)
               AS submission_status
    FROM projects p
    JOIN users s ON s.id = p.student_id
    LEFT JOIN users l ON l.id = p.lecturer_id
    LEFT JOIN academic_sessions ses ON ses.id = p.session_id
    LEFT JOIN project_topics t ON t.id = p.topic_id
"""


def _decorate_project(project):
    total = project["milestone_total"]
    project["progress"] = (
        round(project["milestone_done"] * 100 / total) if total else 0
    )
    return project


def list_projects(session_id="", student="", lecturer_id="", status="",
                  topic_status="", submission_status="", order="recent"):
    sql = _PROJECT_SELECT + " WHERE 1 = 1"
    params = {"today": today_iso()}
    if session_id:
        sql += " AND p.session_id = :session_id"
        params["session_id"] = session_id
    if student:
        sql += """ AND (s.full_name LIKE :student ESCAPE '\\'
                        OR IFNULL(s.matric_no, '') LIKE :student ESCAPE '\\'
                        OR s.email LIKE :student ESCAPE '\\'
                        OR p.title LIKE :student ESCAPE '\\')"""
        params["student"] = like_pattern(student)
    if lecturer_id == "none":
        sql += " AND p.lecturer_id IS NULL"
    elif lecturer_id:
        sql += " AND p.lecturer_id = :lecturer_id"
        params["lecturer_id"] = lecturer_id
    if status in ("pending", "active", "completed"):
        sql += " AND p.status = :status"
        params["status"] = status
    if topic_status == "none":
        sql += " AND topic_status IS NULL"
    elif topic_status:
        sql += " AND topic_status = :topic_status"
        params["topic_status"] = topic_status
    if submission_status == "none":
        sql += " AND submission_status IS NULL"
    elif submission_status:
        sql += " AND submission_status = :submission_status"
        params["submission_status"] = submission_status
    sql += (" ORDER BY s.full_name COLLATE NOCASE ASC"
            if order == "student" else
            " ORDER BY p.created_at DESC, p.id DESC")
    return [_decorate_project(p)
            for p in _many(get_db().execute(sql, params).fetchall())]


def get_project(project_id):
    row = get_db().execute(
        _PROJECT_SELECT + " WHERE p.id = :id",
        {"id": project_id, "today": today_iso()},
    ).fetchone()
    return _decorate_project(_one(row)) if row else None


def get_project_for_student(student_id):
    row = get_db().execute(
        "SELECT id FROM projects WHERE student_id = ?", (student_id,)
    ).fetchone()
    return get_project(row["id"]) if row else None


def update_project_status(project_id, status):
    db = get_db()
    db.execute(
        "UPDATE projects SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (status, project_id),
    )
    db.commit()


def get_project_submissions(project_id):
    return _many(get_db().execute(
        """
        SELECT * FROM submissions WHERE project_id = ?
        ORDER BY submitted_at DESC, id DESC
        """,
        (project_id,),
    ).fetchall())


def project_status_summary():
    counts = status_counts("projects")
    return {
        "total": sum(counts.values()),
        "pending": counts.get("pending", 0),
        "active": counts.get("active", 0),
        "completed": counts.get("completed", 0),
        "unassigned": _scalar("SELECT COUNT(*) FROM projects WHERE lecturer_id IS NULL"),
    }


# ---------------------------------------------------------------------------
# Supervisor assignments
# ---------------------------------------------------------------------------
def assignment_history(project_id):
    return _many(get_db().execute(
        """
        SELECT la.*, l.full_name AS lecturer_name, a.full_name AS admin_name
        FROM lecturer_assignments la
        JOIN users l ON l.id = la.lecturer_id
        LEFT JOIN users a ON a.id = la.assigned_by
        WHERE la.project_id = ?
        ORDER BY la.assigned_at DESC, la.id DESC
        """,
        (project_id,),
    ).fetchall())


def create_project_for_student(student_id, title, session_id):
    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO projects (title, student_id, session_id, status)
        VALUES (?, ?, ?, 'pending')
        """,
        (title, student_id, session_id),
    )
    db.commit()
    return cursor.lastrowid


def set_project_supervisor(project_id, lecturer_id, admin_id):
    """Atomically record a new supervisor and retire the previous one."""
    db = get_db()
    try:
        project_row = db.execute(
            "SELECT student_id, lecturer_id, title FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()
        db.execute(
            "UPDATE lecturer_assignments SET is_active = 0 "
            "WHERE project_id = ? AND is_active = 1",
            (project_id,),
        )
        db.execute(
            """
            INSERT INTO lecturer_assignments
                (project_id, lecturer_id, assigned_by, is_active)
            VALUES (?, ?, ?, 1)
            """,
            (project_id, lecturer_id, admin_id),
        )
        db.execute(
            """
            UPDATE projects SET lecturer_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (lecturer_id, project_id),
        )
        _notify_assignment(db, project_row, lecturer_id)
        db.commit()
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Milestones and deadlines
# ---------------------------------------------------------------------------
def list_milestones(status="", session_id="", search="", project_id=""):
    sql = """
        SELECT m.*, p.title AS project_title, p.session_id,
               ses.name AS session_name,
               s.full_name AS student_name, s.matric_no,
               l.full_name AS lecturer_name,
               CASE WHEN m.status = 'pending' AND m.due_date < :today
                    THEN 1 ELSE 0 END AS is_overdue,
               CAST(julianday(:today) - julianday(m.due_date) AS INTEGER)
                   AS days_late
        FROM milestones m
        JOIN projects p ON p.id = m.project_id
        JOIN users s ON s.id = p.student_id
        LEFT JOIN users l ON l.id = p.lecturer_id
        LEFT JOIN academic_sessions ses ON ses.id = p.session_id
        WHERE 1 = 1
    """
    params = {"today": today_iso()}
    if status == "overdue":
        sql += " AND m.status = 'pending' AND m.due_date < :today"
    elif status == "upcoming":
        sql += " AND m.status = 'pending' AND m.due_date >= :today"
    elif status in ("pending", "completed"):
        sql += " AND m.status = :status"
        params["status"] = status
    if session_id:
        sql += " AND p.session_id = :session_id"
        params["session_id"] = session_id
    if project_id:
        sql += " AND m.project_id = :project_id"
        params["project_id"] = project_id
    if search:
        sql += """ AND (m.title LIKE :q ESCAPE '\\' OR s.full_name LIKE :q ESCAPE '\\'
                        OR IFNULL(s.matric_no, '') LIKE :q ESCAPE '\\'
                        OR p.title LIKE :q ESCAPE '\\')"""
        params["q"] = like_pattern(search)
    sql += " ORDER BY m.due_date ASC, m.id ASC"
    return _many(get_db().execute(sql, params).fetchall())


def get_milestone(milestone_id):
    row = get_db().execute(
        """
        SELECT m.*, p.title AS project_title, p.session_id,
               s.full_name AS student_name, s.matric_no
        FROM milestones m
        JOIN projects p ON p.id = m.project_id
        JOIN users s ON s.id = p.student_id
        WHERE m.id = ?
        """,
        (milestone_id,),
    ).fetchone()
    return _one(row)


def milestone_exists(project_id, title, exclude_id=None):
    row = get_db().execute(
        """
        SELECT id FROM milestones
        WHERE project_id = ? AND title = ? COLLATE NOCASE AND id != ?
        """,
        (project_id, title, exclude_id or 0),
    ).fetchone()
    return row is not None


def create_milestone(project_id, title, description, due_date):
    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO milestones (project_id, title, description, due_date)
        VALUES (?, ?, ?, ?)
        """,
        (project_id, title, description or None, due_date),
    )
    db.commit()
    return cursor.lastrowid


def create_milestones_for_session(session_id, title, description, due_date):
    """One milestone per open project in a session; skips duplicates.

    Returns (created, skipped).
    """
    projects = _many(get_db().execute(
        "SELECT id FROM projects WHERE session_id = ? AND status != 'completed'",
        (session_id,),
    ).fetchall())
    created = skipped = 0
    for project in projects:
        if milestone_exists(project["id"], title):
            skipped += 1
            continue
        create_milestone(project["id"], title, description, due_date)
        created += 1
    return created, skipped


def update_milestone(milestone_id, title, description, due_date, status):
    db = get_db()
    db.execute(
        """
        UPDATE milestones
        SET title = ?, description = ?, due_date = ?, status = ?
        WHERE id = ?
        """,
        (title, description or None, due_date, status, milestone_id),
    )
    db.commit()


def milestone_summary():
    today = today_iso()
    return {
        "total": _scalar("SELECT COUNT(*) FROM milestones"),
        "pending": _scalar("SELECT COUNT(*) FROM milestones WHERE status = 'pending'"),
        "completed": _scalar("SELECT COUNT(*) FROM milestones WHERE status = 'completed'"),
        "overdue": _scalar(
            "SELECT COUNT(*) FROM milestones WHERE status = 'pending' AND due_date < ?",
            (today,),
        ),
    }


# ===========================================================================
# Stage 5: student project workflow
# ===========================================================================
from datetime import timedelta as _timedelta

DEADLINE_WINDOW_DAYS = 7

# Student-facing topic status vocabulary.
TOPIC_STATUS_LABELS = {
    "pending": "Pending Review",
    "approved": "Approved",
    "rejected": "Rejected",
    "revision_requested": "Revision Requested",
}
ACTIVE_PROPOSAL_STATUSES = ("pending", "revision_requested", "approved")


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def _insert_notification(db, user_id, title, message, link, category):
    db.execute(
        """
        INSERT INTO notifications (user_id, title, message, link, category)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, title, message, link, category),
    )


def create_notification(user_id, title, message, link=None, category="general"):
    db = get_db()
    _insert_notification(db, user_id, title, message, link, category)
    db.commit()


def _notify_assignment(db, project_row, lecturer_id):
    """Tell the student and lecturers about a supervisor assignment."""
    if project_row is None:
        return
    lecturer = db.execute(
        "SELECT full_name FROM users WHERE id = ?", (lecturer_id,)
    ).fetchone()
    student = db.execute(
        "SELECT full_name FROM users WHERE id = ?", (project_row["student_id"],)
    ).fetchone()
    previous = project_row["lecturer_id"]
    name = lecturer["full_name"] if lecturer else "a lecturer"
    if previous and previous != lecturer_id:
        text = f"Your supervisor has been changed to {name}."
    else:
        text = f"{name} has been assigned as your project supervisor."
    _insert_notification(
        db, project_row["student_id"], "Supervisor assigned", text,
        "/student/project", "assignment",
    )
    _insert_notification(
        db, lecturer_id, "New student assigned",
        f"{student['full_name'] if student else 'A student'} has been "
        "assigned to you for supervision.",
        "/lecturer/students", "assignment",
    )
    waiting = db.execute(
        """
        SELECT id, title FROM project_topics
        WHERE proposed_by = ? AND status = 'pending' AND withdrawn_at IS NULL
          AND is_archived = 0
        ORDER BY id DESC LIMIT 1
        """,
        (project_row["student_id"],),
    ).fetchone()
    if waiting:
        _insert_notification(
            db, lecturer_id, "Topic awaiting review",
            f"{student['full_name'] if student else 'A student'} has a "
            f"proposed topic waiting for your review: \"{waiting['title']}\".",
            f"/lecturer/topic-reviews/{waiting['id']}", "topic",
        )
    if previous and previous != lecturer_id:
        _insert_notification(
            db, previous, "Student reassigned",
            f"{student['full_name'] if student else 'A student'} is no "
            "longer assigned to you.",
            "/lecturer/students", "assignment",
        )


def list_notifications(user_id, category=""):
    sql = "SELECT * FROM notifications WHERE user_id = ?"
    params = [user_id]
    if category:
        sql += " AND category = ?"
        params.append(category)
    sql += " ORDER BY created_at DESC, id DESC"
    return _many(get_db().execute(sql, params).fetchall())


def mark_notification_read(user_id, notification_id):
    """Mark one of the user's own notifications read. False if not theirs."""
    db = get_db()
    cursor = db.execute(
        "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
        (notification_id, user_id),
    )
    db.commit()
    return cursor.rowcount > 0


def mark_all_notifications_read(user_id):
    db = get_db()
    cursor = db.execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
        (user_id,),
    )
    db.commit()
    return cursor.rowcount


def ensure_deadline_notifications(student_id, days=DEADLINE_WINDOW_DAYS):
    """Create one reminder per real milestone due within the next ``days``.

    Reminders are built only from existing pending milestones and are never
    duplicated for the same milestone and due date.
    """
    db = get_db()
    today = _date.today()
    rows = db.execute(
        """
        SELECT m.id, m.title, m.due_date
        FROM milestones m JOIN projects p ON p.id = m.project_id
        WHERE p.student_id = ? AND m.status = 'pending'
          AND m.due_date >= ? AND m.due_date <= ?
        """,
        (student_id, today.isoformat(), (today + _timedelta(days=days)).isoformat()),
    ).fetchall()
    created = 0
    for row in rows:
        link = f"/student/project#milestone-{row['id']}"
        message = f"\"{row['title']}\" is due on {row['due_date']}."
        exists = db.execute(
            """
            SELECT 1 FROM notifications
            WHERE user_id = ? AND category = 'deadline'
              AND link = ? AND message = ?
            """,
            (student_id, link, message),
        ).fetchone()
        if not exists:
            _insert_notification(db, student_id, "Upcoming deadline", message,
                                 link, "deadline")
            created += 1
    if created:
        db.commit()
    return created


# ---------------------------------------------------------------------------
# Topic status helpers
# ---------------------------------------------------------------------------
def student_topic_state(topic):
    """(key, label) shown to students; None when there is no topic."""
    if topic is None:
        return None
    if topic["proposed_by"] is None:
        # A topic published by the administrator is already approved.
        return ("approved", "Approved")
    if topic.get("withdrawn_at"):
        return ("withdrawn", "Withdrawn")
    status = topic["status"]
    return (status, TOPIC_STATUS_LABELS.get(status, status.title()))


def get_student_proposals(student_id):
    return _many(get_db().execute(
        """
        SELECT t.*, COALESCE(t.submitted_at, t.created_at) AS submitted_on,
               ses.name AS session_name, ru.full_name AS reviewer_name
        FROM project_topics t
        LEFT JOIN academic_sessions ses ON ses.id = t.session_id
        LEFT JOIN users ru ON ru.id = t.reviewed_by
        WHERE t.proposed_by = ?
        ORDER BY t.created_at DESC, t.id DESC
        """,
        (student_id,),
    ).fetchall())


def get_student_proposal(student_id, topic_id):
    """A proposal, but only if it belongs to this student."""
    row = get_db().execute(
        """
        SELECT t.*, COALESCE(t.submitted_at, t.created_at) AS submitted_on,
               ses.name AS session_name, ru.full_name AS reviewer_name
        FROM project_topics t
        LEFT JOIN academic_sessions ses ON ses.id = t.session_id
        LEFT JOIN users ru ON ru.id = t.reviewed_by
        WHERE t.id = ? AND t.proposed_by = ?
        """,
        (topic_id, student_id),
    ).fetchone()
    return _one(row)


def _active_proposal(student_id):
    row = get_db().execute(
        """
        SELECT * FROM project_topics
        WHERE proposed_by = ? AND is_archived = 0
          AND status IN ('pending','revision_requested','approved')
        ORDER BY id DESC LIMIT 1
        """,
        (student_id,),
    ).fetchone()
    return _one(row)


def proposal_block_reason(student_id):
    """Why a student cannot submit a new proposal now (None if they can)."""
    if get_current_session() is None:
        return "No academic session is active yet, so proposals are closed."
    project = get_student_project(student_id)
    if project and project["topic_id"]:
        return ("You already have a project topic. Contact the project "
                "office if it needs to change.")
    active = _active_proposal(student_id)
    if active:
        if active["status"] == "approved":
            return "Your proposed topic has been approved."
        if active["status"] == "revision_requested":
            return ("Your supervisor asked for changes to your proposal. "
                    "Edit and resubmit it, or withdraw it, below.")
        return ("Your proposal is awaiting review. You can withdraw it below "
                "to submit a different one or choose a published topic.")
    return None


def find_duplicate_proposal(title, session_id, exclude_id=None):
    row = get_db().execute(
        """
        SELECT id FROM project_topics
        WHERE title = ? COLLATE NOCASE AND session_id IS ?
          AND is_archived = 0 AND status != 'rejected' AND id != ?
          AND lecturer_id IS NULL
        """,
        (title, session_id, exclude_id or 0),
    ).fetchone()
    return _one(row)


def submit_proposal(student_id, title, description):
    """Store a new proposal as Pending Review and tell the supervisor."""
    db = get_db()
    session = get_current_session()
    cursor = db.execute(
        """
        INSERT INTO project_topics
            (title, description, session_id, proposed_by, status, submitted_at)
        VALUES (?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)
        """,
        (title, description, session["id"] if session else None, student_id),
    )
    _notify_supervisor_of_proposal(db, student_id, title, resubmitted=False,
                                   topic_id=cursor.lastrowid)
    db.commit()
    return cursor.lastrowid


def resubmit_proposal(student_id, topic_id, title, description):
    """Edit a proposal after a revision request. False if not allowed."""
    db = get_db()
    cursor = db.execute(
        """
        UPDATE project_topics
        SET title = ?, description = ?, status = 'pending',
            review_comment = NULL, reviewed_by = NULL, reviewed_at = NULL,
            submitted_at = CURRENT_TIMESTAMP
        WHERE id = ? AND proposed_by = ? AND status = 'revision_requested'
        """,
        (title, description, topic_id, student_id),
    )
    if cursor.rowcount == 0:
        db.rollback()
        return False
    _notify_supervisor_of_proposal(db, student_id, title, resubmitted=True,
                                   topic_id=topic_id)
    db.commit()
    return True


def _notify_supervisor_of_proposal(db, student_id, title, resubmitted,
                                   topic_id=None):
    row = db.execute(
        """
        SELECT p.lecturer_id, s.full_name FROM projects p
        JOIN users s ON s.id = p.student_id
        WHERE p.student_id = ? AND p.lecturer_id IS NOT NULL
        """,
        (student_id,),
    ).fetchone()
    if row is None:
        return
    verb = "resubmitted" if resubmitted else "submitted"
    _insert_notification(
        db, row["lecturer_id"], "Topic awaiting review",
        f"{row['full_name']} {verb} the topic \"{title}\" for your review.",
        f"/lecturer/topic-reviews/{topic_id}" if topic_id else "/lecturer/topic-reviews",
        "topic",
    )


def review_topic(topic_id, reviewer_id, decision, comment=""):
    """Record a lecturer's decision on a student proposal.

    This is the single place where proposal status changes after submission.
    Only the lecturer supervising the proposing student may decide, and only
    while the proposal is Pending Review. Returns (ok, message).
    """
    if decision not in ("approved", "rejected", "revision_requested"):
        return False, "Unknown decision."
    comment = (comment or "").strip()
    if decision != "approved" and not comment:
        return False, "A comment is required when rejecting or requesting changes."
    if len(comment) > MAX_FEEDBACK_LENGTH:
        return False, f"The comment must be {MAX_FEEDBACK_LENGTH} characters or fewer."

    db = get_db()
    topic = db.execute(
        "SELECT * FROM project_topics WHERE id = ? AND proposed_by IS NOT NULL",
        (topic_id,),
    ).fetchone()
    if topic is None:
        return False, "Proposal not found."
    if topic["status"] != "pending" or topic["is_archived"]:
        return False, "Only proposals that are Pending Review can be decided."
    project = db.execute(
        "SELECT * FROM projects WHERE student_id = ?", (topic["proposed_by"],)
    ).fetchone()
    reviewer = db.execute(
        "SELECT role, is_active FROM users WHERE id = ?", (reviewer_id,)
    ).fetchone()
    if (reviewer is None or reviewer["role"] != "lecturer"
            or not reviewer["is_active"] or project is None
            or project["lecturer_id"] != reviewer_id):
        return False, "Only the supervising lecturer can review this proposal."

    try:
        decided = db.execute(
            """
            UPDATE project_topics
            SET status = ?, review_comment = ?, reviewed_by = ?,
                reviewed_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status = 'pending' AND withdrawn_at IS NULL
            """,
            (decision, comment or None, reviewer_id, topic_id),
        )
        if decided.rowcount == 0:
            db.rollback()
            return False, "Only proposals that are Pending Review can be decided."
        if decision == "approved":
            db.execute(
                """
                UPDATE projects
                SET topic_id = ?, title = ?, description = ?, session_id = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (topic_id, topic["title"], topic["description"],
                 topic["session_id"], project["id"]),
            )
        titles = {
            "approved": ("Topic approved",
                         f"Your topic \"{topic['title']}\" was approved."),
            "rejected": ("Topic rejected",
                         f"Your topic \"{topic['title']}\" was rejected. "
                         f"Comment: {comment}"),
            "revision_requested": (
                "Revision requested",
                f"Changes were requested for \"{topic['title']}\". "
                f"Comment: {comment}"),
        }
        title, message = titles[decision]
        _insert_notification(db, topic["proposed_by"], title, message,
                             "/student/propose-topic", "topic")
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return False, "The project already has a different topic."
    return True, title


# ---------------------------------------------------------------------------
# Published topics and selection
# ---------------------------------------------------------------------------
_PUBLISHED_TOPIC_SQL = """
    SELECT t.*, ses.name AS session_name, ses.is_current AS session_current,
           (SELECT COUNT(*) FROM projects p WHERE p.topic_id = t.id) AS taken_count,
           (SELECT COUNT(*) FROM projects p
                WHERE p.topic_id = t.id AND p.student_id = :sid) AS taken_by_me
    FROM project_topics t
    JOIN academic_sessions ses ON ses.id = t.session_id
    WHERE t.status = 'published' AND t.is_archived = 0
      AND t.proposed_by IS NULL AND t.lecturer_id IS NULL
      AND ses.is_closed = 0
"""


def topic_availability(topic):
    """(key, label) describing whether a topic can be chosen."""
    if topic["taken_by_me"]:
        return ("mine", "Your topic")
    if topic["taken_count"]:
        return ("taken", "Taken")
    if not topic["session_current"]:
        return ("closed", "Not open")
    return ("available", "Available")


def list_published_topics(student_id, search="", availability=""):
    sql = _PUBLISHED_TOPIC_SQL
    params = {"sid": student_id}
    if search:
        sql += """ AND (t.title LIKE :q ESCAPE '\\'
                        OR t.description LIKE :q ESCAPE '\\')"""
        params["q"] = like_pattern(search)
    sql += " ORDER BY ses.is_current DESC, t.title COLLATE NOCASE ASC"
    topics = _many(get_db().execute(sql, params).fetchall())
    for topic in topics:
        topic["availability"] = topic_availability(topic)
    if availability in ("available", "taken", "mine", "closed"):
        topics = [t for t in topics if t["availability"][0] == availability]
    return topics


def get_published_topic(student_id, topic_id):
    """A topic a student may see, or None (drafts, archived, proposals)."""
    row = get_db().execute(
        _PUBLISHED_TOPIC_SQL + " AND t.id = :tid",
        {"sid": student_id, "tid": topic_id},
    ).fetchone()
    if row is None:
        return None
    topic = _one(row)
    topic["availability"] = topic_availability(topic)
    return topic


def select_block_reason(student_id, topic):
    """Why this student cannot choose this topic (None if permitted)."""
    project = get_student_project(student_id)
    if topic["taken_by_me"]:
        return "This is already your project topic."
    if project and project["topic_id"]:
        return ("You already have a project topic. Contact the project "
                "office if it needs to change.")
    if project and project["status"] == "completed":
        return "Your project is completed."
    active = _active_proposal(student_id)
    if active:
        return ("You have a topic proposal that is "
                f"{TOPIC_STATUS_LABELS[active['status']].lower()}. "
                "You can withdraw it, or choose a published topic if it is rejected.")
    if topic["taken_count"]:
        return "This topic has already been chosen by another student."
    if not topic["session_current"] or get_current_session() is None:
        return "This topic is not in the current academic session."
    return None


def select_topic(student_id, topic_id):
    """Choose a published topic. Returns (ok, message)."""
    topic = (get_published_topic(student_id, topic_id)
             or get_supervisor_topic(student_id, topic_id))
    if topic is None:
        return False, "That topic is not available."
    reason = select_block_reason(student_id, topic)
    if reason:
        return False, reason

    db = get_db()
    project = db.execute(
        "SELECT * FROM projects WHERE student_id = ?", (student_id,)
    ).fetchone()
    try:
        if project is None:
            db.execute(
                """
                INSERT INTO projects
                    (title, description, student_id, topic_id, session_id, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (topic["title"], topic["description"], student_id,
                 topic["id"], topic["session_id"]),
            )
        else:
            db.execute(
                """
                UPDATE projects
                SET topic_id = ?, title = ?, description = ?, session_id = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (topic["id"], topic["title"], topic["description"],
                 topic["session_id"], project["id"]),
            )
        if project is not None and project["lecturer_id"]:
            student = db.execute(
                "SELECT full_name FROM users WHERE id = ?", (student_id,)
            ).fetchone()
            _insert_notification(
                db, project["lecturer_id"], "Student chose a topic",
                f"{student['full_name']} chose the topic \"{topic['title']}\".",
                "/lecturer/students", "topic",
            )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return False, "This topic has just been chosen by another student."
    return True, topic["title"]


# ---------------------------------------------------------------------------
# My project page
# ---------------------------------------------------------------------------
def get_project_feedback(project_id):
    return _many(get_db().execute(
        """
        SELECT f.*, l.full_name AS lecturer_name,
               s.document_type, s.version AS document_version
        FROM feedback f
        JOIN users l ON l.id = f.lecturer_id
        LEFT JOIN submissions s ON s.id = f.submission_id
        WHERE f.project_id = ?
        ORDER BY f.created_at DESC, f.id DESC
        """,
        (project_id,),
    ).fetchall())


def add_feedback(project_id, lecturer_id, message, submission_id=None):
    """Lecturer feedback on a project; notifies the student. (ok, message)."""
    message = (message or "").strip()
    if not message:
        return False, "Feedback cannot be empty."
    if len(message) > 3000:
        return False, "Feedback must be 3000 characters or fewer."
    db = get_db()
    project = db.execute(
        "SELECT * FROM projects WHERE id = ?", (project_id,)
    ).fetchone()
    if project is None or project["lecturer_id"] != lecturer_id:
        return False, "Only the supervising lecturer can give feedback."
    if submission_id is not None:
        owned = db.execute(
            "SELECT 1 FROM submissions WHERE id = ? AND project_id = ?",
            (submission_id, project_id),
        ).fetchone()
        if owned is None:
            return False, "That submission does not belong to this project."
    db.execute(
        """
        INSERT INTO feedback
            (project_id, submission_id, lecturer_id, student_id, message)
        VALUES (?, ?, ?, ?, ?)
        """,
        (project_id, submission_id, lecturer_id, project["student_id"], message),
    )
    _insert_notification(
        db, project["student_id"], "New feedback",
        "Your supervisor left feedback on your project.",
        "/student/project#feedback", "feedback",
    )
    db.commit()
    return True, "Feedback sent."


def milestone_progress(milestones, today=None):
    """Counts taken straight from the milestone rows.

    ``percent`` is None when there are no milestones, so the interface never
    shows an invented figure.
    """
    today = today or today_iso()
    total = len(milestones)
    done = sum(1 for m in milestones if m["status"] == "completed")
    overdue = sum(1 for m in milestones
                  if m["status"] == "pending" and m["due_date"] < today)
    return {
        "total": total,
        "completed": done,
        "pending": total - done,
        "overdue": overdue,
        "percent": round(done * 100 / total) if total else None,
    }


def get_working_title(student_id):
    """Title of the student's proposal still under consideration, if any."""
    row = get_db().execute(
        """
        SELECT title FROM project_topics
        WHERE proposed_by = ? AND status IN ('pending', 'revision_requested')
        ORDER BY id DESC LIMIT 1
        """,
        (student_id,),
    ).fetchone()
    return row["title"] if row else None


def withdraw_proposal(student_id, topic_id):
    """Let a student pull back a proposal that is not yet approved.

    Allowed while it is Pending Review or Revision Requested. The row is kept
    for the record as a closed proposal with ``withdrawn_at`` set, so it
    leaves every review queue and no longer blocks the student.
    Returns (ok, message).
    """
    db = get_db()
    cursor = db.execute(
        """
        UPDATE project_topics
        SET status = 'rejected', withdrawn_at = CURRENT_TIMESTAMP,
            review_comment = 'Withdrawn by the student.',
            reviewed_by = NULL, reviewed_at = NULL
        WHERE id = ? AND proposed_by = ? AND withdrawn_at IS NULL
          AND status IN ('pending', 'revision_requested')
        """,
        (topic_id, student_id),
    )
    if cursor.rowcount == 0:
        db.rollback()
        return False, "This proposal can no longer be withdrawn."
    topic = db.execute(
        "SELECT title FROM project_topics WHERE id = ?", (topic_id,)
    ).fetchone()
    row = db.execute(
        """
        SELECT p.lecturer_id, s.full_name FROM projects p
        JOIN users s ON s.id = p.student_id
        WHERE p.student_id = ? AND p.lecturer_id IS NOT NULL
        """,
        (student_id,),
    ).fetchone()
    if row:
        _insert_notification(
            db, row["lecturer_id"], "Topic withdrawn",
            f"{row['full_name']} withdrew the proposed topic \"{topic['title']}\".",
            "/lecturer/topic-reviews", "topic",
        )
    db.commit()
    return True, topic["title"]


# ===========================================================================
# Stage 6: document submissions and lecturer review
# ===========================================================================
# Kept as a fixed list on purpose: the initial version is simple, and an
# administrator-editable list can replace this constant later.
DOCUMENT_TYPES = (
    "Project Proposal",
    "Chapter One",
    "Chapter Two",
    "Chapter Three",
    "Chapter Four",
    "Chapter Five",
    "Final Project Document",
)

SUBMISSION_STATUS_LABELS = {
    "submitted": "Submitted",
    "under_review": "Under Review",
    "revision_requested": "Revision Requested",
    "approved": "Approved",
    "rejected": "Rejected",
}
PENDING_REVIEW_STATUSES = ("submitted", "under_review")
REVIEW_ACTIONS = ("feedback", "approved", "rejected", "revision_requested")
MAX_FEEDBACK_LENGTH = 3000

_SUBMISSION_SELECT = """
    SELECT s.*, p.title AS project_title, p.lecturer_id AS supervisor_id,
           st.full_name AS student_name, st.matric_no,
           rv.full_name AS reviewer_name,
           (SELECT COUNT(*) FROM feedback f WHERE f.submission_id = s.id)
               AS feedback_count
    FROM submissions s
    JOIN projects p ON p.id = s.project_id
    JOIN users st ON st.id = s.student_id
    LEFT JOIN users rv ON rv.id = s.reviewed_by
"""


def _submission_filters(status, document_type, search=""):
    sql, params = "", {}
    if status in SUBMISSION_STATUS_LABELS:
        sql += " AND s.status = :status"
        params["status"] = status
    if document_type in DOCUMENT_TYPES:
        sql += " AND s.document_type = :doc_type"
        params["doc_type"] = document_type
    if search:
        sql += """ AND (st.full_name LIKE :q ESCAPE '\\'
                        OR IFNULL(st.matric_no, '') LIKE :q ESCAPE '\\'
                        OR s.original_name LIKE :q ESCAPE '\\')"""
        params["q"] = like_pattern(search)
    return sql, params


# ---------------------------------------------------------------------------
# Student side
# ---------------------------------------------------------------------------
def get_student_submissions(student_id, status="", document_type=""):
    clause, params = _submission_filters(status, document_type)
    params["sid"] = student_id
    return _many(get_db().execute(
        _SUBMISSION_SELECT + " WHERE s.student_id = :sid" + clause +
        " ORDER BY s.submitted_at DESC, s.id DESC",
        params,
    ).fetchall())


def get_student_submission(student_id, submission_id):
    """One submission, only if it belongs to this student."""
    row = get_db().execute(
        _SUBMISSION_SELECT + " WHERE s.id = :id AND s.student_id = :sid",
        {"id": submission_id, "sid": student_id},
    ).fetchone()
    return _one(row)


def latest_submission_of_type(project_id, document_type):
    row = get_db().execute(
        """
        SELECT * FROM submissions
        WHERE project_id = ? AND document_type = ?
        ORDER BY version DESC LIMIT 1
        """,
        (project_id, document_type),
    ).fetchone()
    return _one(row)


def upload_block_reason(project, latest):
    """Why a new version of a document cannot be uploaded (None if it can)."""
    if project is None:
        return ("You need a project before you can upload documents. "
                "Choose or propose a topic first.")
    if project["status"] == "completed":
        return "Your project is completed, so uploads are closed."
    if latest is None:
        return None
    status = latest["status"]
    if status in PENDING_REVIEW_STATUSES:
        return f"Version {latest['version']} is still waiting for your supervisor's review."
    if status == "approved":
        return (f"Version {latest['version']} was approved. Approved documents "
                "cannot be replaced without authorization.")
    return None  # revision requested or rejected: a new version is welcome


def document_overview(project):
    """One row per document type with its latest version and upload rule."""
    rows = []
    for doc_type in DOCUMENT_TYPES:
        latest = latest_submission_of_type(project["id"], doc_type) if project else None
        reason = upload_block_reason(project, latest)
        rows.append({
            "document_type": doc_type,
            "latest": latest,
            "can_upload": reason is None,
            "reason": reason,
            "next_version": (latest["version"] + 1) if latest else 1,
        })
    return rows


def create_submission(student_id, document_type, original_name, stored_name,
                      file_size):
    """Record a new version. Returns (ok, message, submission_id, version).

    Every check is repeated here, on the server, immediately before the insert.
    A previous version is never modified.
    """
    if document_type not in DOCUMENT_TYPES:
        return False, "Choose a valid document type.", None, None
    project = get_student_project(student_id)
    latest = latest_submission_of_type(project["id"], document_type) if project else None
    reason = upload_block_reason(project, latest)
    if reason:
        return False, reason, None, None

    version = (latest["version"] + 1) if latest else 1
    db = get_db()
    try:
        cursor = db.execute(
            """
            INSERT INTO submissions
                (project_id, student_id, document_type, original_name,
                 stored_name, file_size, version, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'submitted')
            """,
            (project["id"], student_id, document_type, original_name,
             stored_name, file_size, version),
        )
        student = db.execute(
            "SELECT full_name FROM users WHERE id = ?", (student_id,)
        ).fetchone()
        if project["lecturer_id"]:
            _insert_notification(
                db, project["lecturer_id"], "New submission",
                f"{student['full_name']} submitted {document_type} "
                f"(version {version}) for review.",
                f"/lecturer/submissions/{cursor.lastrowid}", "submission",
            )
        db.commit()
    except INTEGRITY_ERRORS:
        db.rollback()
        return False, "That version was just uploaded. Please refresh and try again.", None, None
    return True, document_type, cursor.lastrowid, version


def list_student_feedback(student_id, decision=""):
    sql = """
        SELECT f.*, l.full_name AS lecturer_name,
               s.document_type, s.version AS document_version,
               s.status AS document_status, s.original_name
        FROM feedback f
        JOIN users l ON l.id = f.lecturer_id
        LEFT JOIN submissions s ON s.id = f.submission_id
        WHERE f.student_id = :sid
    """
    params = {"sid": student_id}
    if decision in ("approved", "rejected", "revision_requested"):
        sql += " AND f.decision = :decision"
        params["decision"] = decision
    elif decision == "comment":
        sql += " AND f.decision IS NULL"
    sql += " ORDER BY f.created_at DESC, f.id DESC"
    return _many(get_db().execute(sql, params).fetchall())


# ---------------------------------------------------------------------------
# Lecturer side
# ---------------------------------------------------------------------------
def get_lecturer_submissions(lecturer_id, status="", document_type="", search=""):
    """Submissions from students this lecturer currently supervises."""
    clause, params = _submission_filters(status, document_type, search)
    params["lid"] = lecturer_id
    return _many(get_db().execute(
        _SUBMISSION_SELECT + " WHERE p.lecturer_id = :lid" + clause +
        """ ORDER BY CASE WHEN s.status IN ('submitted', 'under_review')
                          THEN 0 ELSE 1 END,
                     s.submitted_at DESC, s.id DESC""",
        params,
    ).fetchall())


def get_lecturer_submission(lecturer_id, submission_id):
    """One submission, only if its student is assigned to this lecturer."""
    row = get_db().execute(
        _SUBMISSION_SELECT + " WHERE s.id = :id AND p.lecturer_id = :lid",
        {"id": submission_id, "lid": lecturer_id},
    ).fetchone()
    return _one(row)


def submission_versions(project_id, document_type):
    """Every version of one document, newest first."""
    return _many(get_db().execute(
        """
        SELECT s.*, rv.full_name AS reviewer_name
        FROM submissions s LEFT JOIN users rv ON rv.id = s.reviewed_by
        WHERE s.project_id = ? AND s.document_type = ?
        ORDER BY s.version DESC
        """,
        (project_id, document_type),
    ).fetchall())


def submission_feedback(submission_id):
    return _many(get_db().execute(
        """
        SELECT f.*, l.full_name AS lecturer_name
        FROM feedback f JOIN users l ON l.id = f.lecturer_id
        WHERE f.submission_id = ?
        ORDER BY f.created_at DESC, f.id DESC
        """,
        (submission_id,),
    ).fetchall())


def mark_under_review(lecturer_id, submission_id):
    """Move a Submitted document to Under Review when its supervisor opens it."""
    db = get_db()
    cursor = db.execute(
        """
        UPDATE submissions SET status = 'under_review'
        WHERE id = ? AND status = 'submitted'
          AND project_id IN (SELECT id FROM projects WHERE lecturer_id = ?)
        """,
        (submission_id, lecturer_id),
    )
    if cursor.rowcount:
        row = db.execute(
            "SELECT student_id, document_type, version FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        _insert_notification(
            db, row["student_id"], "Submission under review",
            f"Your supervisor has started reviewing {row['document_type']} "
            f"(version {row['version']}).",
            "/student/submissions", "submission",
        )
    db.commit()
    return cursor.rowcount > 0


def review_submission(lecturer_id, submission_id, action, comment=""):
    """Record a supervisor's decision or comment on one submission version.

    ``action`` is approved, rejected, revision_requested, or ``feedback`` for
    a comment that leaves the status alone. A decision applies only to the
    version reviewed, only once, and never to any other version. Returns
    (ok, message).
    """
    if action not in REVIEW_ACTIONS:
        return False, "Choose a valid action."
    comment = (comment or "").strip()
    if len(comment) > MAX_FEEDBACK_LENGTH:
        return False, f"Feedback must be {MAX_FEEDBACK_LENGTH} characters or fewer."
    if action != "approved" and not comment:
        return False, "Write a comment for this action."

    db = get_db()
    submission = get_lecturer_submission(lecturer_id, submission_id)
    lecturer = db.execute(
        "SELECT role, is_active FROM users WHERE id = ?", (lecturer_id,)
    ).fetchone()
    if (submission is None or lecturer is None or lecturer["role"] != "lecturer"
            or not lecturer["is_active"]):
        return False, "Submission not found."

    label = f"{submission['document_type']} (version {submission['version']})"
    try:
        if action != "feedback":
            decided = db.execute(
                """
                UPDATE submissions
                SET status = ?, lecturer_comment = ?, reviewed_by = ?,
                    reviewed_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status IN ('submitted', 'under_review')
                """,
                (action, comment or None, lecturer_id, submission_id),
            )
            if decided.rowcount == 0:
                db.rollback()
                return False, ("This version has already been decided. "
                               "The student must upload a new version.")
        db.execute(
            """
            INSERT INTO feedback
                (project_id, submission_id, lecturer_id, student_id, message, decision)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (submission["project_id"], submission_id, lecturer_id,
             submission["student_id"], comment,
             None if action == "feedback" else action),
        )
        titles = {
            "approved": ("Submission approved", f"{label} was approved."),
            "rejected": ("Submission rejected", f"{label} was rejected."),
            "revision_requested": (
                "Revision requested",
                f"Changes were requested for {label}. Upload a new version."),
            "feedback": ("New feedback", f"Your supervisor commented on {label}."),
        }
        title, message = titles[action]
        if comment:
            message += f" Comment: {comment}"
        _insert_notification(db, submission["student_id"], title, message,
                             "/student/feedback", "feedback")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return True, title



# ===========================================================================
# Lecturer pages: topic reviews, projects, feedback given
# ===========================================================================
LECTURER_TOPIC_TABS = (
    ("pending", "Pending Review"),
    ("revision_requested", "Revision Requested"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("withdrawn", "Withdrawn"),
)

_LECTURER_TOPIC_SELECT = """
    SELECT t.*, COALESCE(t.submitted_at, t.created_at) AS submitted_on,
           s.full_name AS student_name, s.matric_no, s.email AS student_email,
           p.id AS project_id, p.title AS project_title,
           ru.full_name AS reviewer_name
    FROM project_topics t
    JOIN users s ON s.id = t.proposed_by
    JOIN projects p ON p.student_id = t.proposed_by
    LEFT JOIN users ru ON ru.id = t.reviewed_by
    WHERE p.lecturer_id = :lid AND t.is_archived = 0
"""


def _topic_tab(topic):
    """The tab a proposal belongs to (withdrawn proposals are stored as rejected)."""
    return "withdrawn" if topic["withdrawn_at"] else topic["status"]


def list_lecturer_topics(lecturer_id, tab="", search=""):
    """Proposals from students this lecturer currently supervises."""
    sql = _LECTURER_TOPIC_SELECT
    params = {"lid": lecturer_id}
    if search:
        sql += """ AND (t.title LIKE :q ESCAPE '\\' OR s.full_name LIKE :q ESCAPE '\\'
                        OR IFNULL(s.matric_no, '') LIKE :q ESCAPE '\\')"""
        params["q"] = like_pattern(search)
    sql += " ORDER BY COALESCE(t.submitted_at, t.created_at) DESC, t.id DESC"
    rows = _many(get_db().execute(sql, params).fetchall())
    for row in rows:
        row["tab"] = _topic_tab(row)
        row["state"] = student_topic_state(row)
    if tab:
        rows = [r for r in rows if r["tab"] == tab]
    return rows


def lecturer_topic_counts(lecturer_id):
    counts = {key: 0 for key, _ in LECTURER_TOPIC_TABS}
    for row in list_lecturer_topics(lecturer_id):
        counts[row["tab"]] += 1
    return counts


def get_lecturer_topic(lecturer_id, topic_id):
    """One proposal, only if its student is currently assigned to this lecturer."""
    row = get_db().execute(
        _LECTURER_TOPIC_SELECT + " AND t.id = :tid",
        {"lid": lecturer_id, "tid": topic_id},
    ).fetchone()
    if row is None:
        return None
    topic = _one(row)
    topic["tab"] = _topic_tab(topic)
    topic["state"] = student_topic_state(topic)
    return topic


def list_lecturer_feedback(lecturer_id, decision="", search=""):
    """Feedback this lecturer has given, newest first."""
    sql = """
        SELECT f.*, st.full_name AS student_name, st.matric_no,
               s.document_type, s.version AS document_version,
               s.status AS document_status,
               (p.lecturer_id = :lid) AS can_open
        FROM feedback f
        JOIN users st ON st.id = f.student_id
        JOIN projects p ON p.id = f.project_id
        LEFT JOIN submissions s ON s.id = f.submission_id
        WHERE f.lecturer_id = :lid
    """
    params = {"lid": lecturer_id}
    if decision in ("approved", "rejected", "revision_requested"):
        sql += " AND f.decision = :decision"
        params["decision"] = decision
    elif decision == "comment":
        sql += " AND f.decision IS NULL"
    if search:
        sql += """ AND (st.full_name LIKE :q ESCAPE '\\'
                        OR IFNULL(st.matric_no, '') LIKE :q ESCAPE '\\'
                        OR f.message LIKE :q ESCAPE '\\')"""
        params["q"] = like_pattern(search)
    sql += " ORDER BY f.created_at DESC, f.id DESC"
    return _many(get_db().execute(sql, params).fetchall())


# ===========================================================================
# Topics proposed by a lecturer for their own students
# ===========================================================================
# A lecturer topic is a row in ``project_topics`` with ``lecturer_id`` set. It
# is stored as ``published`` so that, once a student chooses it, it flows
# through exactly the same project logic as an administrator topic. It is
# visible only to its lecturer and to students whose project is currently
# supervised by that lecturer; every administrator and public topic query
# filters it out with ``lecturer_id IS NULL``.
LECTURER_TOPIC_TITLE_MIN, LECTURER_TOPIC_TITLE_MAX = 5, 200
LECTURER_TOPIC_DESC_MIN, LECTURER_TOPIC_DESC_MAX = 20, 5000


def lecturer_topic_block_reason():
    """Why a lecturer cannot propose a topic now (None if they can)."""
    if get_current_session() is None:
        return "No academic session is active yet, so topics cannot be proposed."
    return None


def find_duplicate_lecturer_topic(lecturer_id, title, session_id, exclude_id=None):
    """Duplicate check scoped to this lecturer, so nothing about other
    lecturers' private topics is ever revealed."""
    row = get_db().execute(
        """
        SELECT id FROM project_topics
        WHERE lecturer_id = ? AND title = ? COLLATE NOCASE
          AND session_id IS ? AND is_archived = 0 AND id != ?
        """,
        (lecturer_id, title, session_id, exclude_id or 0),
    ).fetchone()
    return _one(row)


def create_lecturer_topic(lecturer_id, title, description):
    """Publish a topic to the lecturer's current students. Returns its id."""
    db = get_db()
    session = get_current_session()
    try:
        cursor = db.execute(
            """
            INSERT INTO project_topics
                (title, description, session_id, lecturer_id, status,
                 reviewed_by, reviewed_at)
            VALUES (?, ?, ?, ?, 'published', ?, CURRENT_TIMESTAMP)
            """,
            (title, description, session["id"] if session else None,
             lecturer_id, lecturer_id),
        )
        topic_id = cursor.lastrowid
        lecturer = db.execute(
            "SELECT full_name FROM users WHERE id = ?", (lecturer_id,)
        ).fetchone()
        students = db.execute(
            "SELECT student_id FROM projects WHERE lecturer_id = ?",
            (lecturer_id,),
        ).fetchall()
        for row in students:
            _insert_notification(
                db, row["student_id"], "New topic from your supervisor",
                f"{lecturer['full_name'] if lecturer else 'Your supervisor'} "
                f"proposed the topic \"{title}\". You can choose it from "
                "Available Topics.",
                "/student/topics", "topic",
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return topic_id


def _decorate_own_topic(topic):
    if topic["is_archived"]:
        topic["state"] = ("archived", "Archived")
    elif topic["chosen_by_id"]:
        topic["state"] = ("current", "Chosen")
    else:
        topic["state"] = ("active", "Available")
    return topic


_LECTURER_OWN_TOPIC_SELECT = """
    SELECT t.*, ses.name AS session_name,
           s.id AS chosen_by_id, s.full_name AS chosen_by_name,
           s.matric_no AS chosen_by_matric
    FROM project_topics t
    LEFT JOIN academic_sessions ses ON ses.id = t.session_id
    LEFT JOIN projects p ON p.topic_id = t.id
    LEFT JOIN users s ON s.id = p.student_id
    WHERE t.lecturer_id = :lid
"""


def list_lecturer_own_topics(lecturer_id, include_archived=True):
    sql = _LECTURER_OWN_TOPIC_SELECT
    if not include_archived:
        sql += " AND t.is_archived = 0"
    sql += " ORDER BY t.is_archived ASC, t.created_at DESC, t.id DESC"
    rows = _many(get_db().execute(sql, {"lid": lecturer_id}).fetchall())
    return [_decorate_own_topic(r) for r in rows]


def get_lecturer_own_topic(lecturer_id, topic_id):
    """A topic, only if this lecturer proposed it."""
    row = get_db().execute(
        _LECTURER_OWN_TOPIC_SELECT + " AND t.id = :tid",
        {"lid": lecturer_id, "tid": topic_id},
    ).fetchone()
    return _decorate_own_topic(_one(row)) if row else None


def update_lecturer_topic(lecturer_id, topic_id, title, description):
    """Edit a topic that no student has chosen yet. Returns (ok, message)."""
    topic = get_lecturer_own_topic(lecturer_id, topic_id)
    if topic is None:
        return False, "Topic not found."
    if topic["chosen_by_id"]:
        return False, "A student has already chosen this topic, so it can no longer be edited."
    db = get_db()
    cursor = db.execute(
        """
        UPDATE project_topics SET title = ?, description = ?
        WHERE id = ? AND lecturer_id = ?
          AND NOT EXISTS (SELECT 1 FROM projects p WHERE p.topic_id = ?)
        """,
        (title, description, topic_id, lecturer_id, topic_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        return False, "A student has already chosen this topic, so it can no longer be edited."
    return True, title


def set_lecturer_topic_archived(lecturer_id, topic_id, archived):
    """Hide a topic from students (or restore it). Returns (ok, message)."""
    topic = get_lecturer_own_topic(lecturer_id, topic_id)
    if topic is None:
        return False, "Topic not found."
    if archived and topic["chosen_by_id"]:
        return False, "A student has chosen this topic, so it cannot be archived."
    if not archived and get_current_session() is None:
        return False, "No academic session is active, so topics cannot be restored."
    db = get_db()
    db.execute(
        "UPDATE project_topics SET is_archived = ? WHERE id = ? AND lecturer_id = ?",
        (1 if archived else 0, topic_id, lecturer_id),
    )
    db.commit()
    return True, topic["title"]


# ---------------------------------------------------------------------------
# What a student sees: only topics from their own current supervisor
# ---------------------------------------------------------------------------
_SUPERVISOR_TOPIC_SQL = """
    SELECT t.*, ses.name AS session_name, ses.is_current AS session_current,
           l.full_name AS lecturer_name,
           (SELECT COUNT(*) FROM projects x WHERE x.topic_id = t.id) AS taken_count,
           (SELECT COUNT(*) FROM projects x
                WHERE x.topic_id = t.id AND x.student_id = :sid) AS taken_by_me
    FROM project_topics t
    JOIN projects me ON me.student_id = :sid AND me.lecturer_id = t.lecturer_id
    JOIN users l ON l.id = t.lecturer_id
    JOIN academic_sessions ses ON ses.id = t.session_id
    WHERE t.lecturer_id IS NOT NULL AND t.status = 'published'
      AND t.is_archived = 0 AND ses.is_closed = 0 AND l.is_active = 1
"""


def list_supervisor_topics(student_id, search="", availability=""):
    sql = _SUPERVISOR_TOPIC_SQL
    params = {"sid": student_id}
    if search:
        sql += """ AND (t.title LIKE :q ESCAPE '\\'
                        OR t.description LIKE :q ESCAPE '\\')"""
        params["q"] = like_pattern(search)
    sql += " ORDER BY ses.is_current DESC, t.title COLLATE NOCASE ASC"
    topics = _many(get_db().execute(sql, params).fetchall())
    for topic in topics:
        topic["availability"] = topic_availability(topic)
    if availability in ("available", "taken", "mine", "closed"):
        topics = [t for t in topics if t["availability"][0] == availability]
    return topics


def get_supervisor_topic(student_id, topic_id):
    """A topic proposed by this student's own supervisor, else None."""
    row = get_db().execute(
        _SUPERVISOR_TOPIC_SQL + " AND t.id = :tid",
        {"sid": student_id, "tid": topic_id},
    ).fetchone()
    if row is None:
        return None
    topic = _one(row)
    topic["availability"] = topic_availability(topic)
    return topic
