# FUNAAB Final-Year Project Management System

A web-based final-year project management system for the Federal University of
Agriculture, Abeokuta (FUNAAB). It is built with Python, Flask, SQLite, Jinja2,
custom HTML5/CSS3 and a small amount of vanilla JavaScript.

The system has three roles: **Administrator**, **Lecturer** and **Student**.
Accounts are created by the administrator only; there is no public registration.

## Current implementation — Stage 2 authentication and user management

Stage 2 adds secure authentication and administrator account management:

- Login with email and password for administrators, lecturers and students
- Werkzeug password hashing; plain-text passwords are never stored
- Flask session-based login state and POST logout
- Role-based dashboards and server-side route protection
- Inactive accounts are blocked from logging in
- Secure interactive CLI creation of the first administrator
- Secure CLI password reset
- Administrator account management: create students/lecturers, view all users,
  edit details, search, filter, activate and deactivate
- Initial and temporary passwords must be changed at first login
- Duplicate email prevention and server-side form validation
- No public registration page
- CSRF protection on every form

The Stage 1 foundation remains in place: SQLite schema, landing page, custom
green-and-white styling, and database initialisation. Later stages will add
project topics, supervisor assignment, milestones, document uploads, reviews,
feedback and reports. No placeholder buttons or fake statistics are included.

## Stage 3 — role dashboards and shared interface

All signed-in pages now share one layout (`templates/layouts/app.html`): a
green sidebar, a top header with the user's name and role, flash messages, a
main content area, a logout button and an off-canvas mobile menu.

- **Admin dashboard** - total students, lecturers, projects, pending topic
  approvals, pending submissions and the active academic session, plus lists of
  the topics and submissions awaiting action.
- **Lecturer dashboard** - assigned students and projects, pending topic
  reviews, pending document reviews and upcoming deadlines.
- **Student dashboard** - project, assigned lecturer, topic approval status,
  submission status, upcoming deadlines and project progress.
- Every figure comes from the database; empty states are shown when no
  records exist.
- Sidebar links are defined per role in `navigation.py`, so a user only ever
  sees (and is sent) their own role's links. Role guards on every route send
  users who open another role's URL back to their own dashboard.
- Pages whose workflows belong to later stages (for example topic review or
  document upload) are real, protected routes that show live counts and a
  "coming in a later stage" notice.

Run the automated checks with `python -m unittest discover -s tests -t .`.

## Stage 4 - administrator management module

Existing routes and templates were reused (`admin.users`, `admin.sessions`,
`admin.topics`, `admin.projects`, `admin.assignments`, `admin.deadlines`); the
Stage 3 placeholder pages are now working screens.

- **Students / lecturers** - list, search, filter, view details, edit,
  activate/deactivate. Students show project and supervisor; lecturers show
  assigned students and workload.
- **Academic sessions** - create, edit, activate, close/reopen, previous-session
  view. Only one session can be current (enforced in the database too); a closed
  session cannot be current or receive topics/deadlines.
- **Project topics** - create drafts, publish, edit, archive/restore, and view
  student proposals with their approval status (proposals are view-only).
- **Supervisor assignments** - assign, change (history kept), workload per
  lecturer. Only active lecturers; duplicate and conflicting assignments are
  refused (one active supervisor per project, also enforced by a unique index).
- **Deadlines** - milestones for one project or every open project in a
  session, edit, overdue view.
- **Project monitoring** - filter by session, student, lecturer, status, topic
  approval and submission status, with progress and a detail page.

Two additive columns were introduced and are migrated automatically on start:
`academic_sessions.is_closed` and `project_topics.is_archived`.

Run `python -m unittest discover -s tests -t . -v` (98 tests).

## Stage 5 - student project management

- **Available topics** - published, non-archived topics from open sessions, with
  search, availability (Available / Taken / Your topic / Not open) and a detail
  page. A topic can be chosen only if it is free, in the current session, and the
  student has no topic or active proposal.
- **Propose a topic** - title and description go to the supervising lecturer as
  *Pending Review*; statuses are Pending Review, Approved, Rejected and Revision
  Requested. Students can edit and resubmit only after a revision request;
  approved and rejected proposals cannot be edited. A student can also withdraw a
  Pending Review or Revision Requested proposal (kept as a closed record marked
  *Withdrawn*), which frees them to propose again or choose a published topic.
