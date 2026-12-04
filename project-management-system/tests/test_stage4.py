"""Automated checks for Stage 4: administrator management module."""

import os
import re
import tempfile
import unittest
from datetime import date, timedelta

from app import create_app
from database import get_db
from models import create_user

PAST = (date.today() - timedelta(days=10)).isoformat()
FUTURE = (date.today() + timedelta(days=30)).isoformat()


class StageFourBase(unittest.TestCase):
    PASSWORD = "Password123"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.app = create_app({
            "TESTING": True,
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
            "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "uploads"),
            "SECRET_KEY": "test-secret-key",
        })
        with self.app.app_context():
            self.admin_id = create_user("Ada Admin", "admin@t.local", self.PASSWORD, "admin", department="ICT")
            self.lect = create_user("Dr Lola Lecturer", "lect@t.local", self.PASSWORD, "lecturer", staff_no="S1", department="CSC")
            self.lect2 = create_user("Dr Bayo Second", "lect2@t.local", self.PASSWORD, "lecturer", staff_no="S2", department="MTH")
            self.stu = create_user("Sam Student", "stu@t.local", self.PASSWORD, "student", matric_no="M1", department="CSC", level="400")
            self.stu2 = create_user("Tola Student", "stu2@t.local", self.PASSWORD, "student", matric_no="M2", department="CSC", level="400")
        self.admin = self.login("admin@t.local")

    # -- helpers ---------------------------------------------------------
    def login(self, email):
        client = self.app.test_client()
        client.get("/")
        with client.session_transaction() as s:
            token = s["csrf_token"]
        client.post("/login", data={"csrf_token": token, "email": email, "password": self.PASSWORD})
        return client

    def token(self, client):
        client.get("/")
        with client.session_transaction() as s:
            return s["csrf_token"]

    def post(self, path, data=None, client=None, follow=True):
        client = client or self.admin
        payload = {"csrf_token": self.token(client)}
        payload.update(data or {})
        return client.post(path, data=payload, follow_redirects=follow)

    def html(self, path, client=None):
        response = (client or self.admin).get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def q(self, sql, params=()):
        with self.app.app_context():
            return [dict(r) for r in get_db().execute(sql, params).fetchall()]

    def run_sql(self, sql, params=()):
        with self.app.app_context():
            db = get_db()
            db.execute(sql, params)
            db.commit()

    def make_session(self, name="2025/2026", current=True, start="2025-09-01", end="2026-08-31"):
        self.post("/admin/sessions/create", {"name": name, "start_date": start, "end_date": end,
                                             **({"is_current": "on"} if current else {})})
        return self.q("SELECT id FROM academic_sessions WHERE name = ?", (name,))[0]["id"]

    def make_project(self, student=None, lecturer=None, session=1, status="active", title="Smart Farm"):
        self.run_sql(
            "INSERT INTO projects (title, student_id, lecturer_id, session_id, status) VALUES (?,?,?,?,?)",
            (title, student or self.stu, lecturer, session, status))
        return self.q("SELECT MAX(id) AS i FROM projects")[0]["i"]


