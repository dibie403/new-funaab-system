"""Automated checks for the finished lecturer area: topic reviews, projects, feedback."""

import io
import re
import unittest
from datetime import date, timedelta

from tests.test_stage5 import StageFiveBase, DESC
from tests.test_stage6 import PDF

PAST = (date.today() - timedelta(days=10)).isoformat()
FAR = (date.today() + timedelta(days=60)).isoformat()


class LecturerBase(StageFiveBase):
    def setUp(self):
        super().setUp()
        self.lect2_c = self.login("lect2@t.local")
        self.supervise(self.stu, self.lect, "Sam Working Title")
        self.supervise(self.stu2, self.lect2, "Tola Working Title")

    def topic_decide(self, tid, decision, comment="", client=None, follow=True):
        return self.post(f"/lecturer/topic-reviews/{tid}/review", {"decision": decision, "comment": comment},
                         client=client or self.lect_c, follow=follow)

    def proposal(self, student_client, title):
        self.propose(student_client, title=title)
        uid = self.stu if student_client is self.stu_c else self.stu2
        return self.proposal_id(uid, title)

    def status_of(self, tid):
        return self.q("SELECT status, reviewed_by, review_comment, reviewed_at FROM project_topics WHERE id=?", (tid,))[0]

    def upload(self, doc="Chapter One", client=None):
        client = client or self.stu_c
        client.post("/student/submit", data={"csrf_token": self.token(client), "document_type": doc,
                    "file": (io.BytesIO(PDF), "c.pdf")}, content_type="multipart/form-data")


# ===========================================================================
class TopicReviewQueue(LecturerBase):
    def test_queue_shows_only_own_students_proposals(self):
        mine = self.proposal(self.stu_c, "Sam Smart Farm Idea")
        theirs = self.proposal(self.stu2_c, "Tola Drone Idea")
        page = self.html("/lecturer/topic-reviews", self.lect_c)
        self.assertIn("Sam Smart Farm Idea", page)
        self.assertNotIn("Tola Drone Idea", page)
        self.assertIn(f"/lecturer/topic-reviews/{mine}", page)
        other = self.html("/lecturer/topic-reviews", self.lect2_c)
        self.assertIn("Tola Drone Idea", other); self.assertNotIn("Sam Smart Farm Idea", other)

    def test_a_student_without_a_supervisor_is_not_in_any_queue(self):
        from models import create_user
        with self.app.app_context():
            create_user("Lone Student", "lone@t.local", self.PASSWORD, "student", matric_no="M9", department="CSC", level="400")
        client = self.login("lone@t.local")
        self.propose(client, title="Lone Wolf Idea")
        for c in (self.lect_c, self.lect2_c):
            self.assertNotIn("Lone Wolf Idea", self.html("/lecturer/topic-reviews?tab=all", c))

    def test_tabs_counts_and_filters(self):
        a = self.proposal(self.stu_c, "Alpha Proposal One")
        self.topic_decide(a, "revision_requested", "More detail.")
        page = self.html("/lecturer/topic-reviews", self.lect_c)
        self.assertIn("Pending Review (0)", page); self.assertIn("Revision Requested (1)", page)
        self.assertIn("No proposals are waiting for review", page)
        self.assertIn("Alpha Proposal One", self.html("/lecturer/topic-reviews?tab=revision_requested", self.lect_c))
        self.assertIn("Alpha Proposal One", self.html("/lecturer/topic-reviews?tab=all", self.lect_c))
        self.assertIn("No proposals found", self.html("/lecturer/topic-reviews?tab=approved", self.lect_c))
        self.assertIn("Alpha Proposal One", self.html("/lecturer/topic-reviews?tab=all&search=alpha", self.lect_c))
        self.assertIn("No proposals found", self.html("/lecturer/topic-reviews?tab=all&search=zzz", self.lect_c))
        self.assertIn("Alpha Proposal One", self.html("/lecturer/topic-reviews?tab=all&search=M1", self.lect_c))
        self.assertIn("No proposals found", self.html("/lecturer/topic-reviews?tab=all&search=%25", self.lect_c))
        self.assertEqual(self.lect_c.get("/lecturer/topic-reviews?tab=bogus&search=%27").status_code, 200)

    def test_withdrawn_proposals_have_their_own_tab_and_cannot_be_decided(self):
        t = self.proposal(self.stu_c, "Soon Withdrawn Idea")
        self.post(f"/student/proposals/{t}/withdraw", client=self.stu_c)
        self.assertIn("No proposals are waiting for review", self.html("/lecturer/topic-reviews", self.lect_c))
        self.assertIn("Soon Withdrawn Idea", self.html("/lecturer/topic-reviews?tab=withdrawn", self.lect_c))
        self.assertNotIn("Soon Withdrawn Idea", self.html("/lecturer/topic-reviews?tab=rejected", self.lect_c))
        detail = self.html(f"/lecturer/topic-reviews/{t}", self.lect_c)
        self.assertIn("nothing to decide", detail); self.assertNotIn('value="approved"', detail)
        self.assertIn("Only proposals that are Pending Review", self.topic_decide(t, "approved").get_data(as_text=True))
        self.assertEqual(self.status_of(t)["status"], "rejected")          # still the withdrawn record, unchanged

    def test_dashboard_lists_link_to_the_review_pages(self):
        t = self.proposal(self.stu_c, "Dashboard Link Idea")
        self.upload(); sub = self.q("SELECT id FROM submissions")[0]["id"]
        dash = self.html("/lecturer/", self.lect_c)
        self.assertIn(f"/lecturer/topic-reviews/{t}", dash)
        self.assertIn(f"/lecturer/submissions/{sub}", dash)
        self.assertRegex(dash, r"(?s)Pending topic reviews.*?<strong[^>]*>1<")
        self.topic_decide(t, "approved")
        self.assertRegex(self.html("/lecturer/", self.lect_c), r"(?s)Pending topic reviews.*?<strong[^>]*>0<")


