"""Automated checks for Stage 5: student project management module."""

import re
import unittest
from datetime import date, timedelta

from database import get_db
from models import (
    add_feedback, create_user, ensure_deadline_notifications, review_topic,
)
from tests.test_stage4 import StageFourBase

PAST = (date.today() - timedelta(days=10)).isoformat()
SOON = (date.today() + timedelta(days=3)).isoformat()
FAR = (date.today() + timedelta(days=60)).isoformat()
DESC = "A detailed description of the project, long enough to pass validation."


class StageFiveBase(StageFourBase):
    def setUp(self):
        super().setUp()
        self.sid = self.make_session("2025/2026", current=True)
        self.stu_c = self.login("stu@t.local")     # Sam
        self.stu2_c = self.login("stu2@t.local")   # Tola
        self.lect_c = self.login("lect@t.local")

    def topic(self, title="Smart Irrigation", publish=True, session=None, desc=None):
        self.post("/admin/topics/create", {
            "title": title, "description": desc or f"Description of {title} project work.",
            "session_id": str(session or self.sid), **({"publish": "on"} if publish else {})})
        return self.q("SELECT id FROM project_topics WHERE title = ?", (title,))[0]["id"]

    def propose(self, client=None, title="Campus Navigation App", desc=DESC, **extra):
        return self.post("/student/propose-topic", {"title": title, "description": desc, **extra},
                         client=client or self.stu_c)

    def proposal_id(self, student=None, title=None):
        sql, params = "SELECT id FROM project_topics WHERE proposed_by = ?", [student or self.stu]
        if title:
            sql += " AND title = ?"; params.append(title)
        return self.q(sql + " ORDER BY id DESC", params)[0]["id"]

    def supervise(self, student=None, lecturer=None, title="Placeholder Project"):
        self.post("/admin/assignments/assign", {"student_id": str(student or self.stu),
                  "lecturer_id": str(lecturer or self.lect), "project_title": title})

    def review(self, tid, decision, comment="", reviewer=None):
        with self.app.app_context():
            return review_topic(tid, reviewer or self.lect, decision, comment)

    def notes(self, user):
        return self.q("SELECT * FROM notifications WHERE user_id = ? ORDER BY id", (user,))


