"""Automated checks for Stage 6: document submissions and lecturer review."""

import io
import os
import sqlite3
import unittest
import zipfile

from app import create_app
from database import get_db
from tests.test_stage5 import StageFiveBase

PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


def make_docx(extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


DOCX = make_docx()


class StageSixBase(StageFiveBase):
    def setUp(self):
        super().setUp()
        self.lect2_c = self.login("lect2@t.local")
        self.supervise(self.stu, self.lect, "Sam Project Title")
        self.project = self.q("SELECT id FROM projects WHERE student_id=?", (self.stu,))[0]["id"]

    # -- helpers ---------------------------------------------------------
    def upload(self, doc="Chapter One", data=PDF, name="chapter1.pdf", client=None, follow=True, **extra):
        client = client or self.stu_c
        payload = {"csrf_token": self.token(client), "document_type": doc, "file": (io.BytesIO(data), name)}
        payload.update(extra)
        return client.post("/student/submit", data=payload, content_type="multipart/form-data", follow_redirects=follow)

    def subs(self, where="1=1", params=()):
        return self.q(f"SELECT * FROM submissions WHERE {where} ORDER BY id", params)

    def upload_dir(self):
        return os.path.join(self.app.config["UPLOAD_FOLDER"], "submissions")

    def files_on_disk(self):
        d = self.upload_dir()
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def decide(self, sid, action, comment="", client=None, follow=True):
        return self.post(f"/lecturer/submissions/{sid}/review", {"action": action, "comment": comment},
                         client=client or self.lect_c, follow=follow)

    def subid(self, doc="Chapter One", version=1):
        return self.subs("document_type=? AND version=?", (doc, version))[0]["id"]


# ===========================================================================
class UploadValidation(StageSixBase):
    def test_upload_pdf_and_docx_are_stored_and_recorded(self):
        r = self.upload("Project Proposal", PDF, "My Proposal.pdf")
        self.assertIn("version 1) was uploaded", r.get_data(as_text=True))
        r = self.upload("Chapter One", DOCX, "chapter one.docx")
        self.assertIn("was uploaded", r.get_data(as_text=True))
        rows = self.subs()
        self.assertEqual(len(rows), 2)
        for row, doc, ext, content in ((rows[0], "Project Proposal", "pdf", PDF), (rows[1], "Chapter One", "docx", DOCX)):
            self.assertEqual((row["student_id"], row["project_id"], row["document_type"], row["version"], row["status"]),
                             (self.stu, self.project, doc, 1, "submitted"))
            self.assertRegex(row["stored_name"], r"^[0-9a-f]{32}\." + ext + "$")
            self.assertEqual(row["file_size"], len(content))
            self.assertTrue(row["submitted_at"])
            with open(os.path.join(self.upload_dir(), row["stored_name"]), "rb") as fh:
                self.assertEqual(fh.read(), content)
        self.assertEqual(rows[0]["original_name"], "My_Proposal.pdf")
        self.assertEqual(len(self.files_on_disk()), 2)

    def test_all_seven_document_types_can_be_uploaded(self):
        types = ["Project Proposal", "Chapter One", "Chapter Two", "Chapter Three", "Chapter Four", "Chapter Five", "Final Project Document"]
        for t in types:
            self.assertIn("was uploaded", self.upload(t).get_data(as_text=True), t)
        self.assertEqual([r["document_type"] for r in self.subs()], types)

    def rejected(self, text, **kw):
        before = len(self.files_on_disk())
        page = self.upload(**kw).get_data(as_text=True)
        self.assertIn(text, page)
        self.assertEqual(self.subs(), [], "a refused upload must create no record")
        self.assertEqual(len(self.files_on_disk()), before, "a refused upload must leave no file behind")

    def test_disallowed_extensions_and_executables_rejected(self):
        for name in ("notes.txt", "photo.png", "macro.docm", "old.doc", "archive.zip", "noextension"):
            self.rejected("Only PDF and DOCX", data=PDF, name=name)
        self.rejected("Only PDF and DOCX", data=b"MZ\x90\x00", name="virus.exe")
        self.rejected("Only PDF and DOCX", data=PDF, name="report.pdf.exe")
        self.rejected("Executable files are not allowed", data=PDF, name="report.exe.pdf")
        self.rejected("Executable files are not allowed", data=DOCX, name="setup.bat.docx")
        self.rejected("Executable files are not allowed", data=PDF, name="x.php.pdf")

    def test_file_content_must_match_the_extension(self):
        self.rejected("not a valid PDF", data=b"MZ\x90\x00\x03 this is an exe", name="renamed.pdf")
        self.rejected("not a valid PDF", data=b"just text", name="fake.pdf")
        self.rejected("not a valid DOCX", data=b"just text", name="fake.docx")
        self.rejected("not a valid DOCX", data=PDF, name="pdf-as.docx")
        plain_zip = io.BytesIO()
        with zipfile.ZipFile(plain_zip, "w") as z:
            z.writestr("a.txt", "hello")
        self.rejected("not a valid DOCX", data=plain_zip.getvalue(), name="zip.docx")
        self.rejected("not a valid DOCX", data=make_docx() [:30], name="truncated.docx")

    def test_empty_oversize_missing_and_bad_type(self):
        self.rejected("The file is empty", data=b"", name="empty.pdf")
        self.app.config["MAX_UPLOAD_BYTES"] = 1024
        self.rejected("too large", data=PDF + b"0" * 2000, name="big.pdf")
        self.assertIn("Choose a file", self.stu_c.post("/student/submit", data={"csrf_token": self.token(self.stu_c), "document_type": "Chapter One"},
                      content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True))
        self.app.config["MAX_UPLOAD_BYTES"] = 1024 * 1024
        self.rejected("valid document type", doc="Chapter Nine")
        self.rejected("valid document type", doc="")
        self.rejected("valid document type", doc="' OR 1=1 --")
        # exactly at the limit is fine
        self.app.config["MAX_UPLOAD_BYTES"] = len(PDF)
        self.assertIn("was uploaded", self.upload().get_data(as_text=True))

    def test_hostile_filenames_never_reach_the_filesystem(self):
        root = self.temp_dir.name
        for name in ("../../evil.pdf", "..\\..\\evil.pdf", "/etc/passwd.pdf", "a/b/c.pdf", "<script>.pdf", "  .pdf"):
            self.upload("Chapter One", PDF, name)
            self.assertEqual(len(self.subs()), 1, name)
            for row in self.subs():
                self.assertRegex(row["stored_name"], r"^[0-9a-f]{32}\.pdf$")
                self.assertNotIn("/", row["original_name"]); self.assertNotIn("\\", row["original_name"])
                self.assertNotIn("..", row["original_name"]); self.assertNotIn("<", row["original_name"])
            self.run_sql("DELETE FROM submissions")
        found = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f.endswith(".pdf")]
        for path in found:
            self.assertTrue(os.path.realpath(path).startswith(os.path.realpath(self.upload_dir())), path)
        self.assertFalse(os.path.exists(os.path.join(root, "evil.pdf")))

    def test_form_cannot_choose_owner_project_status_or_stored_name(self):
        self.upload("Chapter One", PDF, "c1.pdf", student_id=str(self.stu2), project_id="999", status="approved",
                    version="9", stored_name="../../x.pdf", reviewed_by=str(self.lect), lecturer_comment="Great")
        row = self.subs()[0]
        self.assertEqual((row["student_id"], row["project_id"], row["status"], row["version"], row["reviewed_by"], row["lecturer_comment"]),
                         (self.stu, self.project, "submitted", 1, None, None))
        self.assertRegex(row["stored_name"], r"^[0-9a-f]{32}\.pdf$")

    def test_student_needs_an_open_project(self):
        page = self.html("/student/submit", self.stu2_c)
        self.assertIn("You need a project", page)
        self.assertIn("disabled", page)
        self.assertIn("You need a project", self.upload(client=self.stu2_c).get_data(as_text=True))
        self.assertEqual(self.subs(), [])
        self.assertEqual(self.files_on_disk(), [])
        self.run_sql("UPDATE projects SET status = 'completed'")
        self.assertIn("uploads are closed", self.upload().get_data(as_text=True))
        self.assertEqual(self.subs(), [])

    def test_upload_without_csrf_token_rejected(self):
        r = self.stu_c.post("/student/submit", data={"document_type": "Chapter One", "file": (io.BytesIO(PDF), "c.pdf")},
                            content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.subs(), []); self.assertEqual(self.files_on_disk(), [])

    def test_oversize_request_returns_413(self):
        self.app.config["MAX_CONTENT_LENGTH"] = 2048
        r = self.stu_c.post("/student/submit", data={"csrf_token": self.token(self.stu_c), "document_type": "Chapter One",
                            "file": (io.BytesIO(PDF + b"0" * 5000), "big.pdf")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.subs(), [])

    def test_upload_folder_is_not_web_served(self):
        self.upload()
        stored = self.subs()[0]["stored_name"]
        static = os.path.realpath(os.path.join(self.app.root_path, "static"))
        self.assertFalse(os.path.realpath(self.upload_dir()).startswith(static))
        for path in (f"/uploads/{stored}", f"/uploads/submissions/{stored}", f"/static/{stored}", f"/static/../uploads/submissions/{stored}",
                     f"/submissions/{stored}", f"/student/submissions/{stored}"):
            self.assertEqual(self.admin.get(path).status_code in (404, 308, 405), True, path)
            self.assertEqual(self.app.test_client().get(path).status_code in (404, 308, 405), True, path)


# ===========================================================================
class VersioningAndWorkflow(StageSixBase):
    def test_versions_follow_the_review_workflow_and_are_never_overwritten(self):
        self.upload()
        v1 = self.subs()[0]
        # waiting for review: no second upload
        self.assertIn("still waiting for your supervisor", self.upload().get_data(as_text=True))
        self.assertEqual(len(self.subs()), 1)
        self.html(f"/lecturer/submissions/{v1['id']}", self.lect_c)           # opening -> under review
        self.assertEqual(self.subs()[0]["status"], "under_review")
        self.assertIn("still waiting", self.upload().get_data(as_text=True))
        self.decide(v1["id"], "revision_requested", "Add a literature review.")
        # revision requested: a new version is accepted
        self.assertIn("version 2) was uploaded", self.upload(data=PDF + b"v2", name="chapter1-v2.pdf").get_data(as_text=True))
        rows = self.subs()
        self.assertEqual([(r["version"], r["status"]) for r in rows], [(1, "revision_requested"), (2, "submitted")])
        self.assertNotEqual(rows[0]["stored_name"], rows[1]["stored_name"])
        # v1 is untouched on disk and in the database
        self.assertEqual(rows[0]["lecturer_comment"], "Add a literature review.")
        with open(os.path.join(self.upload_dir(), rows[0]["stored_name"]), "rb") as fh:
            self.assertEqual(fh.read(), PDF)
        with open(os.path.join(self.upload_dir(), rows[1]["stored_name"]), "rb") as fh:
            self.assertEqual(fh.read(), PDF + b"v2")
        self.assertEqual(len(self.files_on_disk()), 2)

    def test_rejected_allows_resubmission_and_approved_blocks_it(self):
        self.upload(); v1 = self.subid()
        self.decide(v1, "rejected", "Wrong template.")
        self.assertIn("version 2) was uploaded", self.upload().get_data(as_text=True))
        v2 = self.subid(version=2)
        self.decide(v2, "approved")
        self.assertIn("was approved", self.upload().get_data(as_text=True))
        self.assertEqual(len(self.subs()), 2)
        self.assertEqual([r["status"] for r in self.subs()], ["rejected", "approved"])

    def test_approving_an_older_version_never_approves_a_newer_one(self):
        self.upload(); v1 = self.subid()
        self.decide(v1, "revision_requested", "Fix section 2.")
        self.upload(data=PDF + b"2", name="v2.pdf"); v2 = self.subid(version=2)
        # the older version is final: it cannot be approved now
        r = self.decide(v1, "approved")
        self.assertIn("already been decided", r.get_data(as_text=True))
        self.assertEqual([r["status"] for r in self.subs()], ["revision_requested", "submitted"])
        # even with two pending versions (forced), a decision touches only its own row
        self.run_sql("UPDATE submissions SET status = 'under_review' WHERE id = ?", (v1,))
        self.decide(v1, "approved", "ok")
        self.assertEqual([r["status"] for r in self.subs()], ["approved", "submitted"])
        self.decide(v2, "rejected", "Not enough.")
        self.assertEqual([r["status"] for r in self.subs()], ["approved", "rejected"])

    def test_documents_are_versioned_independently(self):
        self.upload("Chapter One"); self.upload("Chapter Two")
        self.decide(self.subid("Chapter One"), "revision_requested", "Redo.")
        self.upload("Chapter One")
        self.assertEqual([(r["document_type"], r["version"]) for r in self.subs()],
                         [("Chapter One", 1), ("Chapter Two", 1), ("Chapter One", 2)])
        self.assertEqual(self.subs("document_type='Chapter Two'")[0]["status"], "submitted")

    def test_database_refuses_duplicate_versions(self):
        self.upload()
        with self.app.app_context():
            with self.assertRaises(sqlite3.IntegrityError):
                get_db().execute("INSERT INTO submissions (project_id, student_id, document_type, original_name, stored_name, version) VALUES (?,?,?,?,?,1)",
                                 (self.project, self.stu, "Chapter One", "x.pdf", "a" * 32 + ".pdf"))

    def test_status_labels_use_the_five_required_names(self):
        self.upload(); sid = self.subid()
        self.assertIn("Submitted", self.html("/student/submissions", self.stu_c))
        self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.assertIn("Under Review", self.html("/student/submissions", self.stu_c))
        self.decide(sid, "revision_requested", "x")
        self.assertIn("Revision Requested", self.html("/student/submissions", self.stu_c))
        self.upload(); self.decide(self.subid(version=2), "rejected", "x")
        self.assertIn("Rejected", self.html("/student/submissions", self.stu_c))
        self.upload(); self.decide(self.subid(version=3), "approved")
        self.assertIn("Approved", self.html("/student/submissions", self.stu_c))


# ===========================================================================
class LecturerReview(StageSixBase):
    def test_lecturer_sees_only_assigned_students_submissions(self):
        self.supervise(self.stu2, self.lect2, "Tola Project Title")
        self.upload(name="sam.pdf"); self.upload(client=self.stu2_c, name="tola.pdf")
        mine = self.html("/lecturer/submissions", self.lect_c)
        self.assertIn("Sam Student", mine); self.assertNotIn("Tola Student", mine)
        theirs = self.html("/lecturer/submissions", self.lect2_c)
        self.assertIn("Tola Student", theirs); self.assertNotIn("Sam Student", theirs)
        self.assertEqual(self.lect2_c.get(f"/lecturer/submissions/{self.subid()}").status_code, 404)

    def test_list_filters_and_ordering(self):
        self.upload("Chapter One"); self.upload("Chapter Two")
        self.decide(self.subid("Chapter One"), "approved")
        table = self.html("/lecturer/submissions", self.lect_c).split("<tbody>")[1]
        self.assertLess(table.index("Chapter Two"), table.index("Chapter One"))        # waiting first
        self.assertNotIn("Chapter One", self.html("/lecturer/submissions?status=submitted", self.lect_c).split("<tbody>")[1])
        self.assertIn("Chapter One", self.html("/lecturer/submissions?type=Chapter One", self.lect_c))
        self.assertIn("Sam Student", self.html("/lecturer/submissions?search=M1", self.lect_c))
        self.assertIn("No submissions match", self.html("/lecturer/submissions?search=zzz", self.lect_c))
        self.assertIn("No submissions match", self.html("/lecturer/submissions?search=%25", self.lect_c))
        self.assertEqual(self.lect_c.get("/lecturer/submissions?status=x&type=y").status_code, 200)

    def test_opening_review_page_or_download_starts_review_once(self):
        self.upload(); sid = self.subid()
        self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.assertEqual(self.subs()[0]["status"], "under_review")
        self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.assertEqual(len([n for n in self.notes(self.stu) if n["title"] == "Submission under review"]), 1)
        self.upload("Chapter Two"); sid2 = self.subid("Chapter Two")
        self.assertEqual(self.lect_c.get(f"/lecturer/submissions/{sid2}/download").status_code, 200)
        self.assertEqual(self.subs("id=?", (sid2,))[0]["status"], "under_review")
        # a decided submission is not pulled back to under review
        self.decide(sid, "approved"); self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.assertEqual(self.subs("id=?", (sid,))[0]["status"], "approved")

    def test_approve_records_lecturer_decision_comment_and_date(self):
        self.upload(); sid = self.subid()
        r = self.decide(sid, "approved", "Well structured.")
        self.assertIn("Saved: Submission approved", r.get_data(as_text=True))
        row = self.subs()[0]
        self.assertEqual((row["status"], row["reviewed_by"], row["lecturer_comment"]), ("approved", self.lect, "Well structured."))
        self.assertTrue(row["reviewed_at"])
        fb = self.q("SELECT * FROM feedback")[0]
        self.assertEqual((fb["submission_id"], fb["lecturer_id"], fb["student_id"], fb["project_id"], fb["message"], fb["decision"]),
                         (sid, self.lect, self.stu, self.project, "Well structured.", "approved"))
        note = [n for n in self.notes(self.stu) if n["title"] == "Submission approved"][0]
        self.assertIn("Chapter One (version 1)", note["message"]); self.assertEqual(note["category"], "feedback")

    def test_approve_without_comment_is_allowed(self):
        self.upload(); self.decide(self.subid(), "approved")
        self.assertEqual(self.subs()[0]["status"], "approved")
        self.assertIsNone(self.subs()[0]["lecturer_comment"])
        self.assertIn("No comment was added", self.html("/student/feedback", self.stu_c))

    def test_reject_and_revision_require_a_comment(self):
        self.upload(); sid = self.subid()
        for action in ("rejected", "revision_requested", "feedback"):
            for comment in ("", "   "):
                self.assertIn("Write a comment", self.decide(sid, action, comment).get_data(as_text=True))
        self.assertNotIn(self.subs()[0]["status"], ("rejected", "revision_requested", "approved"))
        self.assertIsNone(self.subs()[0]["reviewed_by"])
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 0)
        self.assertIn("3000 characters", self.decide(sid, "rejected", "x" * 3001).get_data(as_text=True))
        self.assertIn("valid action", self.decide(sid, "publish", "x").get_data(as_text=True))
        self.assertIn("valid action", self.decide(sid, "", "x").get_data(as_text=True))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 0)

    def test_comment_only_feedback_leaves_the_status_alone(self):
        self.upload(); sid = self.subid()
        self.decide(sid, "feedback", "Check your referencing style.")
        self.assertNotIn(self.subs()[0]["status"], ("approved", "rejected", "revision_requested"))
        self.assertIsNone(self.subs()[0]["reviewed_by"])
        fb = self.q("SELECT * FROM feedback")[0]
        self.assertEqual((fb["decision"], fb["message"]), (None, "Check your referencing style."))
        self.decide(sid, "approved", "Fine now.")              # still decidable afterwards
        self.assertEqual(self.subs()[0]["status"], "approved")

    def test_decided_versions_are_final_but_can_still_be_commented_on(self):
        self.upload(); sid = self.subid()
        self.decide(sid, "rejected", "No.")
        for action in ("approved", "revision_requested", "rejected"):
            self.assertIn("already been decided", self.decide(sid, action, "changed my mind").get_data(as_text=True))
        row = self.subs()[0]
        self.assertEqual((row["status"], row["lecturer_comment"]), ("rejected", "No."))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 1)
        self.decide(sid, "feedback", "Here is why.")
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 2)
        page = self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.assertIn("has been decided and cannot be changed", page)
        self.assertNotIn('value="approved"', page)

    def test_review_page_shows_history_and_feedback(self):
        self.upload(); self.decide(self.subid(), "revision_requested", "Add more sources.")
        self.upload(); sid2 = self.subid(version=2)
        page = self.html(f"/lecturer/submissions/{sid2}", self.lect_c)
        for text in ("version 2", "All versions of Chapter One", "v1", "Revision Requested", "Download document", "Sam Student"):
            self.assertIn(text, page)
        old = self.html(f"/lecturer/submissions/{self.subid()}", self.lect_c)
        self.assertIn("Add more sources.", old)
        self.assertNotIn("Add more sources.", page.split("Feedback on this version")[1].split("All versions")[0])

    def test_reassigned_student_moves_to_the_new_lecturer(self):
        self.upload(); sid = self.subid()
        self.post(f"/admin/assignments/{self.project}/change", {"lecturer_id": str(self.lect2)})
        self.assertEqual(self.lect_c.get(f"/lecturer/submissions/{sid}").status_code, 404)
        self.assertEqual(self.lect_c.get(f"/lecturer/submissions/{sid}/download").status_code, 404)
        self.assertEqual(self.decide(sid, "approved", client=self.lect_c, follow=False).status_code, 404)
        self.assertEqual(self.subs()[0]["status"], "submitted")
        self.assertEqual(self.lect2_c.get(f"/lecturer/submissions/{sid}").status_code, 200)
        self.decide(sid, "approved", client=self.lect2_c)
        row = self.subs()[0]
        self.assertEqual((row["status"], row["reviewed_by"]), ("approved", self.lect2))

    def test_lecturer_dashboard_counts_waiting_submissions(self):
        self.upload(); self.upload("Chapter Two")
        self.html(f"/lecturer/submissions/{self.subid()}", self.lect_c)           # one under review, one submitted
        dash = self.html("/lecturer/", self.lect_c)
        self.assertRegex(dash, r"(?s)Pending document reviews.*?<strong[^>]*>2<")
        self.decide(self.subid(), "approved")
        self.assertRegex(self.html("/lecturer/", self.lect_c), r"(?s)Pending document reviews.*?<strong[^>]*>1<")

    def test_lecturer_is_notified_of_uploads(self):
        self.upload()
        n = [x for x in self.notes(self.lect) if x["category"] == "submission"]
        self.assertEqual(len(n), 1)
        self.assertIn("Chapter One (version 1)", n[0]["message"])
        self.assertEqual(n[0]["link"], f"/lecturer/submissions/{self.subid()}")