# ===========================================================================
class TopicDecisions(LecturerBase):
    def test_review_page_shows_everything_needed_to_decide(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        page = self.html(f"/lecturer/topic-reviews/{t}", self.lect_c)
        for text in ("Campus Navigation App", DESC, "Sam Student", "M1", "Pending Review", "Approve", "Request revision", "Reject", date.today().isoformat()):
            self.assertIn(text, page)

    def test_approve_updates_topic_project_and_student(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        r = self.topic_decide(t, "approved", "Good, go ahead.")
        self.assertIn("Saved: Topic approved", r.get_data(as_text=True))
        row = self.status_of(t)
        self.assertEqual((row["status"], row["reviewed_by"], row["review_comment"]), ("approved", self.lect, "Good, go ahead."))
        self.assertTrue(row["reviewed_at"])
        project = self.q("SELECT * FROM projects WHERE student_id=?", (self.stu,))[0]
        self.assertEqual((project["topic_id"], project["title"], project["description"]), (t, "Campus Navigation App", DESC))
        # student sees it everywhere
        self.assertIn("Approved", self.html("/student/propose-topic", self.stu_c))
        self.assertIn("Campus Navigation App", self.html("/student/project", self.stu_c))
        note = [n for n in self.notes(self.stu) if n["title"] == "Topic approved"][0]
        self.assertIn("Campus Navigation App", note["message"])
        # the proposal moves to the Approved tab and the page is read-only
        self.assertIn("Campus Navigation App", self.html("/lecturer/topic-reviews?tab=approved", self.lect_c))
        detail = self.html(f"/lecturer/topic-reviews/{t}", self.lect_c)
        self.assertIn("now the student's project topic", detail); self.assertNotIn('value="approved"', detail)

    def test_approve_without_comment(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        self.topic_decide(t, "approved")
        self.assertEqual(self.status_of(t)["status"], "approved")
        self.assertIsNone(self.status_of(t)["review_comment"])

    def test_reject_and_revision_need_a_comment_and_nothing_changes_without_one(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        for decision in ("rejected", "revision_requested"):
            for comment in ("", "   "):
                self.assertIn("comment is required", self.topic_decide(t, decision, comment).get_data(as_text=True))
        self.assertIn("3000 characters", self.topic_decide(t, "rejected", "x" * 3001).get_data(as_text=True))
        self.assertIn("Unknown decision", self.topic_decide(t, "published", "x").get_data(as_text=True))
        self.assertIn("Unknown decision", self.topic_decide(t, "", "x").get_data(as_text=True))
        row = self.status_of(t)
        self.assertEqual((row["status"], row["reviewed_by"], row["review_comment"]), ("pending", None, None))
        self.assertEqual([n for n in self.notes(self.stu) if n["category"] == "topic"], [])

    def test_reject_then_student_can_propose_again(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        self.assertIn("Saved: Topic rejected", self.topic_decide(t, "rejected", "Out of scope.").get_data(as_text=True))
        self.assertEqual(self.status_of(t)["status"], "rejected")
        self.assertIsNone(self.q("SELECT topic_id FROM projects WHERE student_id=?", (self.stu,))[0]["topic_id"])
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Out of scope.", page); self.assertIn("Submit for review", page)
        self.assertIn("Pending Review", self.propose(title="A Better Scoped Topic").get_data(as_text=True))
        self.assertIn("This student's other proposals", self.html(f"/lecturer/topic-reviews/{self.proposal_id(self.stu, 'A Better Scoped Topic')}", self.lect_c))

    def test_revision_request_resubmit_approve_loop_through_the_pages(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        self.assertIn("Saved: Revision requested", self.topic_decide(t, "revision_requested", "Name the platform.").get_data(as_text=True))
        self.assertIn("Waiting for the student", self.html(f"/lecturer/topic-reviews/{t}", self.lect_c))
        self.assertNotIn('value="approved"', self.html(f"/lecturer/topic-reviews/{t}", self.lect_c))
        self.post(f"/student/proposals/{t}/edit", {"title": "Campus Navigation Android App", "description": DESC + " Android."}, client=self.stu_c)
        # back in the lecturer's pending queue, with a notification linking straight to it
        self.assertIn("Campus Navigation Android App", self.html("/lecturer/topic-reviews", self.lect_c))
        link = [n for n in self.notes(self.lect) if "resubmitted" in n["message"]][0]["link"]
        self.assertEqual(link, f"/lecturer/topic-reviews/{t}")
        self.assertIn("Campus Navigation Android App", self.html(link, self.lect_c))
        self.topic_decide(t, "approved")
        self.assertEqual(self.q("SELECT title FROM projects WHERE student_id=?", (self.stu,))[0]["title"], "Campus Navigation Android App")

    def test_a_decision_is_final(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        self.topic_decide(t, "approved")
        before = self.status_of(t)
        for decision in ("rejected", "revision_requested", "approved"):
            self.assertIn("Pending Review", self.topic_decide(t, decision, "changed my mind").get_data(as_text=True))
        self.assertEqual(self.status_of(t), before)
        self.assertEqual(len([n for n in self.notes(self.stu) if n["category"] == "topic"]), 1)

    def test_submission_notification_links_to_the_exact_proposal(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        n = [x for x in self.notes(self.lect) if x["title"] == "Topic awaiting review"][0]
        self.assertEqual(n["link"], f"/lecturer/topic-reviews/{t}")
        page = self.html("/lecturer/notifications", self.lect_c)
        self.assertIn("Campus Navigation App", page); self.assertIn(f"/lecturer/topic-reviews/{t}", page)

    def test_reassigning_moves_a_waiting_proposal_to_the_new_lecturer(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)})
        self.assertEqual(self.lect_c.get(f"/lecturer/topic-reviews/{t}").status_code, 404)
        self.assertEqual(self.topic_decide(t, "approved", client=self.lect_c, follow=False).status_code, 404)
        self.assertEqual(self.status_of(t)["status"], "pending")
        self.assertIn("Campus Navigation App", self.html("/lecturer/topic-reviews", self.lect2_c))
        note = [n for n in self.notes(self.lect2) if n["title"] == "Topic awaiting review"]
        self.assertEqual(note[-1]["link"], f"/lecturer/topic-reviews/{t}")
        self.topic_decide(t, "approved", client=self.lect2_c)
        self.assertEqual(self.status_of(t)["reviewed_by"], self.lect2)

    def test_assigning_a_supervisor_tells_them_about_a_waiting_proposal(self):
        from models import create_user
        with self.app.app_context():
            create_user("Late Student", "late@t.local", self.PASSWORD, "student", matric_no="M7", department="CSC", level="400")
        client = self.login("late@t.local")
        late = self.q("SELECT id FROM users WHERE email='late@t.local'")[0]["id"]
        self.propose(client, title="Waiting For A Supervisor")
        self.assertEqual([n for n in self.notes(self.lect) if "Waiting For A Supervisor" in n["message"]], [])
        self.supervise(late, self.lect)
        n = [x for x in self.notes(self.lect) if "Waiting For A Supervisor" in x["message"]]
        self.assertEqual(len(n), 1)
        self.assertIn("Waiting For A Supervisor", self.html(n[0]["link"], self.lect_c))


# ===========================================================================
class TopicReviewSecurity(LecturerBase):
    def test_a_lecturer_cannot_see_or_decide_another_lecturers_student_proposals(self):
        t = self.proposal(self.stu2_c, "Tola Drone Idea")                 # Tola belongs to lect2
        before = self.status_of(t)
        self.assertEqual(self.lect_c.get(f"/lecturer/topic-reviews/{t}").status_code, 404)
        for decision in ("approved", "rejected", "revision_requested"):
            r = self.topic_decide(t, decision, "sneaky", client=self.lect_c, follow=False)
            self.assertEqual(r.status_code, 404, decision)
        self.assertEqual(self.status_of(t), before)
        self.assertIsNone(self.q("SELECT topic_id FROM projects WHERE student_id=?", (self.stu2,))[0]["topic_id"])
        self.assertEqual(self.lect_c.get("/lecturer/topic-reviews/99999").status_code, 404)

    def test_students_admins_and_guests_cannot_use_the_review_routes(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        paths = [f"/lecturer/topic-reviews/{t}", "/lecturer/topic-reviews", "/lecturer/projects", "/lecturer/students",
                 "/lecturer/feedback", "/lecturer/notifications", f"/lecturer/projects/{self.q('SELECT id FROM projects')[0]['id']}"]
        posts = [f"/lecturer/topic-reviews/{t}/review", "/lecturer/projects/1/feedback", "/lecturer/notifications/1/read",
                 "/lecturer/notifications/read-all"]
        guest = self.app.test_client()
        for p in paths:
            r = guest.get(p); self.assertEqual(r.status_code, 302, p); self.assertIn("/login", r.headers["Location"])
        for p in posts:
            r = self.post(p, {"decision": "approved", "message": "x"}, client=guest, follow=False)
            self.assertIn("/login", r.headers["Location"], p)
        for client, home in ((self.stu_c, "/student"), (self.admin, "/admin")):
            for p in paths:
                r = client.get(p); self.assertEqual(r.status_code, 302, p); self.assertTrue(r.headers["Location"].startswith(home), p)
            for p in posts:
                r = self.post(p, {"decision": "approved", "message": "x"}, client=client, follow=False)
                self.assertTrue(r.headers["Location"].startswith(home), p)
        row = self.status_of(t)
        self.assertEqual((row["status"], row["reviewed_by"]), ("pending", None))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 0)

    def test_the_model_refuses_a_decision_from_the_wrong_person(self):
        """Defence in depth: even if a route were reached, the model checks too."""
        from models import review_topic
        t = self.proposal(self.stu2_c, "Tola Drone Idea")                 # supervised by lect2
        with self.app.app_context():
            for reviewer in (self.lect, self.stu2, self.admin_id):
                self.assertFalse(review_topic(t, reviewer, "approved")[0], reviewer)
        self.assertEqual(self.status_of(t)["status"], "pending")
        with self.app.app_context():
            self.assertTrue(review_topic(t, self.lect2, "approved")[0])

    def test_decision_post_requires_csrf(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        r = self.lect_c.post(f"/lecturer/topic-reviews/{t}/review", data={"decision": "approved"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.status_of(t)["status"], "pending")

    def test_user_text_is_escaped_on_review_pages(self):
        t = self.proposal(self.stu_c, "<script>alert(1)</script> Topic")
        for page in (self.html("/lecturer/topic-reviews", self.lect_c), self.html(f"/lecturer/topic-reviews/{t}", self.lect_c)):
            self.assertNotIn("<script>alert(1)</script>", page)
            self.assertIn("&lt;script&gt;", page)

    def test_sidebar_stays_highlighted_on_detail_pages(self):
        t = self.proposal(self.stu_c, "Campus Navigation App")
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        for path, label in ((f"/lecturer/topic-reviews/{t}", "Topic Reviews"), (f"/lecturer/projects/{pid}", "My Projects"),
                            ("/lecturer/students", "My Students"), ("/lecturer/feedback", "Feedback"), ("/lecturer/notifications", "Notifications")):
            page = self.html(path, self.lect_c)
            self.assertEqual(len(re.findall(r'class="sidebar-link active"', page)), 1, path)
            self.assertRegex(page, r'class="sidebar-link active"[^>]*>\s*<svg.*?</svg>\s*<span>' + label + "</span>")


# ===========================================================================
class MyProjectsAndStudents(LecturerBase):
    def test_list_shows_only_own_projects_with_progress_and_flags(self):
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        for title, due, status in (("A", PAST, "completed"), ("B", FAR, "pending"), ("C", PAST, "pending"), ("D", FAR, "pending")):
            self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (pid, title, due, status))
        self.proposal(self.stu_c, "Campus Navigation App"); self.upload()
        page = self.html("/lecturer/projects", self.lect_c)
        for text in ("Sam Student", "25%", "1/4 milestones", "1 overdue", "Pending Review", "1 to review"):
            self.assertIn(text, page)
        self.assertNotIn("Tola Student", page)
        self.assertNotIn("Sam Student", self.html("/lecturer/projects", self.lect2_c))
        self.assertRegex(page, r'Projects</span>\s*<strong class="stat-value">1<')

    def test_filters_and_empty_states(self):
        self.assertIn("Sam Student", self.html("/lecturer/projects?search=M1", self.lect_c))
        self.assertIn("No projects match", self.html("/lecturer/projects?search=zzz", self.lect_c))
        self.assertIn("No projects match", self.html("/lecturer/projects?status=completed", self.lect_c))
        self.assertIn("Sam Student", self.html("/lecturer/projects?status=pending", self.lect_c))
        self.assertIn("No projects match", self.html("/lecturer/projects?search=%25", self.lect_c))
        self.assertEqual(self.lect_c.get("/lecturer/projects?status=zzz").status_code, 200)
        from models import create_user
        with self.app.app_context():
            create_user("Dr Empty", "empty@t.local", self.PASSWORD, "lecturer", staff_no="S9", department="PHY")
        empty = self.login("empty@t.local")
        self.assertIn("No projects assigned yet", self.html("/lecturer/projects", empty))
        self.assertIn("No students assigned yet", self.html("/lecturer/students", empty))
        self.assertIn("You have not given any feedback yet", self.html("/lecturer/feedback", empty))

    def test_project_detail_shows_everything(self):
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        t = self.proposal(self.stu_c, "Campus Navigation App")
        self.topic_decide(t, "approved", "Fine.")
        self.run_sql("INSERT INTO milestones (project_id,title,description,due_date,status) VALUES (?,?,?,?,?)", (pid, "Chapter One", "First draft", PAST, "pending"))
        self.upload("Chapter One")
        page = self.html(f"/lecturer/projects/{pid}", self.lect_c)
        for text in ("Campus Navigation App", DESC, "Sam Student", "stu@t.local", "Approved", "Chapter One", "First draft", "Overdue",
                     "c.pdf", "Review", "Download", "0 of 1 milestones", "Topic proposals"):
            self.assertIn(text, page)
        self.assertNotIn("Tola", page)

    def test_project_detail_links_to_a_waiting_proposal(self):
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        t = self.proposal(self.stu_c, "Campus Navigation App")
        page = self.html(f"/lecturer/projects/{pid}", self.lect_c)
        self.assertIn("waiting for your decision", page)
        self.assertIn(f"/lecturer/topic-reviews/{t}", page)

    def test_another_lecturers_project_is_not_found(self):
        tola = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu2,))[0]["id"]
        self.assertEqual(self.lect_c.get(f"/lecturer/projects/{tola}").status_code, 404)
        self.assertEqual(self.lect_c.get("/lecturer/projects/99999").status_code, 404)
        r = self.post(f"/lecturer/projects/{tola}/feedback", {"message": "sneaky"}, client=self.lect_c, follow=False)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 0)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND category='feedback'", (self.stu2,))[0]["n"], 0)

    def test_project_feedback_reaches_the_student(self):
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        r = self.post(f"/lecturer/projects/{pid}/feedback", {"message": "Please meet me on Friday."}, client=self.lect_c)
        self.assertIn("Feedback sent", r.get_data(as_text=True))
        fb = self.q("SELECT * FROM feedback")[0]
        self.assertEqual((fb["project_id"], fb["lecturer_id"], fb["student_id"], fb["submission_id"], fb["decision"]), (pid, self.lect, self.stu, None, None))
        self.assertIn("Please meet me on Friday.", self.html(f"/lecturer/projects/{pid}", self.lect_c))
        self.assertIn("Please meet me on Friday.", self.html("/student/project", self.stu_c))
        self.assertIn("Please meet me on Friday.", self.html("/student/feedback", self.stu_c))
        self.assertTrue([n for n in self.notes(self.stu) if n["title"] == "New feedback"])

    def test_project_feedback_validation(self):
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        for message, text in (("", "cannot be empty"), ("   ", "cannot be empty"), ("x" * 3001, "3000 characters")):
            self.assertIn(text, self.post(f"/lecturer/projects/{pid}/feedback", {"message": message}, client=self.lect_c).get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 0)
        self.assertEqual(self.lect_c.post(f"/lecturer/projects/{pid}/feedback", data={"message": "no token"}).status_code, 400)

    def test_my_students_lists_contacts_and_what_is_waiting(self):
        t = self.proposal(self.stu_c, "Campus Navigation App"); self.upload()
        page = self.html("/lecturer/students", self.lect_c)
        for text in ("Sam Student", "M1", "stu@t.local", "Sam Working Title", "Topic to review", "1 document", "Open project"):
            self.assertIn(text, page)
        self.assertNotIn("Tola Student", page)
        self.assertIn(f"/lecturer/topic-reviews/{t}", page)
        self.assertIn("Sam Student", self.html("/lecturer/students?search=sam", self.lect_c))
        self.assertIn("No students match", self.html("/lecturer/students?search=zzz", self.lect_c))
        self.topic_decide(t, "approved")
        self.assertNotIn("Topic to review", self.html("/lecturer/students", self.lect_c))

    def test_project_status_is_not_changeable_by_lecturers(self):
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        r = self.post(f"/admin/projects/{pid}/status", {"status": "completed"}, client=self.lect_c, follow=False)
        self.assertTrue(r.headers["Location"].startswith("/lecturer"))
        self.assertEqual(self.q("SELECT status FROM projects WHERE id=?", (pid,))[0]["status"], "pending")
        self.assertNotIn("/status", self.html(f"/lecturer/projects/{pid}", self.lect_c))


# ===========================================================================
class LecturerFeedbackPage(LecturerBase):
    def test_lists_feedback_given_with_filters(self):
        self.upload("Chapter One"); self.upload("Chapter Two")
        one = self.q("SELECT id FROM submissions WHERE document_type='Chapter One'")[0]["id"]
        two = self.q("SELECT id FROM submissions WHERE document_type='Chapter Two'")[0]["id"]
        self.post(f"/lecturer/submissions/{one}/review", {"action": "approved", "comment": "Excellent work."}, client=self.lect_c)
        self.post(f"/lecturer/submissions/{two}/review", {"action": "revision_requested", "comment": "Redo the method."}, client=self.lect_c)
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        self.post(f"/lecturer/projects/{pid}/feedback", {"message": "Meet on Friday."}, client=self.lect_c)
        page = self.html("/lecturer/feedback", self.lect_c)
        for text in ("Excellent work.", "Redo the method.", "Meet on Friday.", "Sam Student", "Chapter One", "Chapter Two", "version 1", "Project", "Comment"):
            self.assertIn(text, page)
        self.assertIn(f"/lecturer/submissions/{one}", page)
        body = lambda q: self.html("/lecturer/feedback" + q, self.lect_c).split("<tbody>")[1]
        self.assertIn("Excellent work.", body("?decision=approved")); self.assertNotIn("Redo the method.", body("?decision=approved"))
        self.assertIn("Redo the method.", body("?decision=revision_requested"))
        self.assertIn("Meet on Friday.", body("?decision=comment")); self.assertNotIn("Excellent work.", body("?decision=comment"))
        self.assertIn("Redo the method.", body("?search=method")); self.assertNotIn("Excellent work.", body("?search=method"))
        self.assertIn("No feedback matches", self.html("/lecturer/feedback?search=zzz", self.lect_c))
        self.assertIn("No feedback matches", self.html("/lecturer/feedback?search=%25", self.lect_c))
        self.assertEqual(self.lect_c.get("/lecturer/feedback?decision=bogus").status_code, 200)

    def test_each_lecturer_sees_only_their_own_feedback(self):
        self.upload(); sid = self.q("SELECT id FROM submissions")[0]["id"]
        self.post(f"/lecturer/submissions/{sid}/review", {"action": "approved", "comment": "Sam's secret comment."}, client=self.lect_c)
        self.assertNotIn("Sam's secret comment.", self.html("/lecturer/feedback", self.lect2_c))
        self.assertIn("You have not given any feedback yet", self.html("/lecturer/feedback", self.lect2_c))
        from models import count_lecturer_feedback
        with self.app.app_context():
            self.assertEqual((count_lecturer_feedback(self.lect), count_lecturer_feedback(self.lect2)), (1, 0))

    def test_feedback_stays_listed_after_reassignment_but_cannot_be_opened(self):
        self.upload(); sid = self.q("SELECT id FROM submissions")[0]["id"]
        self.post(f"/lecturer/submissions/{sid}/review", {"action": "approved", "comment": "Done well."}, client=self.lect_c)
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)})
        page = self.html("/lecturer/feedback", self.lect_c)
        self.assertIn("Done well.", page)
        self.assertNotIn(f"/lecturer/submissions/{sid}", page)       # no link to a document they can no longer open


# ===========================================================================
class LecturerNotifications(LecturerBase):
    def test_list_categories_and_unread_count(self):
        self.proposal(self.stu_c, "Campus Navigation App"); self.upload()
        shell = self.html("/lecturer/", self.lect_c)
        self.assertRegex(shell, r'title="Unread notifications">\d+<')
        page = self.html("/lecturer/notifications", self.lect_c)
        for text in ("New student assigned", "Topic awaiting review", "New submission", "Chapter One"):
            self.assertIn(text, page)
        self.assertIn("New submission", self.html("/lecturer/notifications?category=submission", self.lect_c))
        self.assertNotIn("New submission", self.html("/lecturer/notifications?category=topic", self.lect_c))
        self.assertIn("New student assigned", self.html("/lecturer/notifications?category=assignment", self.lect_c))
        self.assertEqual(self.lect_c.get("/lecturer/notifications?category=bogus").status_code, 200)
        self.assertNotIn("Tola", page)

    def test_mark_read_is_private(self):
        mine = self.notes(self.lect)[0]["id"]
        theirs = self.notes(self.lect2)[0]["id"]
        self.assertEqual(self.post(f"/lecturer/notifications/{theirs}/read", client=self.lect_c, follow=False).status_code, 404)
        self.assertEqual(self.q("SELECT is_read FROM notifications WHERE id=?", (theirs,))[0]["is_read"], 0)
        self.assertEqual(self.post(f"/lecturer/notifications/{mine}/read", client=self.lect_c, follow=False).status_code, 302)
        self.assertEqual(self.q("SELECT is_read FROM notifications WHERE id=?", (mine,))[0]["is_read"], 1)
        self.assertEqual(self.lect_c.post("/lecturer/notifications/99999/read", data={"csrf_token": self.token(self.lect_c)}).status_code, 404)
        self.post("/lecturer/notifications/read-all", client=self.lect_c)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND is_read=0", (self.lect,))[0]["n"], 0)
        self.assertEqual(self.q("SELECT is_read FROM notifications WHERE id=?", (theirs,))[0]["is_read"], 0)
        self.assertIn("no unread notifications", self.post("/lecturer/notifications/read-all", client=self.lect_c).get_data(as_text=True))
        self.assertNotIn('title="Unread notifications"', self.html("/lecturer/", self.lect_c))

    def test_empty_notifications_for_a_new_lecturer(self):
        from models import create_user
        with self.app.app_context():
            create_user("Dr Fresh", "fresh@t.local", self.PASSWORD, "lecturer", staff_no="S8", department="PHY")
        self.assertIn("No notifications", self.html("/lecturer/notifications", self.login("fresh@t.local")))


# ===========================================================================
class FullTopicWorkflow(LecturerBase):
    """Student proposes, supervisor asks for changes, student revises, supervisor approves."""

    def test_end_to_end_through_the_websites_own_pages(self):
        # student proposes
        self.propose(title="Rural Clinic Booking System")
        tid = self.proposal_id(self.stu, "Rural Clinic Booking System")
        # lecturer is notified, sees it in the dashboard and queue
        self.assertIn("Rural Clinic Booking System", self.html("/lecturer/", self.lect_c))
        note_link = [n for n in self.notes(self.lect) if n["title"] == "Topic awaiting review"][0]["link"]
        # lecturer opens it from the notification link and requests a revision
        self.assertIn("Rural Clinic Booking System", self.html(note_link, self.lect_c))
        self.topic_decide(tid, "revision_requested", "Specify the target users.")
        student_page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Revision Requested", student_page); self.assertIn("Specify the target users.", student_page)
        self.assertIn("Revision requested", self.html("/student/notifications", self.stu_c))
        # student revises and resubmits; lecturer approves
        self.post(f"/student/proposals/{tid}/edit", {"title": "Rural Clinic Booking System", "description": DESC + " For rural patients."}, client=self.stu_c)
        self.topic_decide(tid, "approved", "Approved. Start with chapter one.")
        # the project is now backed by the approved topic, visible to everyone concerned
        project = self.q("SELECT * FROM projects WHERE student_id=?", (self.stu,))[0]
        self.assertEqual((project["topic_id"], project["title"]), (tid, "Rural Clinic Booking System"))
        self.assertIn("Approved", self.html("/student/project", self.stu_c))
        self.assertIn("Topic approved", self.html("/student/notifications", self.stu_c))
        self.assertIn("Approved", self.html(f"/admin/projects/{project['id']}"))
        self.assertIn("Rural Clinic Booking System", self.html("/lecturer/topic-reviews?tab=approved", self.lect_c))
        self.assertIn("Approved", self.html(f"/lecturer/projects/{project['id']}", self.lect_c))
        # student can no longer change the approved topic
        self.assertIn("cannot be changed without authorization", self.post(f"/student/proposals/{tid}/edit", {"title": "Changed Title Here", "description": DESC}, client=self.stu_c).get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