# ===========================================================================
class AvailableTopics(StageFiveBase):
    def test_only_published_open_topics_are_listed(self):
        self.topic("Published One")
        self.topic("Draft Hidden", publish=False)
        arch = self.topic("Archived Hidden")
        self.post(f"/admin/topics/{arch}/archive")
        old = self.make_session("2019/2020", current=False, start="2019-09-01", end="2020-07-01")
        self.topic("Closed Session Topic", session=old)
        self.post(f"/admin/sessions/{old}/close")
        self.run_sql("INSERT INTO project_topics (title,description,proposed_by,session_id,status) VALUES ('Other Student Idea','x',?,?,'pending')", (self.stu2, self.sid))
        page = self.html("/student/topics", self.stu_c)
        self.assertIn("Published One", page)
        for hidden in ("Draft Hidden", "Archived Hidden", "Closed Session Topic", "Other Student Idea"):
            self.assertNotIn(hidden, page)
        self.assertRegex(page, r'Published topics</span>\s*<strong class="stat-value">1<')

    def test_search_description_and_detail(self):
        a = self.topic("Smart Irrigation", desc="Soil moisture sensors for farms.")
        self.topic("Chat Platform", desc="Realtime messaging for students.")
        self.assertIn("Smart Irrigation", self.html("/student/topics?search=moisture", self.stu_c))
        self.assertNotIn("Chat Platform", self.html("/student/topics?search=moisture", self.stu_c))
        self.assertIn("Chat Platform", self.html("/student/topics?search=CHAT", self.stu_c))
        self.assertIn("No topics found", self.html("/student/topics?search=zzzz", self.stu_c))
        self.assertIn("No topics found", self.html("/student/topics?search=%25", self.stu_c))
        detail = self.html(f"/student/topics/{a}", self.stu_c)
        self.assertIn("Soil moisture sensors for farms.", detail)
        self.assertIn("Available", detail)
        self.assertIn("Choose this topic", detail)

    def test_unavailable_topic_ids_are_404(self):
        draft = self.topic("Draft Hidden", publish=False)
        arch = self.topic("Archived Hidden"); self.post(f"/admin/topics/{arch}/archive")
        self.run_sql("INSERT INTO project_topics (title,description,proposed_by,session_id,status) VALUES ('Tola Idea','x',?,?,'pending')", (self.stu2, self.sid))
        tola = self.q("SELECT id FROM project_topics WHERE title='Tola Idea'")[0]["id"]
        for tid in (draft, arch, tola, 9999):
            self.assertEqual(self.stu_c.get(f"/student/topics/{tid}").status_code, 404, tid)
            r = self.post(f"/student/topics/{tid}/select", client=self.stu_c, follow=False)
            self.assertEqual(r.status_code, 302)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM projects")[0]["n"], 0)

    def test_select_creates_project_and_marks_availability(self):
        tid = self.topic("Smart Irrigation")
        r = self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        self.assertIn("now your project topic", r.get_data(as_text=True))
        p = self.q("SELECT * FROM projects")[0]
        self.assertEqual((p["student_id"], p["topic_id"], p["title"], p["session_id"], p["status"], p["lecturer_id"]),
                         (self.stu, tid, "Smart Irrigation", self.sid, "pending", None))
        self.assertIn("Your topic", self.html("/student/topics", self.stu_c))
        # another student now sees it as taken and cannot choose it
        other = self.html(f"/student/topics/{tid}", self.stu2_c)
        self.assertIn("Taken", other)
        self.assertNotIn("/select", other)               # no choose button for a taken topic
        self.assertIn("already been chosen", self.post(f"/student/topics/{tid}/select", client=self.stu2_c).get_data(as_text=True))
        self.assertEqual(len(self.q("SELECT id FROM projects")), 1)
        self.assertIn("Taken", self.html("/student/topics?availability=taken", self.stu2_c))
        self.assertNotIn("Smart Irrigation", self.html("/student/topics?availability=available", self.stu2_c))
        # admin monitoring reflects the choice
        self.assertIn("Smart Irrigation", self.html("/admin/projects"))

    def test_select_updates_existing_project_and_keeps_supervisor(self):
        self.supervise(self.stu, self.lect, "Placeholder Project")
        tid = self.topic("Smart Irrigation")
        self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        p = self.q("SELECT * FROM projects")[0]
        self.assertEqual((p["title"], p["topic_id"], p["lecturer_id"]), ("Smart Irrigation", tid, self.lect))
        self.assertEqual(len(self.q("SELECT id FROM projects")), 1)
        self.assertTrue(any("chose the topic" in n["message"] for n in self.notes(self.lect)))

    def test_selection_restrictions(self):
        a, b = self.topic("Topic Alpha One"), self.topic("Topic Beta Two")
        other = self.make_session("2026/2027", current=False, start="2026-09-01", end="2027-07-01")
        c = self.topic("Future Session Topic", session=other)
        self.assertIn("Not open", self.html(f"/student/topics/{c}", self.stu2_c))
        self.assertIn("not in the current academic session", self.post(f"/student/topics/{c}/select", client=self.stu2_c).get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM projects")[0]["n"], 0)
        self.post(f"/student/topics/{a}/select", client=self.stu_c)
        r = self.post(f"/student/topics/{b}/select", client=self.stu_c)
        self.assertIn("already have a project topic", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT topic_id FROM projects")[0]["topic_id"], a)
        self.assertIn("already your project topic", self.post(f"/student/topics/{a}/select", client=self.stu_c).get_data(as_text=True))
        # active proposal blocks selection
        self.propose(self.stu2_c)
        self.assertIn("pending review", self.post(f"/student/topics/{b}/select", client=self.stu2_c).get_data(as_text=True).lower())
        self.assertEqual(len(self.q("SELECT id FROM projects")), 1)
        # completed project
        self.run_sql("UPDATE projects SET topic_id = NULL, status = 'completed'")
        self.run_sql("DELETE FROM project_topics WHERE proposed_by IS NOT NULL")
        self.assertIn("completed", self.post(f"/student/topics/{b}/select", client=self.stu_c).get_data(as_text=True))

    def test_database_prevents_two_projects_sharing_a_topic(self):
        tid = self.topic("Smart Irrigation")
        self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        with self.app.app_context():
            with self.assertRaises(Exception):
                get_db().execute("INSERT INTO projects (title, student_id, topic_id) VALUES ('X', ?, ?)", (self.stu2, tid))


# ===========================================================================
class TopicProposalWorkflow(StageFiveBase):
    def test_submit_proposal_and_view_status_and_date(self):
        r = self.propose()
        text = r.get_data(as_text=True)
        self.assertIn("Pending Review", text)
        t = self.q("SELECT * FROM project_topics")[0]
        self.assertEqual((t["proposed_by"], t["status"], t["session_id"], t["title"]),
                         (self.stu, "pending", self.sid, "Campus Navigation App"))
        self.assertTrue(t["submitted_at"])
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Campus Navigation App", page)
        self.assertIn(date.today().isoformat(), page)
        self.assertIn("awaiting review", page)         # form replaced by explanation
        self.assertNotIn('name="title"', page)
        # admin sees the proposal with the same status
        self.assertIn("Campus Navigation App", self.html("/admin/topics?source=student&status=pending"))

    def test_validation_and_duplicates(self):
        for data, msg in (
            ({"title": "abc"}, "at least 5 characters"),
            ({"title": "T" * 250}, "200 characters"),
            ({"desc": "too short"}, "at least 20 characters"),
            ({"desc": "d" * 5100}, "5000 characters"),
            ({"title": "   "}, "at least 5 characters"),
        ):
            args = {"title": "Valid Proposal Title", "desc": DESC}; args.update(data)
            self.assertIn(msg, self.propose(title=args["title"], desc=args["desc"]).get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)
        self.topic("Smart Irrigation")
        self.assertIn("already exists", self.propose(self.stu2_c, title=" smart   IRRIGATION ").get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics WHERE proposed_by IS NOT NULL")[0]["n"], 0)

    def test_no_active_session_blocks_proposals(self):
        self.post(f"/admin/sessions/{self.sid}/close")
        text = self.propose().get_data(as_text=True)
        self.assertIn("No academic session is active", text)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)

    def test_form_cannot_set_status_owner_or_reviewer(self):
        self.propose(status="approved", proposed_by=str(self.stu2), reviewed_by=str(self.lect),
                     review_comment="Looks great", session_id="999", is_archived="1")
        t = self.q("SELECT * FROM project_topics")[0]
        self.assertEqual((t["status"], t["proposed_by"], t["reviewed_by"], t["review_comment"], t["session_id"], t["is_archived"]),
                         ("pending", self.stu, None, None, self.sid, 0))

    def test_cannot_submit_second_while_one_is_active(self):
        self.propose()
        r = self.propose(title="Another Idea Entirely")
        self.assertIn("awaiting review", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 1)

    def test_supervisor_is_notified_of_submission(self):
        self.supervise()
        self.propose()
        n = [x for x in self.notes(self.lect) if x["category"] == "topic"]
        self.assertEqual(len(n), 1)
        self.assertIn("Campus Navigation App", n[0]["message"])

    def test_no_supervisor_hint_shown(self):
        self.assertIn("You have no supervisor yet", self.html("/student/propose-topic", self.stu_c))
        self.supervise()
        self.assertNotIn("You have no supervisor yet", self.html("/student/propose-topic", self.stu_c))

    def test_revision_requested_edit_and_resubmit(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        # while pending: edit refused
        r = self.stu_c.get(f"/student/proposals/{tid}/edit")
        self.assertEqual(r.status_code, 302)
        self.assertIn("under review", self.post(f"/student/proposals/{tid}/edit", {"title": "Hijack Title Here", "description": DESC}, client=self.stu_c).get_data(as_text=True))
        self.assertEqual(self.q("SELECT title FROM project_topics")[0]["title"], "Campus Navigation App")
        ok, _ = self.review(tid, "revision_requested", "Narrow the scope to one campus.")
        self.assertTrue(ok)
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Revision Requested", page)
        self.assertIn("Narrow the scope to one campus.", page)
        self.assertIn("Edit and resubmit", page)
        edit = self.html(f"/student/proposals/{tid}/edit", self.stu_c)
        self.assertIn("Narrow the scope to one campus.", edit)
        # invalid edit keeps the status
        bad = self.post(f"/student/proposals/{tid}/edit", {"title": "x", "description": "short"}, client=self.stu_c)
        self.assertIn("at least 5 characters", bad.get_data(as_text=True))
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "revision_requested")
        # valid edit; extra fields ignored
        r = self.post(f"/student/proposals/{tid}/edit", {"title": "Campus Navigation App v2", "description": DESC + " Narrowed.",
                      "status": "approved", "reviewed_by": str(self.lect)}, client=self.stu_c)
        self.assertIn("resubmitted", r.get_data(as_text=True))
        t = self.q("SELECT * FROM project_topics")[0]
        self.assertEqual((t["status"], t["title"], t["review_comment"], t["reviewed_by"]), ("pending", "Campus Navigation App v2", None, None))
        self.assertIn("Pending Review", self.html("/student/propose-topic", self.stu_c))
        self.assertTrue(any("resubmitted" in n["message"] for n in self.notes(self.lect)))
        # cannot edit again until another revision request
        self.assertEqual(self.stu_c.get(f"/student/proposals/{tid}/edit").status_code, 302)

    def test_rejected_proposal_is_final_but_student_can_propose_again(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        self.review(tid, "rejected", "Not feasible in one semester.")
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Rejected", page)
        self.assertIn("Not feasible in one semester.", page)
        self.assertIn("Submit for review", page)                      # new proposal allowed
        self.assertIn("was rejected", self.post(f"/student/proposals/{tid}/edit", {"title": "Revived Title Here", "description": DESC}, client=self.stu_c).get_data(as_text=True))
        self.assertEqual(self.q("SELECT status, title FROM project_topics WHERE id=?", (tid,))[0], {"status": "rejected", "title": "Campus Navigation App"})
        self.propose(title="Better Scoped Idea")
        self.assertEqual(len(self.q("SELECT id FROM project_topics WHERE proposed_by=?", (self.stu,))), 2)
        # a rejected title may be reused by the same student
        self.review(self.proposal_id(title="Better Scoped Idea"), "rejected", "No.")
        self.assertIn("Pending Review", self.propose(title="Campus Navigation App").get_data(as_text=True))

    def test_approved_topic_cannot_be_changed_by_student(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        ok, _ = self.review(tid, "approved")
        self.assertTrue(ok)
        before = self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0]
        self.assertEqual(self.stu_c.get(f"/student/proposals/{tid}/edit").status_code, 302)
        r = self.post(f"/student/proposals/{tid}/edit", {"title": "Changed After Approval", "description": DESC + " changed"}, client=self.stu_c)
        self.assertIn("cannot be changed without authorization", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0], before)
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("already have a project topic", page)
        self.assertIn("Approved", page)
        self.assertNotIn('name="title"', page)             # no form to change it
        # project now carries the approved topic
        p = self.q("SELECT * FROM projects")[0]
        self.assertEqual((p["topic_id"], p["title"], p["description"]), (tid, "Campus Navigation App", DESC))
        # and the student cannot propose or choose another topic
        self.assertIn("already have a project topic", self.propose(title="Second Topic Idea").get_data(as_text=True))
        other = self.topic("Smart Irrigation")
        self.assertIn("already have a project topic", self.post(f"/student/topics/{other}/select", client=self.stu_c).get_data(as_text=True))

    def test_review_rules_are_enforced_in_the_model(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        self.assertFalse(self.review(tid, "approved", reviewer=self.lect2)[0])        # not the supervisor
        self.assertFalse(self.review(tid, "approved", reviewer=self.stu)[0])          # a student
        self.assertFalse(self.review(tid, "approved", reviewer=self.admin_id)[0])     # an admin
        self.assertFalse(self.review(tid, "rejected", "")[0])                          # comment required
        self.assertFalse(self.review(tid, "revision_requested", "  ")[0])
        self.assertFalse(self.review(tid, "published")[0])                             # unknown decision
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "pending")
        self.assertTrue(self.review(tid, "approved")[0])
        self.assertFalse(self.review(tid, "rejected", "late change")[0])               # already decided
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "approved")
        # an admin-created topic is not a proposal and cannot be reviewed
        admin_topic = self.topic("Smart Irrigation")
        self.assertFalse(self.review(admin_topic, "approved")[0])


# ===========================================================================
class OwnershipAndSecurity(StageFiveBase):
    def test_other_students_proposal_is_hidden_and_untouchable(self):
        self.supervise(self.stu, self.lect)
        self.propose(self.stu_c)
        tid = self.proposal_id(self.stu)
        self.review(tid, "revision_requested", "Add detail.")
        before = self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0]
        self.assertEqual(self.stu2_c.get(f"/student/proposals/{tid}/edit").status_code, 404)
        r = self.post(f"/student/proposals/{tid}/edit", {"title": "Stolen Title Here", "description": DESC}, client=self.stu2_c, follow=False)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0], before)
        page = self.html("/student/propose-topic", self.stu2_c)
        self.assertNotIn("Campus Navigation App", page)
        self.assertNotIn("Add detail.", page)
        self.assertEqual(self.stu2_c.get("/student/proposals/9999/edit").status_code, 404)

    def test_my_project_shows_only_own_data(self):
        self.supervise(self.stu, self.lect, "Sam Secret Project")
        self.supervise(self.stu2, self.lect2, "Tola Private Project")
        pid = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]
        self.run_sql("INSERT INTO milestones (project_id,title,due_date) VALUES (?,?,?)", (pid, "Sam Only Milestone", FAR))
        self.run_sql("INSERT INTO feedback (project_id,lecturer_id,student_id,message) VALUES (?,?,?,?)", (pid, self.lect, self.stu, "Sam only feedback"))
        mine = self.html("/student/project", self.stu_c)
        self.assertIn("Sam Secret Project", mine)
        self.assertIn("Sam Only Milestone", mine)
        theirs = self.html("/student/project", self.stu2_c)
        self.assertIn("Tola Private Project", theirs)
        for leaked in ("Sam Secret Project", "Sam Only Milestone", "Sam only feedback"):
            self.assertNotIn(leaked, theirs)
        # no route accepts a project or student id
        for path in (f"/student/project/{pid}", f"/student/project?id={pid}&student_id={self.stu}"):
            r = self.stu2_c.get(path)
            if r.status_code == 200:
                self.assertNotIn("Sam Secret Project", r.get_data(as_text=True))
            else:
                self.assertEqual(r.status_code, 404)

    def test_student_cannot_change_assignment_or_status(self):
        self.supervise(self.stu, self.lect)
        pid = self.q("SELECT id FROM projects")[0]["id"]
        before = self.q("SELECT * FROM projects")[0]
        attempts = [
            ("/student/project", {"status": "completed", "lecturer_id": str(self.lect2), "topic_id": "5"}),
            ("/student/propose-topic", {"lecturer_id": str(self.lect2), "status": "completed"}),
            (f"/admin/projects/{pid}/status", {"status": "completed"}),
            ("/admin/assignments/assign", {"student_id": str(self.stu), "lecturer_id": str(self.lect2)}),
            (f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)}),
        ]
        for path, data in attempts:
            r = self.post(path, data, client=self.stu_c, follow=False)
            # 200 is the proposal form re-rendering its own validation errors
            self.assertIn(r.status_code, (200, 302, 400, 404, 405), path)
            if r.status_code == 200:
                self.assertEqual(path, "/student/propose-topic")
        after = self.q("SELECT * FROM projects")[0]
        self.assertEqual((after["lecturer_id"], after["status"], after["topic_id"]),
                         (before["lecturer_id"], before["status"], before["topic_id"]))
        self.assertEqual(len(self.q("SELECT id FROM lecturer_assignments")), 1)

    def test_student_cannot_approve_own_topic(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        for path in (f"/student/proposals/{tid}/approve", f"/student/proposals/{tid}/review",
                     f"/lecturer/topic-reviews/{tid}/approve", f"/admin/topics/{tid}/publish"):
            r = self.post(path, {"decision": "approved", "status": "approved"}, client=self.stu_c, follow=False)
            self.assertIn(r.status_code, (302, 404, 405), path)
        self.assertEqual(self.q("SELECT status FROM project_topics WHERE id=?", (tid,))[0]["status"], "pending")
        self.assertIsNone(self.q("SELECT topic_id FROM projects")[0]["topic_id"])

    def test_notifications_are_private(self):
        self.supervise(self.stu, self.lect)
        mine = self.notes(self.stu)[0]["id"]
        # Tola cannot mark Sam's notification read, nor see it
        r = self.post(f"/student/notifications/{mine}/read", client=self.stu2_c, follow=False)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.q("SELECT is_read FROM notifications WHERE id=?", (mine,))[0]["is_read"], 0)
        self.assertNotIn("Supervisor assigned", self.html("/student/notifications", self.stu2_c))
        self.post("/student/notifications/read-all", client=self.stu2_c)
        self.assertEqual(self.q("SELECT is_read FROM notifications WHERE id=?", (mine,))[0]["is_read"], 0)

    def test_access_control_for_student_pages(self):
        paths = ["/student/topics", "/student/propose-topic", "/student/project", "/student/notifications"]
        posts = ["/student/propose-topic", "/student/topics/1/select", "/student/proposals/1/edit",
                 "/student/notifications/1/read", "/student/notifications/read-all"]
        anon = self.app.test_client()
        for p in paths:
            r = anon.get(p); self.assertEqual(r.status_code, 302, p); self.assertIn("/login", r.headers["Location"])
        for p in posts:
            r = self.post(p, client=anon, follow=False); self.assertEqual(r.status_code, 302, p); self.assertIn("/login", r.headers["Location"])
        for client, home in ((self.admin, "/admin"), (self.lect_c, "/lecturer")):
            for p in paths:
                r = client.get(p); self.assertEqual(r.status_code, 302, p); self.assertTrue(r.headers["Location"].startswith(home), p)
            for p in posts:
                r = self.post(p, {"title": "Sneaky Title", "description": DESC}, client=client, follow=False)
                self.assertEqual(r.status_code, 302, p); self.assertTrue(r.headers["Location"].startswith(home), p)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM project_topics")[0]["n"], 0)

    def test_post_without_csrf_token_rejected(self):
        tid = self.topic("Smart Irrigation")
        for p in ("/student/propose-topic", f"/student/topics/{tid}/select", "/student/notifications/read-all"):
            self.assertEqual(self.stu_c.post(p, data={"title": "x"}).status_code, 400, p)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM projects")[0]["n"], 0)

    def test_user_input_is_escaped(self):
        self.propose(title="<script>alert(1)</script> Title", desc="<b>bold</b> " + DESC)
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)