# ===========================================================================
class StudentViews(StageSixBase):
    def test_history_shows_dates_status_comments_and_download_links(self):
        self.upload(); sid = self.subid()
        self.decide(sid, "revision_requested", "Expand chapter scope.")
        self.upload(data=PDF + b"2", name="v2.pdf")
        page = self.html("/student/submissions", self.stu_c)
        for text in ("Chapter One", "v1", "v2", "Revision Requested", "Submitted", "Expand chapter scope.", "chapter1.pdf", "v2.pdf",
                     "Dr Lola Lecturer", "1 feedback note"):
            self.assertIn(text, page)
        self.assertIn(f"/student/submissions/{sid}/download", page)
        self.assertEqual(page.count("Upload revised version"), 0)           # v2 is waiting; nothing to upload yet

    def test_revised_version_offered_only_when_requested(self):
        self.upload(); sid = self.subid()
        self.assertNotIn("Upload revised version", self.html("/student/submissions", self.stu_c))
        self.decide(sid, "revision_requested", "Redo intro.")
        page = self.html("/student/submissions", self.stu_c)
        self.assertEqual(page.count("Upload revised version"), 1)
        self.assertIn("Upload version 2", self.html("/student/submit", self.stu_c))
        self.upload(); self.decide(self.subid(version=2), "approved")
        self.assertNotIn("Upload revised version", self.html("/student/submissions", self.stu_c))

    def test_history_filters(self):
        self.upload("Chapter One"); self.upload("Chapter Two"); self.decide(self.subid("Chapter Two"), "approved")
        only_two = self.html("/student/submissions?type=Chapter Two", self.stu_c).split("<tbody>")[1]
        self.assertIn("Chapter Two", only_two); self.assertNotIn("Chapter One", only_two)
        approved = self.html("/student/submissions?status=approved", self.stu_c).split("<tbody>")[1]
        self.assertIn("Chapter Two", approved); self.assertNotIn("Chapter One", approved)
        self.assertIn("No versions match", self.html("/student/submissions?status=rejected", self.stu_c))
        self.assertEqual(self.stu_c.get("/student/submissions?status=zzz&type=zzz").status_code, 200)

    def test_empty_states(self):
        self.assertIn("You have not submitted anything yet", self.html("/student/submissions", self.stu_c))
        self.assertIn("No feedback yet", self.html("/student/feedback", self.stu_c))

    def test_feedback_page_identifies_version_decision_and_lecturer(self):
        self.upload(); v1 = self.subid()
        self.decide(v1, "feedback", "Nice start.")
        self.decide(v1, "revision_requested", "Needs a methodology section.")
        self.upload(); v2 = self.subid(version=2)
        self.decide(v2, "approved", "Good, approved.")
        page = self.html("/student/feedback", self.stu_c)
        for text in ("Chapter One", "version 1", "version 2", "Nice start.", "Needs a methodology section.", "Good, approved.",
                     "Revision Requested", "Approved", "Dr Lola Lecturer"):
            self.assertIn(text, page)
        self.assertIn("that version is now Approved", page)
        self.assertIn("that version is now Revision Requested", page)
        self.assertIn("Upload a new version", page)
        rev = self.html("/student/feedback?decision=revision_requested", self.stu_c)
        self.assertIn("Needs a methodology section.", rev); self.assertNotIn("Good, approved.", rev); self.assertNotIn("Nice start.", rev)
        com = self.html("/student/feedback?decision=comment", self.stu_c)
        self.assertIn("Nice start.", com); self.assertNotIn("Good, approved.", com)
        self.assertEqual(self.stu_c.get("/student/feedback?decision=bogus").status_code, 200)

    def test_feedback_is_private_to_each_student(self):
        self.supervise(self.stu2, self.lect2, "Tola Project Title")
        self.upload(); self.decide(self.subid(), "approved", "Sam-only comment.")
        self.assertNotIn("Sam-only comment.", self.html("/student/feedback", self.stu2_c))
        self.assertIn("No feedback yet", self.html("/student/feedback", self.stu2_c))
        self.assertIn("You have not submitted anything yet", self.html("/student/submissions", self.stu2_c))
        self.assertIn("Sam-only comment.", self.html("/student/feedback", self.stu_c))

    def test_my_project_and_admin_views_show_the_new_statuses(self):
        self.upload(); sid = self.subid()
        self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.assertIn("Under Review", self.html("/student/project", self.stu_c))
        self.assertIn("Under Review", self.html(f"/admin/projects/{self.project}"))
        self.assertIn("Sam Student", self.html("/admin/projects?submission_status=under_review"))
        self.assertNotIn("Sam Student", self.html("/admin/projects?submission_status=approved"))

    def test_student_notifications_for_review_events(self):
        self.upload(); sid = self.subid()
        self.html(f"/lecturer/submissions/{sid}", self.lect_c)
        self.decide(sid, "revision_requested", "Please add figures.")
        page = self.html("/student/notifications", self.stu_c)
        for text in ("Submission under review", "Revision requested", "Please add figures."):
            self.assertIn(text, page)
        self.assertIn("Submission under review", self.html("/student/notifications?category=submission", self.stu_c))
        self.assertNotIn("Submission under review", self.html("/student/notifications?category=feedback", self.stu_c))


