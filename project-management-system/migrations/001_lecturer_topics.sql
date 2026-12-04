-- Lecturer-proposed topics (run once in the Supabase SQL editor on an existing database).
-- Safe to re-run. New installs get this column from schema.postgres.sql.
ALTER TABLE project_topics
    ADD COLUMN IF NOT EXISTS lecturer_id INTEGER REFERENCES users (id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS idx_topics_lecturer ON project_topics (lecturer_id);