# ===========================================================================
class MyProjectPage(StageFiveBase):
    def test_empty_state_without_project(self):
        page = self.html("/student/project", self.stu_c)
        self.assertIn("You do not have a project yet", page)
        self.assertIn("Browse available topics", page)

    def test_shows_all_required_information(self):
        self.supervise(self.stu, self.lect, "Placeholder")
        self.propose()
        tid = self.proposal_id()
        self.review(tid, "approved")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        self.run_sql("INSERT INTO milestones (project_id,title,description,due_date,status) VALUES (?,?,?,?,?)", (pid, "Chapter One", "First chapter draft", FAR, "pending"))
        self.run_sql("INSERT INTO submissions (project_id,student_id,document_type,original_name,stored_name,status,version) VALUES (?,?,?,?,?,?,?)", (pid, self.stu, "Proposal", "prop.pdf", "s1", "approved", 1))
        with self.app.app_context():
            sub = get_db().execute("SELECT id FROM submissions").fetchone()[0]
            self.assertTrue(add_feedback(pid, self.lect, "Good structure, expand section 2.", sub)[0])
        page = self.html("/student/project", self.stu_c)
        for text in ("Campus Navigation App", DESC, "2025/2026", "Dr Lola Lecturer", "Approved", "Pending",
                     "Chapter One", "First chapter draft", FAR, "Proposal", "prop.pdf", "v1",
                     "Good structure, expand section 2.", "Dr Lola Lecturer"):
            self.assertIn(text, page)
        self.assertIn("Project status is set by the project office", page)
        # the page is read-only: nothing on it lets the student change project data
        self.assertNotIn("/status", page)

    def test_selected_published_topic_shows_as_approved(self):
        tid = self.topic("Smart Irrigation")
        self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        page = self.html("/student/project", self.stu_c)
        self.assertIn("Smart Irrigation", page)
        self.assertIn("Approved", page)
        self.assertIn("Not assigned yet", page)

    def test_progress_comes_only_from_milestones(self):
        self.supervise(self.stu, self.lect, "Placeholder")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        page = self.html("/student/project", self.stu_c)
        self.assertIn("no progress to show", page)
        self.assertNotRegex(page, r"\d+% of milestones")
        for title, due, status in (("A", PAST, "completed"), ("B", FAR, "pending"), ("C", PAST, "pending"), ("D", FAR, "pending")):
            self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (pid, title, due, status))
        page = self.html("/student/project", self.stu_c)
        self.assertIn("25% of milestones completed", page)
        self.assertIn("1 of 4", page)
        self.assertIn("3</strong><small>still pending, 1 overdue", page)
        self.assertIn("Overdue", page)
        self.run_sql("UPDATE milestones SET status='completed'")
        self.assertIn("100% of milestones completed", self.html("/student/project", self.stu_c))
        # submissions alone never move the percentage
        self.run_sql("DELETE FROM milestones")
        self.run_sql("INSERT INTO submissions (project_id,student_id,document_type,original_name,stored_name,status) VALUES (?,?,?,?,?,?)", (pid, self.stu, "Chapter", "c.pdf", "s", "approved"))
        page = self.html("/student/project", self.stu_c)
        self.assertIn("no progress to show", page)

    def test_dashboard_and_nav_still_work(self):
        for p in ("/student/", "/student/topics", "/student/propose-topic", "/student/project", "/student/notifications"):
            page = self.html(p, self.stu_c)
            self.assertEqual(len(re.findall(r'class="sidebar-link active"', page)), 1, p)


