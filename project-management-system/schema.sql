-- FUNAAB Final-Year Project Management System
-- SQLite schema. Foreign keys are enabled on every connection in database.py.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------
-- Users: administrators, lecturers and students
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'lecturer', 'student')),
    matric_no     TEXT UNIQUE,
    staff_no      TEXT UNIQUE,
    department    TEXT,
    level         TEXT,
    phone         TEXT,
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    must_change_password INTEGER NOT NULL DEFAULT 0
                  CHECK (must_change_password IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_role ON users (role);
CREATE INDEX IF NOT EXISTS idx_users_active ON users (is_active);

-- ---------------------------------------------------------------
-- Academic sessions (e.g. 2025/2026)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS academic_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL COLLATE NOCASE UNIQUE,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    is_current  INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)),
    is_closed   INTEGER NOT NULL DEFAULT 0 CHECK (is_closed IN (0, 1)),
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sessions_current ON academic_sessions (is_current);

-- ---------------------------------------------------------------
-- Project topics: published by admin or proposed by students
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS project_topics (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    title          TEXT NOT NULL,
    description    TEXT NOT NULL,
    session_id     INTEGER REFERENCES academic_sessions (id) ON DELETE SET NULL,
    proposed_by    INTEGER REFERENCES users (id) ON DELETE SET NULL,
    reviewed_by    INTEGER REFERENCES users (id) ON DELETE SET NULL,
    status         TEXT NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'published', 'approved', 'rejected', 'revision_requested')),
    review_comment TEXT,
    reviewed_at    TEXT,
    is_archived    INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    submitted_at   TEXT,
    withdrawn_at   TEXT,
    lecturer_id    INTEGER REFERENCES users (id) ON DELETE CASCADE,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_topics_status ON project_topics (status);
CREATE INDEX IF NOT EXISTS idx_topics_session ON project_topics (session_id);
CREATE INDEX IF NOT EXISTS idx_topics_proposer ON project_topics (proposed_by);

-- ---------------------------------------------------------------
-- Projects: one final-year project per student
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT,
    student_id  INTEGER NOT NULL UNIQUE REFERENCES users (id) ON DELETE CASCADE,
    lecturer_id INTEGER REFERENCES users (id) ON DELETE SET NULL,
    topic_id    INTEGER REFERENCES project_topics (id) ON DELETE SET NULL,
    session_id  INTEGER REFERENCES academic_sessions (id) ON DELETE SET NULL,
    status      TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'active', 'completed')),
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_projects_lecturer ON projects (lecturer_id);
CREATE INDEX IF NOT EXISTS idx_projects_session ON projects (session_id);
CREATE INDEX IF NOT EXISTS idx_projects_status ON projects (status);

-- ---------------------------------------------------------------
-- Lecturer assignment history for projects
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lecturer_assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    lecturer_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    assigned_by INTEGER REFERENCES users (id) ON DELETE SET NULL,
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_assignments_project ON lecturer_assignments (project_id);
CREATE INDEX IF NOT EXISTS idx_assignments_lecturer ON lecturer_assignments (lecturer_id);

-- ---------------------------------------------------------------
-- Project milestones and deadlines
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS milestones (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT,
    due_date    TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'completed')),
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_milestones_project ON milestones (project_id);
CREATE INDEX IF NOT EXISTS idx_milestones_due ON milestones (due_date);

-- ---------------------------------------------------------------
-- Document submissions (history is preserved; revisions add rows)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS submissions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id       INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    student_id       INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    milestone_id     INTEGER REFERENCES milestones (id) ON DELETE SET NULL,
    document_type    TEXT NOT NULL,
    original_name    TEXT NOT NULL,
    stored_name      TEXT NOT NULL,
    file_size        INTEGER NOT NULL DEFAULT 0,
    version          INTEGER NOT NULL DEFAULT 1,
    status           TEXT NOT NULL DEFAULT 'submitted'
                     CHECK (status IN ('submitted', 'under_review', 'approved', 'rejected', 'revision_requested')),
    lecturer_comment TEXT,
    submitted_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_by      INTEGER REFERENCES users (id) ON DELETE SET NULL,
    reviewed_at      TEXT
);

CREATE INDEX IF NOT EXISTS idx_submissions_project ON submissions (project_id);
CREATE INDEX IF NOT EXISTS idx_submissions_student ON submissions (student_id);
CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions (status);

-- ---------------------------------------------------------------
-- Lecturer feedback
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS feedback (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id    INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    submission_id INTEGER REFERENCES submissions (id) ON DELETE SET NULL,
    lecturer_id   INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    student_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    message       TEXT NOT NULL,
    decision      TEXT CHECK (decision IS NULL OR decision IN
                       ('approved', 'rejected', 'revision_requested')),
    is_read       INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_feedback_project ON feedback (project_id);
CREATE INDEX IF NOT EXISTS idx_feedback_student ON feedback (student_id);

-- ---------------------------------------------------------------
-- In-app notifications
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    message    TEXT NOT NULL,
    link       TEXT,
    category   TEXT NOT NULL DEFAULT 'general',
    is_read    INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications (user_id, is_read);
