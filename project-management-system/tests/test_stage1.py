"""Automated checks for the Stage 1 foundation."""

import os
import tempfile
import unittest

from werkzeug.security import check_password_hash

from app import create_app
from models import (
    create_user,
    get_current_session,
    get_user_by_email,
    get_user_by_id,
    list_sessions,
)


class StageOneTestCase(unittest.TestCase):
    ADMIN_EMAIL = "admin@test.local"
    ADMIN_PASSWORD = "TestAdmin123"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
                "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "uploads"),
                "SECRET_KEY": "test-secret-key",
            }
        )
        with self.app.app_context():
            create_user(
                full_name="Test Administrator",
                email=self.ADMIN_EMAIL,
                password=self.ADMIN_PASSWORD,
                role="admin",
                department="ICT",
            )
        self.client = self.app.test_client()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def csrf(self, client=None):
        client = client or self.client
        client.get("/")
        with client.session_transaction() as session:
            return session["csrf_token"]

    def login(self, email, password, client=None):
        client = client or self.client
        token = self.csrf(client)
        return client.post(
            "/login",
            data={
                "csrf_token": token,
                "email": email,
                "password": password,
            },
            follow_redirects=True,
        )

    def logout(self, client=None):
        client = client or self.client
        token = self.csrf(client)
        return client.post(
            "/logout",
            data={"csrf_token": token},
            follow_redirects=True,
        )

    def create_direct_user(self, role="student", email=None, password="UserPass123"):
        email = email or f"{role}@test.local"
        with self.app.app_context():
            user_id = create_user(
                full_name=f"Test {role.title()}",
                email=email,
                password=password,
                role=role,
                matric_no="2021/0001" if role == "student" else None,
                staff_no="STAFF/001" if role == "lecturer" else None,
                department="Computer Science",
                level="400" if role == "student" else None,
            )
        return user_id

    def valid_student_form(self, token, **overrides):
        data = {
            "csrf_token": token,
            "role": "student",
            "full_name": "Ada Student",
            "email": "ada@student.funaab.edu.ng",
            "matric_no": "2021/1234",
            "department": "Computer Science",
            "level": "400",
            "phone": "08012345678",
            "password": "Student123",
            "confirm_password": "Student123",
        }
        data.update(overrides)
        return data

    # ------------------------------------------------------------------
    # Public pages and authentication
    # ------------------------------------------------------------------
    def test_landing_page_and_login_protection(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Manage final-year projects", response.data)

        for path in ("/admin/", "/lecturer/", "/student/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login", response.headers["Location"])

    def test_login_rejects_invalid_password(self):
        response = self.login(self.ADMIN_EMAIL, "wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Invalid email address or password", response.data)

    def test_admin_can_log_in_and_see_real_dashboard(self):
        response = self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Administrator dashboard", response.data)
        self.assertIn(b"0", response.data)  # real initial totals, not fake data

        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 200)

    def test_csrf_token_is_required(self):
        response = self.client.post(
            "/login", data={"email": self.ADMIN_EMAIL, "password": self.ADMIN_PASSWORD}
        )
        self.assertEqual(response.status_code, 400)

    # ------------------------------------------------------------------
    # Administrator account management
    # ------------------------------------------------------------------
    def test_admin_creates_student_and_lecturer_with_hashed_passwords(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/admin/users/create?role=student",
            data=self.valid_student_form(token),
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Student account created", response.data)

        response = self.client.post(
            "/admin/users/create?role=lecturer",
            data={
                "csrf_token": token,
                "role": "lecturer",
                "full_name": "Dr Bola Lecturer",
                "email": "bola@funaab.edu.ng",
                "staff_no": "FUNAAB/LEC/001",
                "department": "Computer Science",
                "phone": "08098765432",
                "password": "Lecturer123",
                "confirm_password": "Lecturer123",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Lecturer account created", response.data)

        with self.app.app_context():
            student = get_user_by_email("ada@student.funaab.edu.ng")
            lecturer = get_user_by_email("bola@funaab.edu.ng")

            self.assertEqual(student["role"], "student")
            self.assertEqual(student["matric_no"], "2021/1234")
            self.assertNotEqual(student["password_hash"], "Student123")
            self.assertTrue(
                check_password_hash(student["password_hash"], "Student123")
            )

            self.assertEqual(lecturer["role"], "lecturer")
            self.assertEqual(lecturer["staff_no"], "FUNAAB/LEC/001")
            self.assertTrue(
                check_password_hash(lecturer["password_hash"], "Lecturer123")
            )

        response = self.client.get("/admin/users?role=student")
        self.assertIn(b"Ada Student", response.data)
        self.assertNotIn(b"Dr Bola Lecturer", response.data)

    def test_invalid_and_duplicate_account_data_is_rejected(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/admin/users/create?role=student",
            data=self.valid_student_form(token, email="not-an-email"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Enter a valid email address", response.data)

        with self.app.app_context():
            self.assertIsNone(get_user_by_email("not-an-email"))

        self.client.post(
            "/admin/users/create?role=student",
            data=self.valid_student_form(token),
        )

        response = self.client.post(
            "/admin/users/create?role=student",
            data=self.valid_student_form(
                token, matric_no="2021/9999"
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"already in use", response.data)

        with self.app.app_context():
            from database import get_db

            total = get_db().execute(
                "SELECT COUNT(*) FROM users WHERE role = 'student'"
            ).fetchone()[0]
            self.assertEqual(total, 1)

    def test_account_can_be_deactivated_and_reactivated(self):
        user_id = self.create_direct_user(
            role="student", email="student@test.local", password="Student123"
        )
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            f"/admin/users/{user_id}/toggle",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"deactivated", response.data)

        with self.app.app_context():
            self.assertEqual(get_user_by_id(user_id)["is_active"], 0)

        student_client = self.app.test_client()
        response = self.login(
            "student@test.local", "Student123", client=student_client
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"deactivated", response.data)

        # Reactivate and confirm the account can log in again.
        response = self.client.post(
            f"/admin/users/{user_id}/toggle",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn(b"activated", response.data)

        response = self.login(
            "student@test.local", "Student123", client=self.app.test_client()
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Student dashboard", response.data)

    # ------------------------------------------------------------------
    # Academic sessions
    # ------------------------------------------------------------------
    def test_academic_sessions_create_and_set_current(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/admin/sessions/create",
            data={
                "csrf_token": token,
                "name": "2025/2026",
                "start_date": "2025-09-01",
                "end_date": "2026-07-31",
                "is_current": "on",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Academic session 2025/2026 created", response.data)

        response = self.client.post(
            "/admin/sessions/create",
            data={
                "csrf_token": token,
                "name": "2026/2027",
                "start_date": "2026-09-01",
                "end_date": "2027-07-31",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Academic session 2026/2027 created", response.data)

        with self.app.app_context():
            current = get_current_session()
            self.assertEqual(current["name"], "2025/2026")
            sessions = list_sessions()
            self.assertEqual(len(sessions), 2)
            second = next(
                item for item in sessions if item["name"] == "2026/2027"
            )

        response = self.client.post(
            f"/admin/sessions/{second['id']}/set-current",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn(b"now the current academic session", response.data)

        with self.app.app_context():
            self.assertEqual(get_current_session()["name"], "2026/2027")

    def test_session_validation_rejects_bad_dates_and_duplicates(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/admin/sessions/create",
            data={
                "csrf_token": token,
                "name": "2025/2026",
                "start_date": "2026-07-31",
                "end_date": "2025-09-01",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"end date cannot be before the start date", response.data)

        self.client.post(
            "/admin/sessions/create",
            data={
                "csrf_token": token,
                "name": "2025/2026",
                "start_date": "2025-09-01",
                "end_date": "2026-07-31",
            },
        )
        response = self.client.post(
            "/admin/sessions/create",
            data={
                "csrf_token": token,
                "name": "2025/2026",
                "start_date": "2025-09-01",
                "end_date": "2026-07-31",
            },
        )
        self.assertIn(b"already exists", response.data)

    # ------------------------------------------------------------------
    # Role dashboards and access control
    # ------------------------------------------------------------------
    def test_student_dashboard_without_project_shows_honest_empty_state(self):
        self.create_direct_user(role="student", email="student@test.local")
        student_client = self.app.test_client()
        response = self.login(
            "student@test.local", "UserPass123", client=student_client
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Student dashboard", response.data)
        self.assertIn(b"Your project is not set up yet", response.data)

    def test_lecturer_is_redirected_away_from_admin_pages(self):
        self.create_direct_user(role="lecturer", email="lecturer@test.local")
        lecturer_client = self.app.test_client()
        response = self.login(
            "lecturer@test.local", "UserPass123", client=lecturer_client
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Lecturer dashboard", response.data)

        response = lecturer_client.get("/admin/users")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/lecturer/", response.headers["Location"])

    def test_all_admin_pages_render(self):
        student_id = self.create_direct_user(
            role="student", email="student@test.local"
        )
        lecturer_id = self.create_direct_user(
            role="lecturer", email="lecturer@test.local"
        )
        with self.app.app_context():
            from models import create_session

            session_id = create_session(
                "2025/2026", "2025-09-01", "2026-07-31", is_current=True
            )

        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)

        paths = [
            "/admin/",
            "/admin/users",
            "/admin/users?role=student&status=active&search=student",
            "/admin/users/create?role=student",
            "/admin/users/create?role=lecturer",
            f"/admin/users/{student_id}/edit",
            f"/admin/users/{lecturer_id}/edit",
            "/admin/sessions",
            "/admin/sessions/create",
            f"/admin/sessions/{session_id}/edit",
        ]
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"csrf_token", response.data)

    def test_student_dashboard_with_project_data(self):
        student_id = self.create_direct_user(
            role="student", email="student@test.local"
        )
        lecturer_id = self.create_direct_user(
            role="lecturer", email="lecturer@test.local"
        )

        with self.app.app_context():
            from database import get_db

            db = get_db()
            session_id = db.execute(
                """
                INSERT INTO academic_sessions (name, start_date, end_date, is_current)
                VALUES ('2025/2026', '2025-09-01', '2026-07-31', 1)
                """
            ).lastrowid
            project_id = db.execute(
                """
                INSERT INTO projects
                    (title, description, student_id, lecturer_id, session_id, status)
                VALUES (?, ?, ?, ?, ?, 'active')
                """,
                (
                    "A Web-Based Final-Year Project Management System",
                    "A system for managing final-year projects.",
                    student_id,
                    lecturer_id,
                    session_id,
                ),
            ).lastrowid
            db.execute(
                """
                INSERT INTO milestones (project_id, title, due_date, status)
                VALUES (?, 'Submit chapter one', '2026-01-30', 'pending')
                """,
                (project_id,),
            )
            db.execute(
                """
                INSERT INTO feedback
                    (project_id, lecturer_id, student_id, message)
                VALUES (?, ?, ?, 'Please expand the literature review.')
                """,
                (project_id, lecturer_id, student_id),
            )
            db.commit()

        student_client = self.app.test_client()
        self.login(
            "student@test.local", "UserPass123", client=student_client
        )
        response = student_client.get("/student/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"A Web-Based Final-Year Project Management System", response.data)
        self.assertIn(b"Submit chapter one", response.data)
        self.assertIn(b"Please expand the literature review", response.data)
        self.assertIn(b"Test Lecturer", response.data)

    def test_error_page_renders(self):
        response = self.client.get("/this-page-does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"Page not found", response.data)

    def test_password_change_and_login_with_new_password(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/account/password",
            data={
                "csrf_token": token,
                "current_password": self.ADMIN_PASSWORD,
                "new_password": "NewAdmin1234",
                "confirm_password": "NewAdmin1234",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"password has been changed", response.data)

        self.logout()
        response = self.login(self.ADMIN_EMAIL, "NewAdmin1234")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Administrator dashboard", response.data)


if __name__ == "__main__":
    unittest.main()