# ===========================================================================
class Notifications(StageFiveBase):
    def test_assignment_notifications(self):
        self.supervise(self.stu, self.lect)
        n = self.notes(self.stu)
        self.assertEqual((len(n), n[0]["category"], n[0]["is_read"]), (1, "assignment", 0))
        self.assertIn("Dr Lola Lecturer has been assigned", n[0]["message"])
        self.assertEqual(self.notes(self.lect)[0]["title"], "New student assigned")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        self.post(f"/admin/assignments/{pid}/change", {"lecturer_id": str(self.lect2)})
        stu = self.notes(self.stu)
        self.assertEqual(len(stu), 2)
        self.assertIn("changed to Dr Bayo Second", stu[1]["message"])
        self.assertEqual(self.notes(self.lect2)[0]["title"], "New student assigned")
        self.assertEqual(self.notes(self.lect)[-1]["title"], "Student reassigned")
        # failed/duplicate assignment creates nothing
        self.post("/admin/assignments/assign", {"student_id": str(self.stu), "lecturer_id": str(self.lect2)})
        self.assertEqual(len(self.notes(self.stu)), 2)

    def test_topic_decision_notifications_appear_for_the_student(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        self.review(tid, "revision_requested", "Please add a literature review.")
        self.post(f"/student/proposals/{tid}/edit", {"title": "Campus Navigation App", "description": DESC + " Added review."}, client=self.stu_c)
        self.review(tid, "rejected", "Out of scope.")
        self.propose(title="Second Attempt Topic")
        self.review(self.proposal_id(title="Second Attempt Topic"), "approved")
        page = self.html("/student/notifications", self.stu_c)
        for text in ("Revision requested", "Please add a literature review.", "Topic rejected", "Out of scope.",
                     "Topic approved", "Second Attempt Topic", "Supervisor assigned"):
            self.assertIn(text, page)
        topics_only = self.html("/student/notifications?category=topic", self.stu_c)
        self.assertIn("Topic approved", topics_only)
        self.assertNotIn("Supervisor assigned", topics_only)
        self.assertEqual(self.stu_c.get("/student/notifications?category=bogus").status_code, 200)

    def test_feedback_notification_and_rules(self):
        self.supervise(self.stu, self.lect, "Placeholder")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        with self.app.app_context():
            self.assertFalse(add_feedback(pid, self.lect2, "not my student")[0])
            self.assertFalse(add_feedback(pid, self.lect, "   ")[0])
            self.assertFalse(add_feedback(pid, self.lect, "msg", submission_id=999)[0])
            self.assertTrue(add_feedback(pid, self.lect, "Nice work on the draft.")[0])
        page = self.html("/student/notifications?category=feedback", self.stu_c)
        self.assertIn("New feedback", page)
        self.assertIn("Nice work on the draft.", self.html("/student/project", self.stu_c))

    def test_deadline_notifications_use_real_milestones_only(self):
        self.supervise(self.stu, self.lect, "Placeholder")
        pid = self.q("SELECT id FROM projects")[0]["id"]
        self.assertNotIn("Upcoming deadline", self.html("/student/notifications", self.stu_c))
        for title, due, status in (("Due Soon Draft", SOON, "pending"), ("Far Away Draft", FAR, "pending"),
                                   ("Late Draft", PAST, "pending"), ("Finished Draft", SOON, "completed")):
            self.run_sql("INSERT INTO milestones (project_id,title,due_date,status) VALUES (?,?,?,?)", (pid, title, due, status))
        page = self.html("/student/notifications?category=deadline", self.stu_c)
        self.assertIn("Upcoming deadline", page)
        self.assertIn("Due Soon Draft", page)
        self.assertIn(SOON, page)
        for absent in ("Far Away Draft", "Late Draft", "Finished Draft"):
            self.assertNotIn(absent, page)
        # revisiting does not duplicate
        self.html("/student/notifications", self.stu_c); self.html("/student/", self.stu_c)
        self.assertEqual(len([n for n in self.notes(self.stu) if n["category"] == "deadline"]), 1)
        # a changed due date produces a fresh reminder
        self.run_sql("UPDATE milestones SET due_date = ? WHERE title = 'Due Soon Draft'", ((date.today() + timedelta(days=5)).isoformat(),))
        self.html("/student/notifications", self.stu_c)
        self.assertEqual(len([n for n in self.notes(self.stu) if n["category"] == "deadline"]), 2)
        # other students get nothing
        self.assertEqual(len([n for n in self.notes(self.stu2) if n["category"] == "deadline"]), 0)

    def test_unread_count_and_mark_read(self):
        self.supervise(self.stu, self.lect)
        shell = self.html("/student/", self.stu_c)
        self.assertIn('title="Unread notifications">1<', shell)
        page = self.html("/student/notifications", self.stu_c)
        self.assertIn("New", page); self.assertIn("1 unread", page)
        nid = self.notes(self.stu)[0]["id"]
        r = self.post(f"/student/notifications/{nid}/read", client=self.stu_c)
        self.assertIn("0 unread", r.get_data(as_text=True))
        self.assertNotIn('title="Unread notifications"', self.html("/student/", self.stu_c))
        self.assertEqual(self.stu_c.post("/student/notifications/9999/read", data={"csrf_token": self.token(self.stu_c)}).status_code, 404)
        # mark all
        self.post("/admin/assignments/%d/change" % self.q("SELECT id FROM projects")[0]["id"], {"lecturer_id": str(self.lect2)})
        self.assertIn("1 unread", self.html("/student/notifications", self.stu_c))
        self.assertIn("Marked 1 notification(s) as read", self.post("/student/notifications/read-all", client=self.stu_c).get_data(as_text=True))
        self.assertIn("no unread notifications", self.post("/student/notifications/read-all", client=self.stu_c).get_data(as_text=True))

    def test_empty_notifications_page(self):
        self.assertIn("No notifications", self.html("/student/notifications", self.stu_c))


# ===========================================================================
class FullStudentJourney(StageFiveBase):
    """One student from account to approved topic, as the project would run."""

    def test_end_to_end(self):
        # student has no project; proposes a topic; no supervisor yet
        self.assertIn("You do not have a project yet", self.html("/student/project", self.stu_c))
        self.propose()
        tid = self.proposal_id()
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "pending")
        # admin assigns a supervisor: student and lecturer are notified
        self.supervise(self.stu, self.lect, "Awaiting Topic Approval")
        self.assertIn("Dr Lola Lecturer", self.html("/student/project", self.stu_c))
        # supervisor asks for changes; student revises and resubmits
        self.review(tid, "revision_requested", "Be specific about the platform.")
        self.post(f"/student/proposals/{tid}/edit", {"title": "Campus Navigation Android App", "description": DESC + " Android only."}, client=self.stu_c)
        # supervisor approves
        self.assertTrue(self.review(tid, "approved")[0])
        page = self.html("/student/project", self.stu_c)
        for text in ("Campus Navigation Android App", "Approved", "Dr Lola Lecturer", "2025/2026"):
            self.assertIn(text, page)
        # admin deadlines flow through to the student's milestones and reminders
        pid = self.q("SELECT id FROM projects")[0]["id"]
        self.post("/admin/deadlines/create", {"scope": "project", "project_id": str(pid), "title": "Chapter One Draft", "due_date": SOON})
        self.assertIn("Chapter One Draft", self.html("/student/project", self.stu_c))
        self.assertIn("Chapter One Draft", self.html("/student/notifications", self.stu_c))
        # admin marks the milestone complete: progress moves from real data
        mid = self.q("SELECT id FROM milestones")[0]["id"]
        self.post(f"/admin/deadlines/{mid}/edit", {"title": "Chapter One Draft", "due_date": SOON, "status": "completed"})
        self.assertIn("100% of milestones completed", self.html("/student/project", self.stu_c))
        # admin's monitoring view agrees
        monitor = self.html("/admin/projects")
        self.assertIn("Campus Navigation Android App", monitor)
        self.assertIn("100%", monitor)
        # full notification history for the student
        titles = [n["title"] for n in self.notes(self.stu)]
        for t in ("Supervisor assigned", "Revision requested", "Topic approved", "Upcoming deadline"):
            self.assertIn(t, titles)


