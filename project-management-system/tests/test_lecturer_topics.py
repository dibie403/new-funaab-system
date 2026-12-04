"""Lecturer-proposed topics: only the lecturer and their assigned students see them."""

from tests.test_lecturer import LecturerBase

DESC = "A detailed description of the proposed project work and outcome."


class LecturerTopics(LecturerBase):
    # setUp (LecturerBase): Sam(stu) -> lect, Tola(stu2) -> lect2

    def propose_own(self, title="Smart Crop Monitor", client=None, desc=DESC):
        return self.post("/lecturer/my-topics", {"title": title, "description": desc},
                         client=client or self.lect_c)

    def tid(self, title):
        return self.q("SELECT id FROM project_topics WHERE title = ?", (title,))[0]["id"]

    # ---- creating -------------------------------------------------------
    def test_lecturer_can_propose_and_sees_it_on_dashboard(self):
        self.propose_own()
        row = self.q("SELECT * FROM project_topics WHERE title='Smart Crop Monitor'")[0]
        self.assertEqual(row["lecturer_id"], self.lect)
        self.assertIsNone(row["proposed_by"])
        self.assertEqual(row["status"], "published")
        page = self.html("/lecturer/", self.lect_c)
        self.assertIn("Smart Crop Monitor", page)
        self.assertIn("Propose a topic", page)

    def test_validation_and_duplicates(self):
        self.propose_own(title="abc", desc="short")
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)
        self.propose_own()
        self.propose_own(title="smart crop monitor")
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 1)

    def test_other_lecturer_may_reuse_a_title(self):
        self.propose_own()
        self.propose_own(client=self.lect2_c)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 2)

    def test_students_cannot_use_lecturer_routes(self):
        r = self.post("/lecturer/my-topics", {"title": "Student Sneaky", "description": DESC},
                      client=self.stu_c, follow=False)
        self.assertIn(r.status_code, (302, 403))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)

    def test_assigned_students_are_notified(self):
        self.propose_own()
        self.assertTrue(any(n["category"] == "topic" and "Smart Crop Monitor" in n["message"]
                            for n in self.notes(self.stu)))
        self.assertFalse(any("Smart Crop Monitor" in n["message"] for n in self.notes(self.stu2)))

    # ---- visibility -----------------------------------------------------
    def test_only_assigned_student_sees_it(self):
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        self.assertIn("Smart Crop Monitor", self.html("/student/topics", self.stu_c))
        self.assertIn("From your supervisor", self.html("/student/topics", self.stu_c))
        self.assertEqual(self.stu_c.get(f"/student/topics/{tid}").status_code, 200)
        # A student of another lecturer sees nothing and gets 404.
        self.assertNotIn("Smart Crop Monitor", self.html("/student/topics", self.stu2_c))
        self.assertEqual(self.stu2_c.get(f"/student/topics/{tid}").status_code, 404)
        r = self.post(f"/student/topics/{tid}/select", client=self.stu2_c, follow=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.q("SELECT topic_id FROM projects WHERE student_id=?", (self.stu2,))[0]["topic_id"], None)

    def test_student_without_supervisor_sees_nothing(self):
        from models import create_user
        with self.app.app_context():
            create_user("Lone Student", "lone@t.local", self.PASSWORD, "student",
                        matric_no="M9", department="CSC", level="400")
        lone = self.login("lone@t.local")
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        self.assertNotIn("Smart Crop Monitor", self.html("/student/topics", lone))
        self.assertEqual(lone.get(f"/student/topics/{tid}").status_code, 404)

    def test_hidden_from_admin_and_other_lecturer_and_public_pool(self):
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        for page in ("/admin/topics", "/admin/topics?source=admin", "/admin/", "/admin/projects"):
            self.assertNotIn("Smart Crop Monitor", self.html(page), page)
        self.assertEqual(self.admin.get(f"/admin/topics/{tid}").status_code, 404)
        self.assertEqual(self.admin.get(f"/admin/topics/{tid}/edit").status_code, 404)
        self.assertNotIn("Smart Crop Monitor", self.html("/lecturer/", self.lect2_c))
        self.assertEqual(self.lect2_c.get(f"/lecturer/my-topics/{tid}/edit").status_code, 404)
        r = self.post(f"/lecturer/my-topics/{tid}/archive", client=self.lect2_c, follow=False)
        self.assertEqual(r.status_code, 404)

    def test_reassigned_student_loses_access(self):
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        from models import set_project_supervisor
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        with self.app.app_context():
            set_project_supervisor(pid, self.lect2, self.admin_id)
        self.assertEqual(self.stu_c.get(f"/student/topics/{tid}").status_code, 404)
        self.assertNotIn("Smart Crop Monitor", self.html("/student/topics", self.stu_c))

    def test_duplicate_proposal_check_does_not_leak_lecturer_topic(self):
        self.propose_own(title="Secret Lecturer Topic")
        self.propose(self.stu2_c, title="Secret Lecturer Topic")
        self.assertEqual(
            self.q("SELECT COUNT(*) AS n FROM project_topics WHERE proposed_by=?", (self.stu2,))[0]["n"], 1)

    # ---- choosing -------------------------------------------------------
    def test_student_chooses_supervisor_topic(self):
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        proj = self.q("SELECT * FROM projects WHERE student_id=?", (self.stu,))[0]
        self.assertEqual(proj["topic_id"], tid)
        self.assertEqual(proj["title"], "Smart Crop Monitor")
        self.assertTrue(any("chose the topic" in n["message"] for n in self.notes(self.lect)))
        page = self.html("/lecturer/", self.lect_c)
        self.assertIn("Chosen", page)
        self.assertIn("Sam", page)
        # The lecturer can still open the project, and it shows the topic.
        self.assertIn("Smart Crop Monitor", self.html(f"/lecturer/projects/{proj['id']}", self.lect_c))
        # Still hidden from the other supervisor's student.
        self.assertEqual(self.stu2_c.get(f"/student/topics/{tid}").status_code, 404)

    def test_chosen_topic_cannot_be_edited_or_archived(self):
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        self.post(f"/lecturer/my-topics/{tid}/edit", {"title": "Changed Title Now", "description": DESC}, client=self.lect_c)
        self.post(f"/lecturer/my-topics/{tid}/archive", client=self.lect_c)
        row = self.q("SELECT title, is_archived FROM project_topics WHERE id=?", (tid,))[0]
        self.assertEqual((row["title"], row["is_archived"]), ("Smart Crop Monitor", 0))

    # ---- edit / archive -------------------------------------------------
    def test_edit_archive_restore(self):
        self.propose_own()
        tid = self.tid("Smart Crop Monitor")
        self.assertEqual(self.lect_c.get(f"/lecturer/my-topics/{tid}/edit").status_code, 200)
        self.post(f"/lecturer/my-topics/{tid}/edit", {"title": "Improved Crop Monitor", "description": DESC}, client=self.lect_c)
        self.assertEqual(self.q("SELECT title FROM project_topics WHERE id=?", (tid,))[0]["title"], "Improved Crop Monitor")
        self.post(f"/lecturer/my-topics/{tid}/archive", client=self.lect_c)
        self.assertNotIn("Improved Crop Monitor", self.html("/student/topics", self.stu_c))
        self.assertEqual(self.stu_c.get(f"/student/topics/{tid}").status_code, 404)
        self.post(f"/lecturer/my-topics/{tid}/restore", client=self.lect_c)
        self.assertIn("Improved Crop Monitor", self.html("/student/topics", self.stu_c))