# ===========================================================================
class DocumentSecurity(StageSixBase):
    def setUp(self):
        super().setUp()
        self.supervise(self.stu2, self.lect2, "Tola Project Title")
        self.upload(data=PDF + b"SAM", name="sam-chapter.pdf")
        self.upload(client=self.stu2_c, data=PDF + b"TOLA", name="tola-chapter.pdf")
        self.sam = self.subs("student_id=?", (self.stu,))[0]
        self.tola = self.subs("student_id=?", (self.stu2,))[0]

    def test_owner_downloads_their_own_document(self):
        r = self.stu_c.get(f"/student/submissions/{self.sam['id']}/download")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, PDF + b"SAM")
        self.assertEqual(r.headers["Content-Type"], "application/pdf")
        self.assertIn("attachment", r.headers["Content-Disposition"])
        self.assertIn("sam-chapter.pdf", r.headers["Content-Disposition"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", r.headers["Cache-Control"])
        self.assertNotIn(self.sam["stored_name"], r.headers["Content-Disposition"])

    def test_docx_download_has_the_right_type(self):
        self.upload("Chapter Two", DOCX, "two.docx")
        sid = self.subid("Chapter Two")
        r = self.stu_c.get(f"/student/submissions/{sid}/download")
        self.assertEqual(r.status_code, 200); self.assertEqual(r.data, DOCX)
        self.assertEqual(r.headers["Content-Type"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    def test_students_cannot_download_each_others_documents(self):
        self.assertEqual(self.stu2_c.get(f"/student/submissions/{self.sam['id']}/download").status_code, 404)
        self.assertEqual(self.stu_c.get(f"/student/submissions/{self.tola['id']}/download").status_code, 404)
        self.assertEqual(self.stu_c.get("/student/submissions/99999/download").status_code, 404)

    def test_lecturer_downloads_only_assigned_students_documents(self):
        ok = self.lect_c.get(f"/lecturer/submissions/{self.sam['id']}/download")
        self.assertEqual((ok.status_code, ok.data), (200, PDF + b"SAM"))
        self.assertIn("attachment", ok.headers["Content-Disposition"])
        self.assertEqual(self.lect_c.get(f"/lecturer/submissions/{self.tola['id']}/download").status_code, 404)
        self.assertEqual(self.lect2_c.get(f"/lecturer/submissions/{self.sam['id']}/download").status_code, 404)
        self.assertEqual(self.lect2_c.get(f"/lecturer/submissions/{self.tola['id']}/download").status_code, 200)
        self.assertEqual(self.lect_c.get("/lecturer/submissions/99999/download").status_code, 404)

    def test_a_lecturer_cannot_review_or_comment_on_unassigned_students(self):
        before = self.q("SELECT * FROM submissions WHERE id=?", (self.tola["id"],))[0]
        self.assertEqual(self.lect_c.get(f"/lecturer/submissions/{self.tola['id']}").status_code, 404)
        for action in ("approved", "rejected", "revision_requested", "feedback"):
            r = self.decide(self.tola["id"], action, "sneaky", client=self.lect_c, follow=False)
            self.assertEqual(r.status_code, 404, action)
        self.assertEqual(self.q("SELECT * FROM submissions WHERE id=?", (self.tola["id"],))[0], before)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM feedback")[0]["n"], 0)
        # the model refuses too, even if a route were reached
        from models import review_submission, mark_under_review
        with self.app.app_context():
            self.assertFalse(review_submission(self.lect, self.tola["id"], "approved")[0])
            self.assertFalse(mark_under_review(self.lect, self.tola["id"]))
        self.assertEqual(self.q("SELECT status FROM submissions WHERE id=?", (self.tola["id"],))[0]["status"], "submitted")

    def test_guests_never_reach_uploaded_documents(self):
        guest = self.app.test_client()
        sid = self.sam["id"]
        for path in (f"/student/submissions/{sid}/download", f"/lecturer/submissions/{sid}/download", f"/lecturer/submissions/{sid}",
                     "/student/submit", "/student/submissions", "/student/feedback", "/lecturer/submissions"):
            r = guest.get(path)
            self.assertEqual(r.status_code, 302, path); self.assertIn("/login", r.headers["Location"], path)
            self.assertNotIn(b"%PDF", r.data)
        for path in (f"/lecturer/submissions/{sid}/review", "/student/submit"):
            r = self.post(path, {"action": "approved"}, client=guest, follow=False)
            self.assertIn("/login", r.headers["Location"])
        self.assertEqual(self.subs("id=?", (sid,))[0]["status"], "submitted")

    def test_wrong_role_is_redirected(self):
        sid = self.sam["id"]
        # the admin has no access to student or lecturer document pages
        for path in (f"/student/submissions/{sid}/download", "/student/submit",
                     f"/lecturer/submissions/{sid}/download", f"/lecturer/submissions/{sid}"):
            r = self.admin.get(path)
            self.assertEqual(r.status_code, 302, path)
            self.assertTrue(r.headers["Location"].startswith("/admin"), path)
        # a student cannot reach any lecturer document page
        for path in (f"/lecturer/submissions/{sid}/download", f"/lecturer/submissions/{sid}", "/lecturer/submissions"):
            r = self.stu_c.get(path)
            self.assertEqual(r.status_code, 302, path)
            self.assertTrue(r.headers["Location"].startswith("/student"), path)
        # a lecturer cannot use the student upload or download pages
        for path in ("/student/submit", f"/student/submissions/{sid}/download", "/student/feedback"):
            r = self.lect_c.get(path)
            self.assertEqual(r.status_code, 302, path)
            self.assertTrue(r.headers["Location"].startswith("/lecturer"), path)
        # nobody but the supervising lecturer can decide
        review = f"/lecturer/submissions/{sid}/review"
        r = self.post(review, {"action": "approved"}, client=self.stu_c, follow=False)
        self.assertTrue(r.headers["Location"].startswith("/student"))
        r = self.post(review, {"action": "approved"}, client=self.admin, follow=False)
        self.assertTrue(r.headers["Location"].startswith("/admin"))
        upload = self.post("/student/submit", {"document_type": "Chapter Two"}, client=self.lect_c, follow=False)
        self.assertTrue(upload.headers["Location"].startswith("/lecturer"))
        self.assertEqual(self.subs("id=?", (sid,))[0]["status"], "submitted")
        self.assertEqual(len(self.subs()), 2)
        # administrators have no document download route at all
        self.assertEqual(self.admin.get(f"/admin/submissions/{sid}/download").status_code, 404)

    def test_review_post_requires_csrf(self):
        r = self.lect_c.post(f"/lecturer/submissions/{self.sam['id']}/review", data={"action": "approved"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.subs("id=?", (self.sam["id"],))[0]["status"], "submitted")

    def test_tampered_stored_names_are_never_served(self):
        secret = os.path.join(self.temp_dir.name, "secret.pdf")
        with open(secret, "wb") as fh:
            fh.write(b"%PDF-SECRET")
        for bad in ("../secret.pdf", "../../etc/passwd", secret, "..\\secret.pdf", "x.pdf", "A" * 32 + ".pdf",
                    "a" * 32 + ".exe", "a" * 32 + ".pdf/../../secret.pdf", "", "a" * 32 + ".pdf\x00.exe"):
            self.run_sql("UPDATE submissions SET stored_name = ? WHERE id = ?", (bad, self.sam["id"]))
            for client, path in ((self.stu_c, f"/student/submissions/{self.sam['id']}/download"),
                                 (self.lect_c, f"/lecturer/submissions/{self.sam['id']}/download")):
                r = client.get(path)
                self.assertEqual(r.status_code, 404, (bad, path))
                self.assertNotIn(b"SECRET", r.data)

    def test_missing_file_on_disk_is_a_clean_404(self):
        os.remove(os.path.join(self.upload_dir(), self.sam["stored_name"]))
        self.assertEqual(self.stu_c.get(f"/student/submissions/{self.sam['id']}/download").status_code, 404)
        self.assertEqual(self.lect_c.get(f"/lecturer/submissions/{self.sam['id']}/download").status_code, 404)

    def test_symlink_escape_is_refused(self):
        outside = os.path.join(self.temp_dir.name, "outside.pdf")
        with open(outside, "wb") as fh:
            fh.write(b"%PDF-OUTSIDE")
        link = os.path.join(self.upload_dir(), "b" * 32 + ".pdf")
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.run_sql("UPDATE submissions SET stored_name = ? WHERE id = ?", ("b" * 32 + ".pdf", self.sam["id"]))
        r = self.stu_c.get(f"/student/submissions/{self.sam['id']}/download")
        self.assertEqual(r.status_code, 404); self.assertNotIn(b"OUTSIDE", r.data)

    def test_other_students_documents_are_not_in_pages(self):
        for page in (self.html("/student/submissions", self.stu_c), self.html("/student/submit", self.stu_c), self.html("/student/project", self.stu_c)):
            self.assertNotIn("tola-chapter.pdf", page)
        self.assertNotIn("sam-chapter.pdf", self.html("/student/submissions", self.stu2_c))
        self.assertNotIn("tola-chapter.pdf", self.html("/lecturer/submissions", self.lect_c))

    def test_user_supplied_text_is_escaped(self):
        self.run_sql("DELETE FROM submissions WHERE student_id = ?", (self.stu,))
        self.upload(name="<img src=x onerror=alert(1)>.pdf")
        sam_id = self.subs("student_id=?", (self.stu,))[0]["id"]
        self.decide(sam_id, "feedback", "<script>alert('x')</script>")
        for page in (self.html("/student/feedback", self.stu_c), self.html("/student/submissions", self.stu_c),
                     self.html(f"/lecturer/submissions/{sam_id}", self.lect_c)):
            self.assertNotIn("<script>alert('x')</script>", page)
            self.assertNotIn("<img src=x", page)


# ===========================================================================
class MigrationFromEarlierDatabase(StageSixBase):
    def test_legacy_submissions_table_is_rebuilt_without_losing_data(self):
        path = os.path.join(self.temp_dir.name, "legacy6.db")
        con = sqlite3.connect(path)
        con.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, password_hash TEXT, role TEXT, matric_no TEXT,
                staff_no TEXT, department TEXT, level TEXT, phone TEXT, is_active INTEGER DEFAULT 1, must_change_password INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE projects (id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT, student_id INTEGER UNIQUE, lecturer_id INTEGER,
                topic_id INTEGER, session_id INTEGER, status TEXT DEFAULT 'pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE submissions (id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE, milestone_id INTEGER, document_type TEXT NOT NULL,
                original_name TEXT NOT NULL, stored_name TEXT NOT NULL, file_size INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'approved', 'rejected', 'revision_requested')),
                lecturer_comment TEXT, submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, reviewed_by INTEGER, reviewed_at TEXT);
            CREATE TABLE feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL, submission_id INTEGER REFERENCES submissions (id) ON DELETE SET NULL,
                lecturer_id INTEGER NOT NULL, student_id INTEGER NOT NULL, message TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO users (id, full_name, email, role) VALUES (1, 'S', 's@x.y', 'student'), (2, 'L', 'l@x.y', 'lecturer');
            INSERT INTO projects (id, title, student_id, lecturer_id) VALUES (1, 'P', 1, 2);
            INSERT INTO submissions (id, project_id, student_id, document_type, original_name, stored_name, version, status, lecturer_comment)
                VALUES (7, 1, 1, 'Chapter One', 'c.pdf', 'old.pdf', 1, 'revision_requested', 'redo'), (9, 1, 1, 'Chapter One', 'c2.pdf', 'old2.pdf', 2, 'submitted', NULL);
            INSERT INTO feedback (project_id, submission_id, lecturer_id, student_id, message) VALUES (1, 7, 2, 1, 'redo please');
        """)
        con.commit(); con.close()
        app = create_app({"TESTING": True, "DATABASE": path, "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "u6"), "SECRET_KEY": "k"})
        with app.app_context():
            db = get_db()
            rows = [tuple(r) for r in db.execute("SELECT id, version, status, lecturer_comment FROM submissions ORDER BY id")]
            self.assertEqual(rows, [(7, 1, "revision_requested", "redo"), (9, 2, "submitted", None)])
            self.assertEqual(db.execute("SELECT submission_id, message, decision FROM feedback").fetchone()[:], (7, "redo please", None))
            db.execute("UPDATE submissions SET status = 'under_review' WHERE id = 9")          # now allowed
            db.commit()
            self.assertIn("decision", [r["name"] for r in db.execute("PRAGMA table_info(feedback)")])
            self.assertIn("uq_submissions_version", [r["name"] for r in db.execute("PRAGMA index_list(submissions)")])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name = 'submissions_new'").fetchone())
        # opening the same database again is a no-op
        create_app({"TESTING": True, "DATABASE": path, "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "u6"), "SECRET_KEY": "k"})


if __name__ == "__main__":
    unittest.main()