- **My project** - title, description, session, lecturer, topic approval, project
  status, milestones and deadlines, submission history and lecturer feedback.
  Progress is counted from real milestones only (no milestones = no percentage).
- **Notifications** - supervisor assignment, topic decisions, feedback and
  deadlines due within 7 days; per-item and bulk mark-as-read.
- **Security** - no student route takes a project or student id; proposals and
  notifications are looked up by owner (others get 404); status, owner, reviewer
  and lecturer can never be set from a student form; every action is validated
  on the server.

`models.review_topic()` and `models.add_feedback()` are the single places where a
lecturer's decision or feedback is recorded and the student notified. The lecturer
screens that call them are a later stage.

Additive columns migrated on start: `project_topics.submitted_at`,
`project_topics.withdrawn_at`, `notifications.category`, and a unique index so a topic belongs to one project.

## Stage 6 - document submissions and lecturer review

- **Upload** - Project Proposal, Chapter One to Five and Final Project Document
  (a fixed list in `models.DOCUMENT_TYPES`; an admin-editable list can replace it
  later). PDF and DOCX only, 10 MB limit (`MAX_UPLOAD_BYTES`). The file's content
  must match its extension, executable names (e.g. `report.exe.pdf`) are refused,
  and files are stored under random server-generated names in
  `uploads/submissions/`.
- **Versions** - every upload is a new version; earlier versions and files are
  never changed. A new version is accepted only after a revision request or a
  rejection; not while one is waiting, and not after approval.
- **Statuses** - Submitted, Under Review (set when the supervisor opens the
  document), Revision Requested, Approved, Rejected. A decision applies to one
  version only and is final; approving v1 never approves v2.
- **Lecturer review** - list, filter, open and download documents of assigned
  students; approve, reject, request revision, or send a comment. Reviewer,
  comment, decision and date are recorded.
- **Student pages** - Submit Documents, Submission History (with downloads and
  "upload revised version") and a Feedback page showing the version each comment
  is about.
- **Security** - downloads are looked up by owner (student) or by current
  assignment (lecturer) and return 404 otherwise; guests are redirected to
  login; the file path comes only from the database and must match the exact
  generated-name format; downloads are attachments with `nosniff`.

The `submissions` table is rebuilt once on start-up to allow the `under_review`
status (existing rows and ids are kept); `feedback.decision` is added.

## Lecturer area (finished)

Every sidebar page for lecturers is now a working screen, all limited to the
lecturer's own students (anything else returns 404):

- **Topic Reviews** - queue of proposals from assigned students with tabs
  (Pending Review, Revision Requested, Approved, Rejected, Withdrawn), search, and
  a review page with Approve / Request revision / Reject. A comment is required
  to reject or request changes. Approval fills the student's project topic,
  title, description and session. Decisions are final; withdrawn proposals cannot
  be decided.
- **My Projects** - progress (from real milestones), topic approval, documents
  waiting; a project page with milestones, submissions (review/download),
  proposals, feedback history and a general-feedback form.
- **My Students** - assigned students with contact details and what is waiting.
- **Feedback** - everything the lecturer has sent, filterable.
- **Notifications** - new students, proposals (linking straight to the review
  page) and submitted documents, with mark-as-read.

Reassigning a student moves their waiting proposal and documents to the new
supervisor, who is notified. Project *status* is still changed only by the
administrator.

## Requirements

- Python 3.10 or newer
- Flask 3.0

SQLite is included with Python. No Node.js, frontend framework, Bootstrap or
external database is required.

## Setup

From the project folder:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000>.

On first start the application creates:

- `instance/project.db` — the SQLite database
- `instance/secret_key` — a persistent Flask session secret
- `uploads/` — the private document storage folder (used in later stages)

No administrator password is hardcoded in the source. Create the first
administrator from the command line:

```powershell
flask --app app create-admin
```

You will be prompted for the administrator's name, email address and password.
The password is entered with hidden input, so it is not written to the terminal
or shell history. You can also pass the non-secret values as options:

```powershell
flask --app app create-admin --name "Project Administrator" --email "admin@funaab.edu.ng"
```

If an administrator account already exists from an earlier version of the
project, reset its password before use:

```powershell
flask --app app reset-password --email "admin@funaab.edu.ng"
```

Set a strong session secret in production:

```powershell
$env:SECRET_KEY = "a-long-random-value"
```

### Initial and temporary passwords

Administrators choose an initial password when creating a student or lecturer
account. That password is hashed immediately. The new user is forced to change
it at their first login before any dashboard page is available. The same applies
when an administrator resets a password.

## Useful commands

```powershell
# Run the development server
python app.py

# Alternatively, using the Flask CLI
flask --app app run --debug

# Create missing tables and apply safe schema updates
flask --app app init-db

# Create an administrator using secure interactive prompts
flask --app app create-admin

# Reset any user's password using hidden input
flask --app app reset-password --email "user@funaab.edu.ng"

# Run the automated tests
python -m unittest discover -s tests -v
```

## Project structure

```
project-management-system/
    app.py                  Application factory, security hooks, error pages
    database.py             SQLite connection handling and initialisation
    models.py               Database queries used by the routes
    auth.py                 Login, logout, password changes, role decorators
    admin.py                Administrator routes
    lecturer.py             Lecturer routes
    student.py              Student routes
    schema.sql              Database tables, constraints and indexes
    requirements.txt
    README.md
    instance/
        project.db          Created automatically (not committed)
        secret_key          Created automatically (not committed)
    templates/
        base.html
        index.html
        login.html
        error.html
        macros.html
        account/password.html
        admin/
        lecturer/
        student/
    static/
        css/style.css
        js/script.js
        images/             Reserved for project images and branding
    uploads/                Private uploaded documents (later stages)
    tests/
        test_stage1.py      Foundation checks
        test_stage2.py      Authentication and account-management checks
```

## Database tables

| Table | Purpose |
| --- | --- |
| `users` | Administrators, lecturers and students |
| `academic_sessions` | Academic years and the current session |
| `project_topics` | Published topics and student proposals |
| `projects` | One final-year project per student |
| `lecturer_assignments` | Supervisor assignment history |
| `milestones` | Project milestones and due dates |
| `submissions` | Document submission history (revisions add rows) |
| `feedback` | Lecturer feedback to students |
| `notifications` | In-app notifications |

Foreign keys are enforced on every SQLite connection with
`PRAGMA foreign_keys = ON`.

## Security notes

- Passwords are hashed with Werkzeug (`generate_password_hash`), never stored
  as plain text or displayed in templates.
- Administrator credentials are not hardcoded; the first administrator is
  created through hidden-input CLI prompts.
- Sessions are HttpOnly and SameSite=Lax; the secret key is persisted outside
  version control.
- Every POST form includes and verifies a CSRF token.
- Role checks happen on the server, not just in the navigation.
- Users cannot change their own role or edit administrator accounts.
- Deactivated accounts are blocked at login and lose any active session.
- Accounts with temporary passwords cannot access dashboards until the password
  is changed.
- Uploaded documents will be stored outside `static/` and served through
  permission-checked routes in a later stage.

For production, run behind HTTPS, set a strong `SECRET_KEY`, create the
administrator with the CLI, and use a production WSGI server.

## Tests

The automated tests use temporary SQLite databases and cover:

- public landing page and login protection
- admin, lecturer and student login
- incorrect passwords and logout
- password hashing and no hash exposure in pages
- secure CLI creation of the first administrator
- CLI password reset and duplicate administrator email rejection
- administrator account creation for students and lecturers
- temporary passwords requiring a change at first login
- duplicate email prevention (case-insensitive)
- account deactivation blocking login
- users being unable to change their own roles
- attempted access to another role's dashboard
- absence of any public registration route
- academic session creation and setting the current session
- student dashboard without a project
- password changes and CSRF rejection

Run them with:

```powershell
python -m unittest discover -s tests -v
```

## Next stage

The next stage adds project topic management (admin-published topics and
student proposals), topic review by lecturers, project creation and supervisor
assignment. Those features will build on the tables already defined in
`schema.sql`.


## Supabase deployment

Production now uses Supabase PostgreSQL and the private Supabase Storage bucket for submission documents. Local SQLite and filesystem uploads are only used by the automated test suite. See [SUPABASE_MIGRATION.md](SUPABASE_MIGRATION.md) for environment setup, the one-time data/file migration, and deployment verification.
