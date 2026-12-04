"""Automated checks for Stage 2: authentication and user management."""

import os
import tempfile
import unittest

from werkzeug.security import check_password_hash

from app import create_app
from models import create_user, get_user_by_email, get_user_by_id


class StageTwoTestCase(unittest.TestCase):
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

    def create_direct_user(
        self, role, email, password="UserPass123", matric_no="2021/0001",
        staff_no="STAFF/001",
    ):
        with self.app.app_context():
            return create_user(
                full_name=f"Test {role.title()}",
                email=email,
                password=password,
                role=role,
                matric_no=matric_no if role == "student" else None,
                staff_no=staff_no if role == "lecturer" else None,
                department="Computer Science",
                level="400" if role == "student" else None,
            )

    def student_form(self, token, **overrides):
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
    # Secure administrator setup
    # ------------------------------------------------------------------
    def test_cli_creates_first_admin_without_hardcoded_credentials(self):
        cli_app = create_app(
            {
                "TESTING": True,
                "DATABASE": os.path.join(self.temp_dir.name, "cli.db"),
                "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "cli-uploads"),
                "SECRET_KEY": "cli-test-secret",
            }
        )

        # The application must not seed any account automatically.
        with cli_app.app_context():
            from database import get_db

            self.assertEqual(
                get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 0
            )

        self.assertNotIn("ADMIN_PASSWORD", cli_app.config)
        self.assertNotIn("ADMIN_EMAIL", cli_app.config)

        runner = cli_app.test_cli_runner()
        result = runner.invoke(
            args=["create-admin"],
            input=(
                "CLI Administrator\n"
                "cli-admin@test.local\n"
                "SecurePass123\n"
                "SecurePass123\n"
            ),
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Administrator account created", result.output)

        with cli_app.app_context():
            admin = get_user_by_email("cli-admin@test.local")
            self.assertIsNotNone(admin)
            self.assertEqual(admin["role"], "admin")
            self.assertEqual(admin["must_change_password"], 0)
            self.assertTrue(
                check_password_hash(admin["password_hash"], "SecurePass123")
            )

        # The same email cannot be used for a duplicate administrator.
        duplicate = runner.invoke(
            args=["create-admin"],
            input="Another Admin\ncli-admin@test.local\n",
        )
        self.assertNotEqual(duplicate.exit_code, 0)
        self.assertIn("already exists", duplicate.output)

        # The CLI can securely reset a password with hidden input.
        reset = runner.invoke(
            args=["reset-password", "--email", "cli-admin@test.local"],
            input="NewSecurePass456\nNewSecurePass456\n",
        )
        self.assertEqual(reset.exit_code, 0, reset.output)

        with cli_app.app_context():
            admin = get_user_by_email("cli-admin@test.local")
            self.assertTrue(
                check_password_hash(admin["password_hash"], "NewSecurePass456")
            )

    # ------------------------------------------------------------------
    # Login and logout for every role
    # ------------------------------------------------------------------
    def test_admin_lecturer_and_student_can_log_in(self):
        self.create_direct_user(
            "lecturer", "lecturer@test.local", matric_no=None
        )
        self.create_direct_user("student", "student@test.local")

        admin_client = self.app.test_client()
        response = self.login(
            self.ADMIN_EMAIL, self.ADMIN_PASSWORD, client=admin_client
        )
        self.assertIn(b"Administrator dashboard", response.data)

        lecturer_client = self.app.test_client()
        response = self.login(
            "lecturer@test.local", "UserPass123", client=lecturer_client
        )
        self.assertIn(b"Lecturer dashboard", response.data)

        student_client = self.app.test_client()
        response = self.login(
            "student@test.local", "UserPass123", client=student_client
        )
        self.assertIn(b"Student dashboard", response.data)

    def test_logout_ends_the_session(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        response = self.logout()
        self.assertIn(b"You have been logged out", response.data)

        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_incorrect_password_is_rejected(self):
        response = self.login(self.ADMIN_EMAIL, "DefinitelyWrong123")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Invalid email address or password", response.data)

    # ------------------------------------------------------------------
    # Role-based dashboard protection
    # ------------------------------------------------------------------
    def test_users_cannot_reach_another_roles_dashboard(self):
        self.create_direct_user(
            "lecturer", "lecturer@test.local", matric_no=None
        )
        self.create_direct_user("student", "student@test.local")

        student_client = self.app.test_client()
        self.login("student@test.local", "UserPass123", client=student_client)
        for path in ("/admin/", "/lecturer/"):
            response = student_client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/student/", response.headers["Location"])

        lecturer_client = self.app.test_client()
        self.login(
            "lecturer@test.local", "UserPass123", client=lecturer_client
        )
        for path in ("/admin/", "/student/"):
            response = lecturer_client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/lecturer/", response.headers["Location"])

        admin_client = self.app.test_client()
        self.login(
            self.ADMIN_EMAIL, self.ADMIN_PASSWORD, client=admin_client
        )
        for path in ("/lecturer/", "/student/"):
            response = admin_client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/admin/", response.headers["Location"])

    def test_dashboard_routes_require_login(self):
        for path in ("/admin/", "/lecturer/", "/student/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login", response.headers["Location"])

    def test_no_public_registration_route_exists(self):
        for path in ("/register", "/signup", "/registration"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404)

    # ------------------------------------------------------------------
    # Account management security
    # ------------------------------------------------------------------
    def test_admin_can_view_all_user_roles(self):
        self.create_direct_user(
            "lecturer", "lecturer@test.local", matric_no=None
        )
        self.create_direct_user("student", "student@test.local")
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)

        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Test Administrator", response.data)
        self.assertIn(b"Test Lecturer", response.data)
        self.assertIn(b"Test Student", response.data)
        self.assertIn(b"Administrators", response.data)

    def test_duplicate_email_is_case_insensitive(self):
        self.create_direct_user(
            "student", "Existing@Student.FUNAAB.edu.ng", matric_no="2021/0001"
        )
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/admin/users/create?role=student",
            data=self.student_form(
                token,
                email="existing@student.funaab.edu.ng",
                matric_no="2021/9999",
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"already in use", response.data)

        with self.app.app_context():
            from database import get_db

            count = get_db().execute(
                "SELECT COUNT(*) FROM users WHERE email = ? COLLATE NOCASE",
                ("existing@student.funaab.edu.ng",),
            ).fetchone()[0]
            self.assertEqual(count, 1)

    def test_created_account_uses_temporary_password(self):
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)
        token = self.csrf()

        response = self.client.post(
            "/admin/users/create?role=student",
            data=self.student_form(token),
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"must change the temporary password", response.data)

        with self.app.app_context():
            student = get_user_by_email("ada@student.funaab.edu.ng")
            self.assertEqual(student["must_change_password"], 1)
            self.assertNotEqual(student["password_hash"], "Student123")

        student_client = self.app.test_client()
        response = self.login(
            "ada@student.funaab.edu.ng", "Student123", client=student_client
        )
        self.assertIn(b"temporary password", response.data)
        self.assertIn(b"Change your temporary password", response.data)

        # Dashboard access is blocked until the password is changed.
        response = student_client.get("/student/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/account/password", response.headers["Location"])

        token = self.csrf(student_client)
        response = student_client.post(
            "/account/password",
            data={
                "csrf_token": token,
                "current_password": "Student123",
                "new_password": "PermanentPass123",
                "confirm_password": "PermanentPass123",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Student dashboard", response.data)

        with self.app.app_context():
            student = get_user_by_email("ada@student.funaab.edu.ng")
            self.assertEqual(student["must_change_password"], 0)
            self.assertTrue(
                check_password_hash(
                    student["password_hash"], "PermanentPass123"
                )
            )

    def test_user_cannot_change_their_own_role(self):
        user_id = self.create_direct_user("student", "student@test.local")
        student_client = self.app.test_client()
        self.login("student@test.local", "UserPass123", client=student_client)
        token = self.csrf(student_client)

        response = student_client.post(
            "/account/password",
            data={
                "csrf_token": token,
                "current_password": "UserPass123",
                "new_password": "AnotherPass123",
                "confirm_password": "AnotherPass123",
                "role": "admin",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)

        with self.app.app_context():
            user = get_user_by_id(user_id)
            self.assertEqual(user["role"], "student")

    def test_password_hashes_are_never_rendered(self):
        self.create_direct_user("student", "student@test.local")
        self.login(self.ADMIN_EMAIL, self.ADMIN_PASSWORD)

        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"password_hash", response.data)
        self.assertNotIn(b"scrypt:", response.data)
        self.assertNotIn(b"pbkdf2:", response.data)


if __name__ == "__main__":
    unittest.main()
