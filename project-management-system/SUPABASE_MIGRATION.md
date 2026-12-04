# Supabase migration guide

## Target architecture
- Flask application connects to Supabase PostgreSQL using `DATABASE_URL`.
- Submission documents are stored in the private Supabase Storage bucket named `submissions`.
- The Supabase service-role key is used only by the Flask server; never expose it in templates, JavaScript, or a public repository.
- SQLite is retained only as the one-time migration source and for isolated automated tests. Production startup requires `DATABASE_URL` and does not create a local database.

## 1. Create Supabase resources
1. Create a Supabase project.
2. Copy its PostgreSQL connection string and Project URL. Use a connection string with SSL enabled.
3. Copy the service-role key from Project Settings → API. Keep it private.
4. Create `.env` from `.env.example` and fill in all values.

## 2. Install dependencies
```bash
python -m pip install -r requirements.txt
```

## 3. Migrate existing data and documents
The migration source is `instance/project.db`. The utility reads it in read-only mode, creates the PostgreSQL schema, copies all application tables while preserving IDs and password hashes, aligns identity sequences, creates/uses a private Storage bucket, and uploads each referenced submission file under its existing `stored_name`.

```bash
python scripts/migrate_sqlite_to_supabase.py
```

Set `SOURCE_SQLITE_PATH` if the source DB is elsewhere. The supplied archive currently contains 3 user rows, 1 academic session, and no submission rows or uploaded documents. If your working copy has additional data/files, run the script against that complete source.

## 4. Configure deployment
Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=submissions`, and a strong `SECRET_KEY` in your hosting provider's environment settings. Do not upload `.env` or commit real credentials.

## 5. Verify before cutover
- Compare row counts for all nine tables between SQLite and PostgreSQL.
- Sign in with existing administrator, lecturer, and student accounts.
- Test create/edit/deactivate, topic proposals, assignments, feedback, notifications, and submissions.
- Upload and download PDF and DOCX files; confirm bucket access is private.
- Keep the original SQLite DB and uploaded-file backup until verification is complete.

## Important
This repository can be prepared for Supabase without your credentials, but the actual remote import cannot run until `.env` contains your Supabase project connection details. Never paste your service-role key into chat or commit it.