# ===========================================================================
class StudentAndLecturerManagement(StageFourBase):
    def test_create_student_and_view_in_list_and_detail(self):
        r = self.post("/admin/users/create", {
            "role": "student", "full_name": "New Student", "email": "new@t.local",
            "matric_no": "m77", "level": "300", "department": "CSC",
            "password": "TempPass123", "confirm_password": "TempPass123"})
        self.assertIn("Student account created for New Student", r.get_data(as_text=True))
        row = self.q("SELECT * FROM users WHERE email='new@t.local'")[0]
        self.assertEqual(row["matric_no"], "M77")
        self.assertNotEqual(row["password_hash"], "TempPass123")
        self.assertIn("New Student", self.html("/admin/users?role=student"))
        detail = self.html(f"/admin/users/{row['id']}")
        for text in ("New Student", "M77", "No project yet", "Assign supervisor"):
            self.assertIn(text, detail)

    def test_create_lecturer(self):
        r = self.post("/admin/users/create", {
            "role": "lecturer", "full_name": "Dr New", "email": "dn@t.local",
            "staff_no": "s99", "department": "PHY",
            "password": "TempPass123", "confirm_password": "TempPass123"})
        self.assertIn("Lecturer account created", r.get_data(as_text=True))
        self.assertIn("Dr New", self.html("/admin/users?role=lecturer"))

    def test_invalid_and_duplicate_accounts_rejected(self):
        base = {"role": "student", "full_name": "Dup", "email": "stu@t.local", "matric_no": "M1",
                "level": "300", "department": "CSC", "password": "TempPass123", "confirm_password": "TempPass123"}
        text = self.post("/admin/users/create", base).get_data(as_text=True)
        self.assertIn("email address is already in use", text)
        self.assertIn("matriculation number is already in use", text)
        bad = dict(base, email="not-an-email", matric_no="", level="999", password="x", confirm_password="y")
        text = self.post("/admin/users/create", bad).get_data(as_text=True)
        for msg in ("valid email", "Matriculation number is required", "valid level",
                    "at least 8 characters", "do not match"):
            self.assertIn(msg, text)
        self.assertEqual(len(self.q("SELECT id FROM users WHERE role='student'")), 2)

    def test_student_list_shows_project_information_and_search(self):
        self.make_session()
        self.make_project(self.stu, self.lect, title="Smart Farm IoT")
        page = self.html("/admin/users?role=student")
        self.assertIn("Smart Farm IoT", page)
        self.assertIn("Dr Lola Lecturer", page)
        self.assertIn("No project", page)            # Tola has none
        self.assertIn("Sam Student", self.html("/admin/users?role=student&search=M1"))
        none = self.html("/admin/users?role=student&search=zzz-nobody")
        self.assertIn("No matching accounts", none)
        # LIKE wildcards are matched literally
        self.assertIn("No matching accounts", self.html("/admin/users?role=student&search=%25"))

    def test_edit_student_and_duplicate_on_edit(self):
        r = self.post(f"/admin/users/{self.stu}/edit", {
            "full_name": "Samuel Student", "email": "stu@t.local", "matric_no": "M1",
            "level": "500", "department": "CSC", "phone": "0801"})
        self.assertIn("updated", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT level, full_name FROM users WHERE id=?", (self.stu,))[0],
                         {"level": "500", "full_name": "Samuel Student"})
        r = self.post(f"/admin/users/{self.stu}/edit", {
            "full_name": "Samuel Student", "email": "stu2@t.local", "matric_no": "M1",
            "level": "500", "department": "CSC"})
        self.assertIn("already in use", r.get_data(as_text=True))

    def test_activate_and_deactivate_and_login_blocked(self):
        r = self.post(f"/admin/users/{self.stu}/toggle")
        self.assertIn("deactivated", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT is_active FROM users WHERE id=?", (self.stu,))[0]["is_active"], 0)
        self.assertIn("Inactive", self.html("/admin/users?role=student&status=inactive"))
        self.assertNotIn("Tola Student", self.html("/admin/users?role=student&status=inactive"))
        r = self.post(f"/admin/users/{self.stu}/toggle")
        self.assertIn("activated", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT is_active FROM users WHERE id=?", (self.stu,))[0]["is_active"], 1)

    def test_lecturer_workload_and_deactivation_warning(self):
        self.make_session()
        pid = self.make_project(self.stu, self.lect)
        self.run_sql("INSERT INTO milestones (project_id,title,due_date) VALUES (?,?,?)", (pid, "Late", PAST))
        page = self.html("/admin/users?role=lecturer")
        self.assertRegex(page, r"<strong>1</strong></td>")
        self.assertIn("1 overdue", page)
        detail = self.html(f"/admin/users/{self.lect}")
        self.assertIn("Sam Student", detail)
        self.assertIn("Assigned students", detail)
        r = self.post(f"/admin/users/{self.lect}/toggle")
        self.assertIn("still supervises 1", r.get_data(as_text=True))

    def test_detail_404_for_admin_and_missing(self):
        self.assertEqual(self.admin.get(f"/admin/users/{self.admin_id}").status_code, 404)
        self.assertEqual(self.admin.get("/admin/users/9999").status_code, 404)

    def test_sidebar_highlight_on_detail_pages(self):
        page = self.html(f"/admin/users/{self.stu}")
        self.assertRegex(page, r'class="sidebar-link active"[^>]*>\s*<svg.*?</svg>\s*<span>Students</span>')
        page = self.html(f"/admin/users/{self.lect}")
        self.assertRegex(page, r'class="sidebar-link active"[^>]*>\s*<svg.*?</svg>\s*<span>Lecturers</span>')


# ===========================================================================
class AcademicSessions(StageFourBase):
    def test_create_edit_and_dates(self):
        sid = self.make_session("2024/2025", current=False, start="2024-09-01", end="2025-07-31")
        r = self.post(f"/admin/sessions/{sid}/edit", {"name": "2024/2025 Revised", "start_date": "2024-10-01", "end_date": "2025-08-01"})
        self.assertIn("updated", r.get_data(as_text=True))
        row = self.q("SELECT * FROM academic_sessions WHERE id=?", (sid,))[0]
        self.assertEqual((row["name"], row["start_date"], row["end_date"]), ("2024/2025 Revised", "2024-10-01", "2025-08-01"))

    def test_invalid_session_inputs(self):
        for data, msg in (
            ({"name": "", "start_date": "2025-09-01", "end_date": "2026-07-01"}, "name is required"),
            ({"name": "X", "start_date": "bad", "end_date": "2026-07-01"}, "valid start date"),
            ({"name": "X", "start_date": "2025-09-01", "end_date": ""}, "valid end date"),
            ({"name": "X", "start_date": "2026-09-01", "end_date": "2025-09-01"}, "cannot be before"),
            ({"name": "N" * 80, "start_date": "2025-09-01", "end_date": "2026-07-01"}, "60 characters"),
        ):
            self.assertIn(msg, self.post("/admin/sessions/create", data).get_data(as_text=True))
        self.make_session("2025/2026")
        self.assertIn("already exists", self.post("/admin/sessions/create", {
            "name": "2025/2026", "start_date": "2025-09-01", "end_date": "2026-07-01"}).get_data(as_text=True))
        self.assertEqual(len(self.q("SELECT id FROM academic_sessions")), 1)

    def test_only_one_current_session(self):
        a = self.make_session("2025/2026", current=True)
        b = self.make_session("2026/2027", current=False, start="2026-09-01", end="2027-07-01")
        r = self.post(f"/admin/sessions/{b}/set-current")
        text = r.get_data(as_text=True)
        self.assertIn("2026/2027 is now the current academic session", text)
        self.assertIn("2025/2026 is no longer current", text)
        self.assertEqual([x["id"] for x in self.q("SELECT id FROM academic_sessions WHERE is_current=1")], [b])
        # creating a third as current also leaves exactly one
        c = self.make_session("2027/2028", current=True, start="2027-09-01", end="2028-07-01")
        self.assertEqual([x["id"] for x in self.q("SELECT id FROM academic_sessions WHERE is_current=1")], [c])
        # the database itself refuses two current rows
        with self.app.app_context():
            with self.assertRaises(Exception):
                get_db().execute("UPDATE academic_sessions SET is_current = 1 WHERE id = ?", (a,))

    def test_close_reopen_and_closed_cannot_be_current(self):
        a = self.make_session("2025/2026", current=True)
        r = self.post(f"/admin/sessions/{a}/close")
        self.assertIn("closed and is no longer current", r.get_data(as_text=True))
        row = self.q("SELECT is_current, is_closed FROM academic_sessions WHERE id=?", (a,))[0]
        self.assertEqual((row["is_current"], row["is_closed"]), (0, 1))
        r = self.post(f"/admin/sessions/{a}/set-current")
        self.assertIn("is closed. Reopen", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT is_current FROM academic_sessions WHERE id=?", (a,))[0]["is_current"], 0)
        r = self.post(f"/admin/sessions/{a}/edit", {"name": "2025/2026", "start_date": "2025-09-01",
                                                    "end_date": "2026-08-31", "is_current": "on"})
        self.assertIn("closed session cannot be current", r.get_data(as_text=True))
        self.post(f"/admin/sessions/{a}/reopen")
        self.assertIn("is now the current", self.post(f"/admin/sessions/{a}/set-current").get_data(as_text=True))

    def test_previous_sessions_view(self):
        self.make_session("2025/2026", current=True)
        old = self.make_session("2020/2021", current=False, start="2020-09-01", end="2021-07-01")
        closed = self.make_session("2026/2027", current=False, start="2026-12-01", end="2027-07-01")
        self.post(f"/admin/sessions/{closed}/close")
        previous = self.html("/admin/sessions?view=previous").split("<tbody>")[1]
        self.assertIn("2020/2021", previous)
        self.assertIn("2026/2027", previous)
        self.assertNotIn("2025/2026", previous)
        current = self.html("/admin/sessions?view=current").split("<tbody>")[1]
        self.assertIn("2025/2026", current)
        self.assertNotIn("2020/2021", current)

    def test_missing_session_404(self):
        self.assertEqual(self.post("/admin/sessions/999/close", follow=False).status_code, 404)
        self.assertEqual(self.admin.get("/admin/sessions/999/edit").status_code, 404)


# ===========================================================================
class TopicManagement(StageFourBase):
    def setUp(self):
        super().setUp()
        self.sid = self.make_session()

    def create_topic(self, topic_title="IoT Soil Monitoring", publish=False, **extra):
        data = {"title": topic_title, "description": "Build a soil sensor network.", "session_id": str(self.sid)}
        if publish:
            data["publish"] = "on"
        data.update(extra)
        return self.post("/admin/topics/create", data)

    def test_create_draft_publish_and_edit(self):
        r = self.create_topic()
        self.assertIn("saved as a draft", r.get_data(as_text=True))
        t = self.q("SELECT * FROM project_topics")[0]
        self.assertEqual((t["status"], t["session_id"], t["proposed_by"]), ("pending", self.sid, None))
        page = self.html("/admin/topics")
        self.assertIn("Draft", page)
        # a draft is not a "pending approval"
        self.assertRegex(self.html("/admin/"), r"Pending topic approvals</span>\s*<strong class=\"stat-value\">0<")
        r = self.post(f"/admin/topics/{t['id']}/publish")
        self.assertIn("is now published", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "published")
        r = self.post(f"/admin/topics/{t['id']}/edit", {"title": "IoT Soil Monitoring v2",
                      "description": "Updated description text.", "session_id": str(self.sid)})
        self.assertIn("updated", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT title FROM project_topics")[0]["title"], "IoT Soil Monitoring v2")
        detail = self.html(f"/admin/topics/{t['id']}")
        self.assertIn("Updated description text.", detail)

    def test_create_published_directly(self):
        self.assertIn("created and published", self.create_topic(publish=True).get_data(as_text=True))
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "published")

    def test_invalid_topic_inputs_and_duplicates(self):
        for data, msg in (
            ({"title": "abc"}, "at least 5 characters"),
            ({"title": "T" * 250}, "200 characters"),
            ({"description": "short"}, "description of at least 10"),
            ({"session_id": ""}, "valid academic session"),
            ({"session_id": "9999"}, "valid academic session"),
            ({"session_id": "abc"}, "valid academic session"),
        ):
            args = dict(data)
            title = args.pop("title", "Valid Title Here")
            self.assertIn(msg, self.create_topic(title, **args).get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)
        self.create_topic("Unique Topic Name")
        r = self.create_topic("  unique   TOPIC name ")
        self.assertIn("already exists in this session", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 1)

    def test_closed_session_rejected_for_topics(self):
        closed = self.make_session("2019/2020", current=False, start="2019-09-01", end="2020-07-01")
        self.post(f"/admin/sessions/{closed}/close")
        r = self.create_topic("Topic For Closed", session_id=str(closed))
        self.assertIn("is closed", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)

    def test_archive_and_restore_and_availability(self):
        self.create_topic(publish=True)
        tid = self.q("SELECT id FROM project_topics")[0]["id"]
        self.assertIn("IoT Soil Monitoring", self.html("/admin/topics"))
        self.assertIn("archived", self.post(f"/admin/topics/{tid}/archive").get_data(as_text=True))
        self.assertEqual(self.q("SELECT is_archived FROM project_topics")[0]["is_archived"], 1)
        self.assertNotIn("IoT Soil Monitoring", self.html("/admin/topics"))
        self.assertIn("IoT Soil Monitoring", self.html("/admin/topics?archived=archived"))
        # students no longer see it as available
        student = self.login("stu@t.local")
        self.assertRegex(self.html("/student/topics", student), r'Published topics</span>\s*<strong class="stat-value">0<')
        # archived topics cannot be edited or published
        self.assertEqual(self.admin.get(f"/admin/topics/{tid}/edit").status_code, 302)
        self.post(f"/admin/topics/{tid}/restore")
        self.assertEqual(self.q("SELECT is_archived FROM project_topics")[0]["is_archived"], 0)
        self.assertRegex(self.html("/student/topics", student), r'Published topics</span>\s*<strong class="stat-value">1<')

    def test_publish_rules(self):
        self.create_topic(publish=True)
        tid = self.q("SELECT id FROM project_topics")[0]["id"]
        self.assertIn("Only draft topics", self.post(f"/admin/topics/{tid}/publish").get_data(as_text=True))

    def test_student_proposals_visible_with_approval_status(self):
        self.run_sql("INSERT INTO project_topics (title,description,proposed_by,session_id,status) VALUES (?,?,?,?,?)",
                     ("Student Idea One", "desc of idea", self.stu, self.sid, "pending"))
        self.run_sql("INSERT INTO project_topics (title,description,proposed_by,session_id,status,reviewed_by,review_comment) VALUES (?,?,?,?,?,?,?)",
                     ("Student Idea Two", "desc of idea", self.stu2, self.sid, "rejected", self.lect, "Too broad"))
        page = self.html("/admin/topics?source=student")
        for text in ("Student Idea One", "Student Idea Two", "Sam Student", "Pending", "Rejected"):
            self.assertIn(text, page)
        self.assertNotIn("Student Idea Two", self.html("/admin/topics?source=student&status=pending"))
        self.assertIn("Student Idea Two", self.html("/admin/topics?status=rejected"))
        self.assertRegex(self.html("/admin/"), r"Pending topic approvals</span>\s*<strong class=\"stat-value\">1<")
        tid = self.q("SELECT id FROM project_topics WHERE title='Student Idea Two'")[0]["id"]
        detail = self.html(f"/admin/topics/{tid}")
        self.assertIn("Too broad", detail)
        self.assertIn("Dr Lola Lecturer", detail)
        # proposals are view-only for the administrator
        r = self.admin.get(f"/admin/topics/{tid}/edit")
        self.assertEqual(r.status_code, 302)
        self.assertIn(f"/admin/topics/{tid}", r.headers["Location"])
        # student proposal appears on the student's own record
        self.assertIn("Student Idea One", self.html(f"/admin/users/{self.stu}"))

    def test_topic_filters_search_and_session(self):
        self.create_topic("Alpha Network Study", publish=True)
        self.create_topic("Beta Robotics Study")
        self.assertIn("Alpha", self.html("/admin/topics?search=alpha"))
        self.assertNotIn("Beta", self.html("/admin/topics?search=alpha"))
        self.assertIn("Beta", self.html("/admin/topics?status=draft"))
        self.assertNotIn("Beta", self.html("/admin/topics?status=published"))
        self.assertIn("Alpha", self.html(f"/admin/topics?session_id={self.sid}"))
        self.assertIn("No topics found", self.html("/admin/topics?session_id=9999"))
        self.assertIn("No topics found", self.html("/admin/topics?search=%25"))
        self.assertEqual(self.admin.get("/admin/topics?status=bogus&archived=zzz&session_id=abc").status_code, 200)


# ===========================================================================
class SupervisorAssignment(StageFourBase):
    def setUp(self):
        super().setUp()
        self.sid = self.make_session()

    def assign(self, student, lecturer, title=""):
        return self.post("/admin/assignments/assign", {"student_id": str(student), "lecturer_id": str(lecturer), "project_title": title})

    def test_assign_creates_project_and_history(self):
        r = self.assign(self.stu, self.lect, "Smart Farm IoT")
        self.assertIn("Dr Lola Lecturer is now supervising Sam Student", r.get_data(as_text=True))
        project = self.q("SELECT * FROM projects")[0]
        self.assertEqual((project["lecturer_id"], project["student_id"], project["session_id"]), (self.lect, self.stu, self.sid))
        hist = self.q("SELECT * FROM lecturer_assignments")
        self.assertEqual(len(hist), 1)
        self.assertEqual((hist[0]["is_active"], hist[0]["assigned_by"]), (1, self.admin_id))
        page = self.html("/admin/assignments")
        self.assertIn("Smart Farm IoT", page)
        self.assertIn("Dr Lola Lecturer", page)
        # lecturer sees the new student on their dashboard
        lecturer = self.login("lect@t.local")
        self.assertIn("Smart Farm IoT", self.html("/lecturer/", lecturer))

    def test_assign_existing_unsupervised_project(self):
        self.make_project(self.stu, None)
        self.assertIn("is now supervising", self.assign(self.stu, self.lect).get_data(as_text=True))
        self.assertEqual(self.q("SELECT lecturer_id FROM projects")[0]["lecturer_id"], self.lect)
        self.assertEqual(len(self.q("SELECT id FROM projects")), 1)

    def test_validation_errors(self):
        self.assertIn("Select a valid student", self.assign("", self.lect, "Title Here").get_data(as_text=True))
        self.assertIn("Select a valid lecturer", self.assign(self.stu, "", "Title Here").get_data(as_text=True))
        self.assertIn("Select a valid lecturer", self.assign(self.stu, 99999, "Title Here").get_data(as_text=True))
        self.assertIn("Select a valid student", self.assign(self.lect, self.lect2, "Title Here").get_data(as_text=True))
        self.assertIn("Select a valid lecturer", self.assign(self.stu, self.stu2, "Title Here").get_data(as_text=True))
        self.assertIn("200 characters", self.assign(self.stu, self.lect, "T" * 250).get_data(as_text=True))
        self.assertIn("at least 5 characters", self.assign(self.stu, self.lect, "abc").get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM projects")[0]["n"], 0)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM lecturer_assignments")[0]["n"], 0)

    def test_inactive_lecturer_and_student_cannot_be_assigned(self):
        self.post(f"/admin/users/{self.lect}/toggle")
        text = self.assign(self.stu, self.lect, "Title Here").get_data(as_text=True)
        self.assertIn("deactivated and cannot be assigned", text)
        self.post(f"/admin/users/{self.stu2}/toggle")
        self.assertIn("account is deactivated", self.assign(self.stu2, self.lect2, "Title Here").get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM projects")[0]["n"], 0)
        # inactive lecturer is not offered in the form
        page = self.html("/admin/assignments")
        form = page.split('id="lecturer_id_form"')[1].split("</select>")[0]
        self.assertNotIn("Dr Lola Lecturer", form)
        self.assertIn("Dr Bayo Second", form)

    def test_duplicate_and_conflicting_assignments_prevented(self):
        self.assign(self.stu, self.lect, "Smart Farm IoT")
        dup = self.assign(self.stu, self.lect).get_data(as_text=True)
        self.assertIn("already supervising", dup)
        conflict = self.assign(self.stu, self.lect2).get_data(as_text=True)
        self.assertIn("already supervised by Dr Lola Lecturer", conflict)
        self.assertEqual(self.q("SELECT lecturer_id FROM projects")[0]["lecturer_id"], self.lect)
        self.assertEqual(len(self.q("SELECT id FROM lecturer_assignments")), 1)
        # the database enforces a single active assignment per project
        with self.app.app_context():
            with self.assertRaises(Exception):
                get_db().execute("INSERT INTO lecturer_assignments (project_id, lecturer_id, is_active) VALUES (1, ?, 1)", (self.lect2,))

    def test_change_assignment_keeps_history(self):
        self.assign(self.stu, self.lect, "Smart Farm IoT")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        page = self.html(f"/admin/assignments/{pid}/change")
        select = page.split('id="lecturer_id"')[1].split("</select>")[0]
        self.assertIn("Dr Bayo Second", select)
        self.assertNotIn("Dr Lola Lecturer", select)
        r = self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)})
        self.assertIn("changed to Dr Bayo Second", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT lecturer_id FROM projects")[0]["lecturer_id"], self.lect2)
        rows = self.q("SELECT lecturer_id, is_active FROM lecturer_assignments ORDER BY id")
        self.assertEqual([(x["lecturer_id"], x["is_active"]) for x in rows], [(self.lect, 0), (self.lect2, 1)])
        # lecturer views follow the change
        self.assertNotIn("Smart Farm IoT", self.html("/lecturer/", self.login("lect@t.local")))
        self.assertIn("Smart Farm IoT", self.html("/lecturer/", self.login("lect2@t.local")))
        self.assertIn("Replaced", self.html(f"/admin/projects/{pid}"))

    def test_change_validation(self):
        self.assign(self.stu, self.lect, "Smart Farm IoT")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        same = self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect)}).get_data(as_text=True)
        self.assertIn("already the supervisor", same)
        self.assertIn("Select a valid lecturer", self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": ""}).get_data(as_text=True))
        self.post(f"/admin/users/{self.lect2}/toggle")
        self.assertIn("deactivated and cannot be assigned", self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)}).get_data(as_text=True))
        self.assertEqual(self.q("SELECT lecturer_id FROM projects")[0]["lecturer_id"], self.lect)
        self.run_sql("UPDATE projects SET status='completed'")
        self.post(f"/admin/users/{self.lect2}/toggle")
        self.assertIn("completed project", self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)}).get_data(as_text=True))
        self.assertEqual(self.admin.get("/admin/assignments/9999/change").status_code, 404)
        # change on a project with no supervisor is refused
        other = self.make_project(self.stu2, None)
        self.assertIn("no supervisor yet", self.post(f"/admin/assignments/{other}/change", {"lecturer_id": str(self.lect2)}).get_data(as_text=True))

    def test_view_assignments_and_lecturer_students(self):
        self.assign(self.stu, self.lect, "Smart Farm IoT")
        self.assign(self.stu2, self.lect2, "Drone Survey")
        by_lecturer = self.html(f"/admin/assignments?lecturer_id={self.lect}")
        table = by_lecturer.split('id="assignments"')[1]
        self.assertIn("Smart Farm IoT", table)
        self.assertNotIn("Drone Survey", table)
        detail = self.html(f"/admin/users/{self.lect}")
        self.assertIn("Sam Student", detail)
        self.assertNotIn("Tola Student", detail)

    def test_assignment_filters_and_inactive_supervisor_flag(self):
        self.assign(self.stu, self.lect, "Smart Farm IoT")
        self.run_sql("INSERT INTO projects (title, student_id, session_id) VALUES ('Loose Project', ?, ?)", (self.stu2, self.sid))
        un = self.html("/admin/assignments?state=unassigned").split('id="assignments"')[1]
        self.assertIn("Loose Project", un)
        self.assertNotIn("Smart Farm IoT", un)
        asg = self.html("/admin/assignments?state=assigned").split('id="assignments"')[1]
        self.assertIn("Smart Farm IoT", asg)
        self.post(f"/admin/users/{self.lect}/toggle")
        inactive = self.html("/admin/assignments?state=inactive").split('id="assignments"')[1]
        self.assertIn("Smart Farm IoT", inactive)
        self.assertIn("Inactive", inactive)
        self.assertEqual(self.admin.get("/admin/assignments?state=zzz&lecturer_id=abc&session_id=x").status_code, 200)