class WithdrawProposal(StageFiveBase):
    """A student must never be stuck behind an unresponsive supervisor."""

    def withdraw(self, tid, client=None, follow=True):
        return self.post(f"/student/proposals/{tid}/withdraw", client=client or self.stu_c, follow=follow)

    def test_withdraw_pending_proposal_unblocks_the_student(self):
        self.supervise()
        self.propose()
        tid = self.proposal_id()
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Withdraw", page)
        self.assertIn("You can withdraw it below", page)
        self.assertNotIn('name="title"', page)                         # blocked while pending
        r = self.withdraw(tid)
        self.assertIn("was withdrawn", r.get_data(as_text=True))
        row = self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0]
        self.assertEqual((row["status"], row["reviewed_by"], row["review_comment"]), ("rejected", None, "Withdrawn by the student."))
        self.assertTrue(row["withdrawn_at"])
        page = self.html("/student/propose-topic", self.stu_c)
        self.assertIn("Withdrawn", page)
        self.assertNotIn("Withdraw</button>", page)                    # nothing left to withdraw
        self.assertIn('name="title"', page)                            # can propose again
        # may reuse the same title, and can choose a published topic instead
        self.assertIn("Pending Review", self.propose().get_data(as_text=True))
        self.withdraw(self.proposal_id())
        pub = self.topic("Smart Irrigation")
        self.assertIn("now your project topic", self.post(f"/student/topics/{pub}/select", client=self.stu_c).get_data(as_text=True))

    def test_withdraw_revision_requested_proposal(self):
        self.supervise(); self.propose(); tid = self.proposal_id()
        self.review(tid, "revision_requested", "Needs more detail.")
        self.assertIn("was withdrawn", self.withdraw(tid).get_data(as_text=True))
        self.assertEqual(self.q("SELECT withdrawn_at IS NOT NULL AS w FROM project_topics")[0]["w"], 1)
        self.assertEqual(self.stu_c.get(f"/student/proposals/{tid}/edit").status_code, 302)

    def test_withdrawn_proposal_leaves_the_review_path(self):
        self.supervise(); self.propose(); tid = self.proposal_id()
        self.withdraw(tid)
        ok, msg = self.review(tid, "approved")
        self.assertFalse(ok)
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "rejected")
        self.assertIsNone(self.q("SELECT topic_id FROM projects")[0]["topic_id"])
        # the lecturer is told
        self.assertTrue(any(n["title"] == "Topic withdrawn" and "Campus Navigation App" in n["message"] for n in self.notes(self.lect)))
        # not a pending approval for admin, and labelled Withdrawn (not Rejected)
        self.assertRegex(self.html("/admin/"), r"Pending topic approvals</span>\s*<strong class=\"stat-value\">0<")
        topics = self.html("/admin/topics?source=student")
        self.assertIn("Withdrawn", topics)
        self.assertNotIn("badge-rejected", topics)
        self.assertIn("Campus Navigation App", self.html("/admin/topics?status=withdrawn"))
        self.assertNotIn("Campus Navigation App", self.html("/admin/topics?status=rejected"))
        self.assertNotIn("Campus Navigation App", self.html("/admin/topics?status=pending"))
        self.assertIn("Withdrawn", self.html("/student/", self.stu_c))
        self.assertIn("Withdrawn", self.html(f"/admin/projects/{self.q('SELECT id FROM projects')[0]['id']}"))

    def test_decision_after_withdrawal_cannot_overwrite_it(self):
        """Even if a lecturer's page was opened before the withdrawal."""
        self.supervise(); self.propose(); tid = self.proposal_id()
        self.withdraw(tid)
        for decision, comment in (("approved", ""), ("rejected", "x"), ("revision_requested", "x")):
            self.assertFalse(self.review(tid, decision, comment)[0])
        self.assertEqual(self.q("SELECT withdrawn_at IS NOT NULL AS w, status FROM project_topics")[0], {"w": 1, "status": "rejected"})

    def test_cannot_withdraw_approved_rejected_or_already_withdrawn(self):
        self.supervise(); self.propose(); tid = self.proposal_id()
        self.review(tid, "approved")
        before = self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0]
        self.assertIn("can no longer be withdrawn", self.withdraw(tid).get_data(as_text=True))
        self.assertEqual(self.q("SELECT * FROM project_topics WHERE id=?", (tid,))[0], before)
        self.assertEqual(self.q("SELECT topic_id FROM projects")[0]["topic_id"], tid)
        # rejected by the supervisor
        self.run_sql("UPDATE projects SET topic_id = NULL"); self.run_sql("DELETE FROM project_topics")
        self.propose(title="Second Idea Entirely"); t2 = self.proposal_id()
        self.review(t2, "rejected", "No.")
        self.assertIn("can no longer be withdrawn", self.withdraw(t2).get_data(as_text=True))
        self.assertEqual(self.q("SELECT review_comment, withdrawn_at FROM project_topics WHERE id=?", (t2,))[0], {"review_comment": "No.", "withdrawn_at": None})
        # withdrawing twice
        self.propose(title="Third Idea Entirely"); t3 = self.proposal_id()
        self.withdraw(t3)
        self.assertIn("can no longer be withdrawn", self.withdraw(t3).get_data(as_text=True))

    def test_cannot_withdraw_someone_elses_proposal(self):
        self.propose(self.stu_c); tid = self.proposal_id(self.stu)
        self.assertEqual(self.withdraw(tid, self.stu2_c, follow=False).status_code, 404)
        self.assertEqual(self.withdraw(9999, self.stu_c, follow=False).status_code, 404)
        row = self.q("SELECT status, withdrawn_at FROM project_topics WHERE id=?", (tid,))[0]
        self.assertEqual((row["status"], row["withdrawn_at"]), ("pending", None))

    def test_withdraw_requires_post_csrf_and_student_role(self):
        self.propose(); tid = self.proposal_id()
        self.assertEqual(self.stu_c.get(f"/student/proposals/{tid}/withdraw").status_code, 405)
        self.assertEqual(self.stu_c.post(f"/student/proposals/{tid}/withdraw", data={}).status_code, 400)
        anon = self.app.test_client()
        r = self.post(f"/student/proposals/{tid}/withdraw", client=anon, follow=False)
        self.assertIn("/login", r.headers["Location"])
        for client, home in ((self.admin, "/admin"), (self.lect_c, "/lecturer")):
            r = self.post(f"/student/proposals/{tid}/withdraw", client=client, follow=False)
            self.assertTrue(r.headers["Location"].startswith(home))
        self.assertEqual(self.q("SELECT status, withdrawn_at FROM project_topics")[0], {"status": "pending", "withdrawn_at": None})

    def test_withdraw_without_a_supervisor_needs_no_notification(self):
        self.propose(); tid = self.proposal_id()
        self.assertIn("was withdrawn", self.withdraw(tid).get_data(as_text=True))
        self.assertEqual([n for n in self.q("SELECT * FROM notifications") if n["title"] == "Topic withdrawn"], [])


