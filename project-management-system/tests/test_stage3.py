"""Automated checks for Stage 3: role dashboards and shared navigation."""

import os
import re
import tempfile
import unittest

from app import create_app
from database import get_db
from models import create_user

ADMIN_NAV = [
    "Dashboard", "Students", "Lecturers", "Academic Sessions",
    "Project Topics", "Projects", "Supervisor Assignments", "Deadlines",
    "Reports",
]
LECTURER_NAV = [
    "Dashboard", "My Students", "My Projects", "Topic Reviews",
    "Submissions", "Feedback", "Notifications",
]
STUDENT_NAV = [
    "Dashboard", "Available Topics", "Propose Topic", "My Project",
    "Submit Documents", "Submission History", "Feedback", "Notifications",
]

LINK = re.compile(
    r'<a href="([^"]+)"\s+class="sidebar-link[^"]*"[^>]*>\s*'
    r'<svg.*?</svg>\s*<span>([^<]+)</span>',
    re.S,
)


def nav_of(html):
    return [(label.strip(), href) for href, label in LINK.findall(html)]


class StageThreeTestCase(unittest.TestCase):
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
            self.lect_id = create_user("Dr Lola Lecturer", "lect@t.local", self.PASSWORD, "lecturer", staff_no="S1", department="CSC")
            self.lect2_id = create_user("Dr Other Lecturer", "lect2@t.local", self.PASSWORD, "lecturer", staff_no="S2", department="CSC")
            self.stu_id = create_user("Sam Student", "stu@t.local", self.PASSWORD, "student", matric_no="M1", department="CSC", level="400")

    def client_for(self, email):
        client = self.app.test_client()
        client.get("/")
        with client.session_transaction() as s:
            token = s["csrf_token"]
        response = client.post(
            "/login",
            data={"csrf_token": token, "email": email, "password": self.PASSWORD},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        return client, response.get_data(as_text=True)

    def seed(self):
        """Populate every table the dashboards read from."""
        with self.app.app_context():
            db = get_db()
            db.execute("INSERT INTO academic_sessions (name,start_date,end_date,is_current) VALUES ('2025/2026','2025-09-01','2026-08-31',1)")
            db.execute("INSERT INTO project_topics (title,description,proposed_by,status) VALUES ('Pending Topic A','d',?, 'pending')", (self.stu_id,))
            db.execute("INSERT INTO project_topics (title,description,status) VALUES ('Published Topic','d','published')")
            db.execute("INSERT INTO projects (title,description,student_id,lecturer_id,session_id,status) VALUES ('Smart Farm IoT','desc',?,?,1,'active')", (self.stu_id, self.lect_id))
            db.execute("INSERT INTO milestones (project_id,title,due_date,status) VALUES (1,'Done one','2025-10-01','completed')")
            db.execute("INSERT INTO milestones (project_id,title,due_date,status) VALUES (1,'Future chapter','2999-01-01','pending')")
            db.execute("INSERT INTO milestones (project_id,title,due_date,status) VALUES (1,'Past pending','2000-01-01','pending')")
            db.execute("INSERT INTO submissions (project_id,student_id,document_type,original_name,stored_name,status) VALUES (1,?,'Chapter One','a.pdf','x1','submitted')", (self.stu_id,))
            db.execute("INSERT INTO notifications (user_id,title,message) VALUES (?, 'Hi','There')", (self.stu_id,))
            db.commit()

    # ------------------------------------------------------------------
    # Navigation per role
    # ------------------------------------------------------------------
    def test_admin_sees_admin_dashboard_and_exact_navigation(self):
        client, html = self.client_for("admin@t.local")
        self.assertIn("Administrator dashboard", html)
        self.assertEqual([l for l, _ in nav_of(html)], ADMIN_NAV)
        self.assertIn("Logout", html)
        self.assertIn('action="/logout"', html)
        self.assertIn("Ada Admin", html)
        self.assertIn("Admin", html)

    def test_lecturer_sees_lecturer_dashboard_and_exact_navigation(self):
        client, html = self.client_for("lect@t.local")
        self.assertIn("Welcome, Dr Lola Lecturer", html)
        self.assertEqual([l for l, _ in nav_of(html)], LECTURER_NAV)
        self.assertIn("Logout", html)

    def test_student_sees_student_dashboard_and_exact_navigation(self):
        client, html = self.client_for("stu@t.local")
        self.assertIn("Welcome, Sam Student", html)
        self.assertEqual([l for l, _ in nav_of(html)], STUDENT_NAV)
        self.assertIn("Logout", html)

    def test_navigation_has_no_links_from_other_roles(self):
        for email, own, others in (
            ("admin@t.local", "/admin", ("/lecturer", "/student")),
            ("lect@t.local", "/lecturer", ("/admin", "/student")),
            ("stu@t.local", "/student", ("/admin", "/lecturer")),
        ):
            client, html = self.client_for(email)
            for _, href in nav_of(html):
                self.assertTrue(href.startswith(own), (email, href))
                for other in others:
                    self.assertFalse(href.startswith(other), (email, href))

    def test_every_navigation_link_resolves_for_its_role(self):
        for email in ("admin@t.local", "lect@t.local", "stu@t.local"):
            client, html = self.client_for(email)
            links = nav_of(html)
            self.assertTrue(links)
            for label, href in links:
                response = client.get(href)
                self.assertEqual(response.status_code, 200, (email, label, href))
                page = response.get_data(as_text=True)
                # The shared shell, header and logout appear on every page.
                self.assertIn('class="sidebar"', page)
                self.assertIn('class="topbar"', page)
                self.assertIn("Logout", page)
                # The visited link is the one marked active.
                active = re.findall(r'class="sidebar-link active"', page)
                self.assertEqual(len(active), 1, (email, label, href))

    def test_students_and_lecturers_links_highlight_separately(self):
        client, _ = self.client_for("admin@t.local")
        page = client.get("/admin/users?role=student").get_data(as_text=True)
        self.assertRegex(page, r'class="sidebar-link active"[^>]*>\s*<svg.*?</svg>\s*<span>Students</span>')
        page = client.get("/admin/users?role=lecturer").get_data(as_text=True)
        self.assertRegex(page, r'class="sidebar-link active"[^>]*>\s*<svg.*?</svg>\s*<span>Lecturers</span>')

    # ------------------------------------------------------------------
    # Access control
    # ------------------------------------------------------------------
    def test_users_cannot_open_another_roles_pages(self):
        paths = {
            "admin": ["/admin/", "/admin/topics", "/admin/projects", "/admin/users"],
            "lecturer": ["/lecturer/", "/lecturer/students", "/lecturer/submissions"],
            "student": ["/student/", "/student/topics", "/student/project"],
        }
        accounts = {"admin": "admin@t.local", "lecturer": "lect@t.local", "student": "stu@t.local"}
        for role, email in accounts.items():
            client, _ = self.client_for(email)
            for other, other_paths in paths.items():
                if other == role:
                    continue
                for path in other_paths:
                    response = client.get(path)
                    self.assertEqual(response.status_code, 302, (role, path))
                    self.assertTrue(
                        response.headers["Location"].startswith(f"/{role}"),
                        (role, path, response.headers["Location"]),
                    )

    def test_anonymous_users_are_sent_to_login(self):
        client = self.app.test_client()
        for path in ("/admin/", "/lecturer/", "/student/", "/admin/topics",
                     "/lecturer/students", "/student/topics", "/student/notifications"):
            response = client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/login", response.headers["Location"], path)

    def test_temporary_password_hides_navigation(self):
        with self.app.app_context():
            create_user("New Stu", "new@t.local", self.PASSWORD, "student",
                        matric_no="M9", department="CSC", level="400",
                        must_change_password=True)
        client, html = self.client_for("new@t.local")
        self.assertEqual(nav_of(html), [])
        self.assertIn("Change", html)
        self.assertIn("Logout", html)

    # ------------------------------------------------------------------
    # Real database values
    # ------------------------------------------------------------------
    def test_admin_dashboard_shows_database_values(self):
        self.seed()
        client, html = self.client_for("admin@t.local")
        def stat(label):
            m = re.search(re.escape(label) + r'</span>\s*<strong class="stat-(?:value|text)">([^<]*)<', html)
            self.assertIsNotNone(m, label)
            return m.group(1).strip()
        self.assertEqual(stat("Total students"), "1")
        self.assertEqual(stat("Total lecturers"), "2")
        self.assertEqual(stat("Total projects"), "1")
        self.assertEqual(stat("Pending topic approvals"), "1")
        self.assertEqual(stat("Pending submissions"), "1")
        self.assertEqual(stat("Active academic session"), "2025/2026")
        self.assertIn("Pending Topic A", html)

    def test_admin_dashboard_counts_change_with_data(self):
        client, html = self.client_for("admin@t.local")
        self.assertIn("No active academic session", html)
        with self.app.app_context():
            create_user("Another", "s2@t.local", self.PASSWORD, "student",
                        matric_no="M2", department="CSC", level="300")
        html = client.get("/admin/").get_data(as_text=True)
        self.assertRegex(html, r'Total students</span>\s*<strong class="stat-value">2<')

    def test_lecturer_dashboard_shows_only_own_data(self):
        self.seed()
        client, html = self.client_for("lect@t.local")
        def stat(label):
            m = re.search(re.escape(label) + r'</span>\s*<strong class="stat-value">(\d+)<', html)
            self.assertIsNotNone(m, label)
            return int(m.group(1))
        self.assertEqual(stat("Assigned students"), 1)
        self.assertEqual(stat("Assigned projects"), 1)
        self.assertEqual(stat("Pending topic reviews"), 1)
        self.assertEqual(stat("Pending document reviews"), 1)
        self.assertEqual(stat("Upcoming deadlines"), 1)
        self.assertIn("Smart Farm IoT", html)
        self.assertIn("Future chapter", html)
        self.assertNotIn("Past pending", html)

        # A different lecturer sees none of it.
        client2, html2 = self.client_for("lect2@t.local")
        self.assertNotIn("Smart Farm IoT", html2)
        self.assertIn("No projects assigned yet", html2)
        self.assertIn("No topics are waiting for your review", html2)
        self.assertIn("No documents are waiting for your review", html2)
        self.assertIn("No upcoming deadlines", html2)

    def test_student_dashboard_shows_database_values(self):
        self.seed()
        client, html = self.client_for("stu@t.local")
        self.assertIn("Smart Farm IoT", html)
        self.assertIn("Dr Lola Lecturer", html)
        self.assertIn("Pending", html)            # topic approval status
        self.assertIn("Submitted", html)          # submission status
        self.assertIn("Future chapter", html)     # upcoming deadline
        self.assertNotIn("Past pending", html.split("Upcoming deadlines")[-1].split("Latest feedback")[0])
        # 1 of 3 milestones complete -> 33 %
        self.assertIn("33%", html)
        self.assertIn("1 of 3 milestones completed", html)

    def test_unread_notification_count_in_shell(self):
        self.seed()
        client, html = self.client_for("stu@t.local")
        self.assertIn('class="count-pill"', html)

    # ------------------------------------------------------------------
    # Empty states
    # ------------------------------------------------------------------
    def test_student_empty_state(self):
        client, html = self.client_for("stu@t.local")
        self.assertIn("Your project is not set up yet", html)
        self.assertIn("No project yet", html)
        self.assertIn("Not assigned", html)
        self.assertIn("No topic yet", html)
        self.assertIn("Nothing submitted", html)
        self.assertIn("You have no upcoming deadlines", html)
        self.assertIn("You have not received feedback yet", html)
        self.assertIn("0%", html)

    def test_admin_empty_state(self):
        client, html = self.client_for("admin@t.local")
        self.assertIn("No topics are waiting for approval", html)
        self.assertIn("No submissions are waiting for review", html)
        self.assertIn("None set", html)

    def test_lecturer_empty_state(self):
        client, html = self.client_for("lect@t.local")
        self.assertIn("No projects assigned yet", html)

    # ------------------------------------------------------------------
    # Shared interface
    # ------------------------------------------------------------------
    def test_shared_shell_elements_on_every_dashboard(self):
        for email in ("admin@t.local", "lect@t.local", "stu@t.local"):
            client, html = self.client_for(email)
            for marker in ('class="sidebar"', 'class="topbar"', 'class="app-main"',
                           'class="sidebar-toggle"', 'class="sidebar-overlay"',
                           'name="viewport"', "Welcome back"):
                self.assertIn(marker, html, (email, marker))

    def test_flash_messages_render_in_shell(self):
        client, html = self.client_for("admin@t.local")
        self.assertIn('class="app-flash"', html)
        self.assertIn("Welcome back, Ada Admin.", html)

    def test_no_bootstrap_or_external_assets(self):
        client, html = self.client_for("admin@t.local")
        self.assertNotIn("bootstrap", html.lower())
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_logout_works_from_shell(self):
        client, _ = self.client_for("stu@t.local")
        with client.session_transaction() as s:
            token = s["csrf_token"]
        response = client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
        self.assertIn("You have been logged out", response.get_data(as_text=True))
        self.assertEqual(client.get("/student/").status_code, 302)


if __name__ == "__main__":
    unittest.main()