# ===========================================================================
class DeadlinesAndMilestones(StageFourBase):
    def setUp(self):
        super().setUp()
        self.sid = self.make_session()
        self.p1 = self.make_project(self.stu, self.lect, self.sid)
        self.p2 = self.make_project(self.stu2, self.lect2, self.sid, title="Drone Survey")

    def create(self, **data):
        base = {"scope": "project", "project_id": str(self.p1), "title": "Chapter One",
                "description": "First draft", "due_date": FUTURE}
        base.update(data)
        return self.post("/admin/deadlines/create", base)

    def test_create_for_project_and_edit(self):
        self.assertIn("created for Sam Student", self.create().get_data(as_text=True))
        m = self.q("SELECT * FROM milestones")[0]
        self.assertEqual((m["project_id"], m["title"], m["description"], m["due_date"], m["status"]),
                         (self.p1, "Chapter One", "First draft", FUTURE, "pending"))
        self.assertIn("Chapter One", self.html("/admin/deadlines"))
        r = self.post(f"/admin/deadlines/{m['id']}/edit", {"title": "Chapter 1 final", "description": "",
                      "due_date": PAST, "status": "completed"})
        self.assertIn("updated", r.get_data(as_text=True))
        m = self.q("SELECT * FROM milestones")[0]
        self.assertEqual((m["title"], m["due_date"], m["status"], m["description"]), ("Chapter 1 final", PAST, "completed", None))
        self.assertIn("Chapter 1 final", self.html(f"/admin/projects/{self.p1}"))

    def test_create_for_whole_session_skips_duplicates_and_completed(self):
        self.run_sql("UPDATE projects SET status='completed' WHERE id=?", (self.p2,))
        r = self.post("/admin/deadlines/create", {"scope": "session", "session_id": str(self.sid),
                      "title": "Proposal", "due_date": FUTURE})
        self.assertIn("created for 1 project(s)", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT project_id FROM milestones")[0]["project_id"], self.p1)
        r = self.post("/admin/deadlines/create", {"scope": "session", "session_id": str(self.sid),
                      "title": "Proposal", "due_date": FUTURE})
        self.assertIn("already had it and were skipped", r.get_data(as_text=True))
        self.assertEqual(len(self.q("SELECT id FROM milestones")), 1)

    def test_invalid_milestone_inputs(self):
        for data, msg in (
            ({"title": "ab"}, "at least 3 characters"),
            ({"title": "T" * 200}, "150 characters"),
            ({"due_date": "31-12-2026"}, "valid due date"),
            ({"due_date": ""}, "valid due date"),
            ({"description": "d" * 1200}, "1000 characters"),
            ({"project_id": ""}, "valid project"),
            ({"project_id": "9999"}, "valid project"),
            ({"scope": "everyone"}, "one project or a session"),
            ({"scope": "session", "session_id": ""}, "valid academic session"),
            ({"scope": "session", "session_id": "9999"}, "valid academic session"),
        ):
            self.assertIn(msg, self.create(**data).get_data(as_text=True), data)
        self.assertEqual(len(self.q("SELECT id FROM milestones")), 0)

    def test_duplicate_milestone_name_rejected(self):
        self.create()
        self.assertIn("already has a milestone with that name", self.create(title="chapter one").get_data(as_text=True))
        self.create(title="Chapter Two")
        mid = self.q("SELECT id FROM milestones WHERE title='Chapter Two'")[0]["id"]
        r = self.post(f"/admin/deadlines/{mid}/edit", {"title": "CHAPTER ONE", "due_date": FUTURE, "status": "pending"})
        self.assertIn("already has a milestone", r.get_data(as_text=True))
        r = self.post(f"/admin/deadlines/{mid}/edit", {"title": "Chapter Two", "due_date": "nope", "status": "pending"})
        self.assertIn("valid due date", r.get_data(as_text=True))
        r = self.post(f"/admin/deadlines/{mid}/edit", {"title": "Chapter Two", "due_date": FUTURE, "status": "weird"})
        self.assertIn("valid milestone status", r.get_data(as_text=True))
        self.assertEqual(self.admin.get("/admin/deadlines/9999/edit").status_code, 404)

    def test_completed_project_and_closed_session_rejected(self):
        self.run_sql("UPDATE projects SET status='completed' WHERE id=?", (self.p2,))
        r = self.create(project_id=str(self.p2))
        self.assertIn("completed project", r.get_data(as_text=True))
        self.post(f"/admin/sessions/{self.sid}/close")
        r = self.post("/admin/deadlines/create", {"scope": "session", "session_id": str(self.sid),
                      "title": "Late One", "due_date": FUTURE})
        self.assertIn("is closed", r.get_data(as_text=True))

    def test_overdue_milestones_view(self):
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p1, "Past pending", PAST, "pending"))
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p1, "Past done", PAST, "completed"))
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p2, "Future one", FUTURE, "pending"))
        overdue = self.html("/admin/deadlines?status=overdue")
        self.assertIn("Past pending", overdue)
        self.assertIn("Overdue 10 days", overdue)
        self.assertNotIn("Past done", overdue)
        self.assertNotIn("Future one", overdue)
        self.assertRegex(self.html("/admin/deadlines"), r"Overdue</span>\s*<strong class=\"stat-value\">1<")
        self.assertIn("Future one", self.html("/admin/deadlines?status=upcoming"))
        self.assertNotIn("Future one", self.html("/admin/deadlines?status=completed"))
        self.assertIn("Past done", self.html("/admin/deadlines?status=completed"))
        self.assertIn("Drone", self.html("/admin/deadlines?search=drone"))
        self.assertNotIn("Future one", self.html("/admin/deadlines?search=Sam"))
        self.assertIn("No milestones found", self.html("/admin/deadlines?search=%25"))

    def test_no_overdue_empty_state(self):
        self.assertIn("No overdue milestones", self.html("/admin/deadlines?status=overdue"))