class AssignmentWithoutProject(StageFiveBase):
    """Assigning a supervisor must not force the admin to invent a title."""

    def assign(self, student, lecturer, title=""):
        return self.post("/admin/assignments/assign", {"student_id": str(student), "lecturer_id": str(lecturer), "project_title": title})

    def test_assign_without_title_uses_students_proposal(self):
        self.propose()
        r = self.assign(self.stu, self.lect)
        self.assertIn("is now supervising", r.get_data(as_text=True))
        p = self.q("SELECT * FROM projects")[0]
        self.assertEqual((p["title"], p["lecturer_id"], p["topic_id"]), ("Campus Navigation App", self.lect, None))
        # the proposal is still pending, now visible to the new supervisor's review
        self.assertEqual(self.q("SELECT status FROM project_topics")[0]["status"], "pending")
        self.assertTrue(self.review(self.proposal_id(), "approved")[0])
        self.assertEqual(self.q("SELECT topic_id FROM projects")[0]["topic_id"], self.proposal_id())

    def test_assign_without_title_or_proposal_uses_placeholder_then_topic_replaces_it(self):
        r = self.assign(self.stu, self.lect)
        self.assertIn("is now supervising", r.get_data(as_text=True))
        self.assertEqual(self.q("SELECT title FROM projects")[0]["title"], "Untitled project (Sam Student)")
        tid = self.topic("Smart Irrigation")
        self.post(f"/student/topics/{tid}/select", client=self.stu_c)
        self.assertEqual(self.q("SELECT title FROM projects")[0]["title"], "Smart Irrigation")

    def test_admin_typed_title_still_wins_and_is_validated(self):
        self.propose()
        self.assertIn("at least 5 characters", self.assign(self.stu, self.lect, "abc").get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM projects")[0]["n"], 0)
        self.assign(self.stu, self.lect, "Admin Chosen Title")
        self.assertEqual(self.q("SELECT title FROM projects")[0]["title"], "Admin Chosen Title")

    def test_rejected_proposal_title_is_not_reused(self):
        self.propose(); tid = self.proposal_id()
        self.run_sql("INSERT INTO projects (title, student_id, lecturer_id, session_id) VALUES ('tmp', ?, ?, ?)", (self.stu2, self.lect, self.sid))
        self.run_sql("UPDATE project_topics SET status = 'rejected' WHERE id = ?", (tid,))
        self.assign(self.stu, self.lect)
        self.assertEqual(self.q("SELECT title FROM projects WHERE student_id = ?", (self.stu,))[0]["title"], "Untitled project (Sam Student)")


class MigrationAndDashboard(StageFiveBase):
    def test_dashboard_topic_status_after_proposal(self):
        self.propose()
        self.assertIn("Campus Navigation App", self.html("/student/", self.stu_c))

    def test_existing_database_gets_stage5_columns(self):
        import os, sqlite3
        from app import create_app
        path = os.path.join(self.temp_dir.name, "old5.db")
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, password_hash TEXT, role TEXT,
                matric_no TEXT, staff_no TEXT, department TEXT, level TEXT, phone TEXT, is_active INTEGER DEFAULT 1,
                must_change_password INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE notifications (id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, message TEXT, link TEXT,
                is_read INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO notifications (user_id, title, message) VALUES (1, 'Old', 'Kept');
        """)
        con.commit(); con.close()
        app = create_app({"TESTING": True, "DATABASE": path, "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "u5"), "SECRET_KEY": "k"})
        with app.app_context():
            db = get_db()
            self.assertIn("category", [r["name"] for r in db.execute("PRAGMA table_info(notifications)")])
            self.assertIn("submitted_at", [r["name"] for r in db.execute("PRAGMA table_info(project_topics)")])
            self.assertEqual(db.execute("SELECT title, category FROM notifications").fetchone()[:], ("Old", "general"))


if __name__ == "__main__":
    unittest.main()