# ===========================================================================
class ProjectMonitoring(StageFourBase):
    def setUp(self):
        super().setUp()
        self.s1 = self.make_session("2025/2026", current=True)
        self.s2 = self.make_session("2024/2025", current=False, start="2024-09-01", end="2025-08-31")
        self.p1 = self.make_project(self.stu, self.lect, self.s1, "active", "Smart Farm IoT")
        self.p2 = self.make_project(self.stu2, self.lect2, self.s2, "completed", "Drone Survey")
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p1, "M1", PAST, "completed"))
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p1, "M2", FUTURE, "pending"))
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p1, "M3", PAST, "pending"))
        self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (self.p1, "M4", FUTURE, "pending"))
        self.run_sql("INSERT INTO project_topics (title,description,proposed_by,session_id,status) VALUES ('T','dddddddddd',?,?,'approved')", (self.stu, self.s1))
        self.run_sql("INSERT INTO submissions (project_id,student_id,document_type,original_name,stored_name,status) VALUES (?,?,?,?,?,?)", (self.p1, self.stu, "Chapter One", "c1.pdf", "x", "revision_requested"))

    def test_list_shows_progress_topic_and_submission_status(self):
        page = self.html("/admin/projects")
        self.assertIn("Smart Farm IoT", page)
        self.assertIn("Drone Survey", page)
        self.assertIn("25%", page)                      # 1 of 4 milestones
        self.assertIn("1/4 milestones", page)
        self.assertIn("1 overdue", page)
        self.assertIn("Approved", page)                 # topic status
        self.assertIn("Revision Requested", page)       # submission status
        self.assertIn("Nothing submitted", page)

    def test_filters_by_session_student_lecturer_status(self):
        def names(query):
            page = self.html("/admin/projects" + query)
            return ("Smart Farm IoT" in page, "Drone Survey" in page)
        self.assertEqual(names(f"?session_id={self.s1}"), (True, False))
        self.assertEqual(names(f"?session_id={self.s2}"), (False, True))
        self.assertEqual(names("?student=tola"), (False, True))
        self.assertEqual(names("?student=M1"), (True, False))
        self.assertEqual(names(f"?lecturer_id={self.lect}"), (True, False))
        self.assertEqual(names(f"?lecturer_id={self.lect2}"), (False, True))
        self.assertEqual(names("?status=completed"), (False, True))
        self.assertEqual(names("?status=active"), (True, False))
        self.assertEqual(names("?topic_status=approved"), (True, False))
        self.assertEqual(names("?topic_status=none"), (False, True))
        self.assertEqual(names("?submission_status=revision_requested"), (True, False))
        self.assertEqual(names("?submission_status=none"), (False, True))
        self.assertEqual(names(f"?session_id={self.s1}&status=completed"), (False, False))
        self.assertIn("No projects match these filters", self.html(f"/admin/projects?session_id={self.s1}&status=completed"))
        self.run_sql("UPDATE projects SET lecturer_id = NULL WHERE id = ?", (self.p2,))
        self.assertEqual(names("?lecturer_id=none"), (False, True))
        # invalid filter values never cause an error
        self.assertEqual(self.admin.get("/admin/projects?status=x&session_id=abc&lecturer_id=' OR 1=1--").status_code, 200)

    def test_project_detail(self):
        page = self.html(f"/admin/projects/{self.p1}")
        for text in ("Smart Farm IoT", "Dr Lola Lecturer", "25%", "M3", "Overdue", "Chapter One", "c1.pdf", "Revision Requested"):
            self.assertIn(text, page)
        self.assertEqual(self.admin.get("/admin/projects/9999").status_code, 404)

    def test_update_project_status(self):
        self.assertIn("changed to completed", self.post(f"/admin/projects/{self.p1}/status", {"status": "completed"}).get_data(as_text=True))
        self.assertEqual(self.q("SELECT status FROM projects WHERE id=?", (self.p1,))[0]["status"], "completed")
        self.assertIn("valid project status", self.post(f"/admin/projects/{self.p1}/status", {"status": "bogus"}).get_data(as_text=True))
        self.assertIn("already has that status", self.post(f"/admin/projects/{self.p1}/status", {"status": "completed"}).get_data(as_text=True))

    def test_student_detail_shows_project_information(self):
        page = self.html(f"/admin/users/{self.stu}")
        for text in ("Smart Farm IoT", "Dr Lola Lecturer", "25%", "1 of 4 milestones", "Approved", "Revision Requested"):
            self.assertIn(text, page)


# ===========================================================================
class AccessControl(StageFourBase):
    GET_PATHS = [
        "/admin/users", "/admin/users/1", "/admin/users/create", "/admin/users/1/edit",
        "/admin/sessions", "/admin/sessions/create", "/admin/sessions/1/edit",
        "/admin/topics", "/admin/topics/create", "/admin/topics/1", "/admin/topics/1/edit",
        "/admin/projects", "/admin/projects/1",
        "/admin/assignments", "/admin/assignments/1/change",
        "/admin/deadlines", "/admin/deadlines/create", "/admin/deadlines/1/edit",
    ]
    POST_PATHS = [
        "/admin/users/create", "/admin/users/1/edit", "/admin/users/4/toggle",
        "/admin/sessions/create", "/admin/sessions/1/edit", "/admin/sessions/1/set-current",
        "/admin/sessions/1/close", "/admin/sessions/1/reopen",
        "/admin/topics/create", "/admin/topics/1/edit", "/admin/topics/1/publish",
        "/admin/topics/1/archive", "/admin/topics/1/restore",
        "/admin/projects/1/status", "/admin/assignments/assign", "/admin/assignments/1/change",
        "/admin/deadlines/create", "/admin/deadlines/1/edit",
    ]

    def test_anonymous_users_are_redirected_to_login(self):
        client = self.app.test_client()
        for path in self.GET_PATHS:
            r = client.get(path)
            self.assertEqual(r.status_code, 302, path)
            self.assertIn("/login", r.headers["Location"], path)
        for path in self.POST_PATHS:
            r = self.post(path, client=client, follow=False)
            self.assertEqual(r.status_code, 302, path)
            self.assertIn("/login", r.headers["Location"], path)

    def test_lecturers_and_students_are_blocked_and_nothing_changes(self):
        self.make_session()
        self.make_project(self.stu, None)
        for email, home in (("lect@t.local", "/lecturer"), ("stu@t.local", "/student")):
            client = self.login(email)
            for path in self.GET_PATHS:
                r = client.get(path)
                self.assertEqual(r.status_code, 302, (email, path))
                self.assertTrue(r.headers["Location"].startswith(home), (email, path))
            for path in self.POST_PATHS:
                r = self.post(path, {"student_id": str(self.stu), "lecturer_id": str(self.lect2),
                                     "project_title": "Hacked Title", "title": "Hacked Title",
                                     "status": "completed", "full_name": "Hacker"},
                              client=client, follow=False)
                self.assertEqual(r.status_code, 302, (email, path))
                self.assertTrue(r.headers["Location"].startswith(home), (email, path))
        self.assertIsNone(self.q("SELECT lecturer_id FROM projects")[0]["lecturer_id"])
        self.assertEqual(self.q("SELECT status FROM projects")[0]["status"], "active")
        self.assertTrue(self.q("SELECT is_active FROM users WHERE id=?", (self.stu,))[0]["is_active"])
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM milestones")[0]["n"], 0)

    def test_post_without_csrf_token_is_rejected(self):
        for path in ("/admin/assignments/assign", "/admin/topics/create", "/admin/deadlines/create",
                     f"/admin/users/{self.stu}/toggle", "/admin/sessions/1/close"):
            r = self.admin.post(path, data={})
            self.assertEqual(r.status_code, 400, path)
        self.assertTrue(self.q("SELECT is_active FROM users WHERE id=?", (self.stu,))[0]["is_active"])

    def test_all_new_pages_render_for_admin_with_empty_database(self):
        for path in ("/admin/users?role=student", "/admin/users?role=lecturer", "/admin/sessions",
                     "/admin/topics", "/admin/projects", "/admin/assignments", "/admin/deadlines",
                     "/admin/topics/create", "/admin/deadlines/create"):
            page = self.html(path)
            self.assertIn('class="sidebar"', page, path)
            self.assertIn("csrf_token" if "create" in path else "sidebar", page)

    def test_no_external_assets_on_new_pages(self):
        self.make_session()
        for path in ("/admin/topics", "/admin/projects", "/admin/assignments", "/admin/deadlines", "/admin/sessions"):
            page = self.html(path)
            self.assertNotIn("http://", page)
            self.assertNotIn("https://", page)

    def test_existing_database_is_migrated(self):
        """An older database without the Stage 4 columns upgrades in place."""
        import sqlite3
        from database import init_db
        path = os.path.join(self.temp_dir.name, "old.db")
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, password_hash TEXT, role TEXT,
                                matric_no TEXT, staff_no TEXT, department TEXT, level TEXT, phone TEXT,
                                is_active INTEGER DEFAULT 1, must_change_password INTEGER DEFAULT 0,
                                created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE academic_sessions (id INTEGER PRIMARY KEY, name TEXT, start_date TEXT, end_date TEXT,
                                is_current INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE project_topics (id INTEGER PRIMARY KEY, title TEXT, description TEXT, session_id INTEGER,
                                proposed_by INTEGER, reviewed_by INTEGER, status TEXT DEFAULT 'pending',
                                review_comment TEXT, reviewed_at TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO academic_sessions (name,start_date,end_date,is_current) VALUES ('Old','2020-01-01','2020-12-31',1);
        """)
        con.commit(); con.close()
        app = create_app({"TESTING": True, "DATABASE": path, "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "u2"),
                          "SECRET_KEY": "k"})
        with app.app_context():
            db = get_db()
            self.assertIn("is_closed", [r["name"] for r in db.execute("PRAGMA table_info(academic_sessions)")])
            self.assertIn("is_archived", [r["name"] for r in db.execute("PRAGMA table_info(project_topics)")])
            self.assertEqual(db.execute("SELECT is_closed FROM academic_sessions").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
