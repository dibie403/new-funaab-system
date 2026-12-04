"""One-time migration from the supplied SQLite DB to Supabase PostgreSQL + Storage.

Run from the project root after configuring .env. The source SQLite DB is read-only.
"""
import os
import re
import sqlite3
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv
from supabase import create_client

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
SOURCE_DB = Path(os.getenv("SOURCE_SQLITE_PATH", ROOT / "instance" / "project.db"))
DATABASE_URL = os.environ["DATABASE_URL"]
SUPABASE_URL = os.environ["SUPABASE_URL"]
SERVICE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "submissions")

TABLES = ["users", "academic_sessions", "project_topics", "projects", "lecturer_assignments", "milestones", "submissions", "feedback", "notifications"]


def ensure_bucket(client):
    try:
        client.storage.create_bucket(BUCKET, options={"public": False, "file_size_limit": 10 * 1024 * 1024, "allowed_mime_types": ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"]})
        print(f"Created private Storage bucket: {BUCKET}")
    except Exception as exc:
        # Existing bucket is expected on reruns; fail for other errors.
        message = str(exc).lower()
        if "already exists" not in message and "duplicate" not in message and "409" not in message:
            raise
        print(f"Using existing Storage bucket: {BUCKET}")


def main():
    if not SOURCE_DB.is_file():
        raise SystemExit(f"SQLite source database not found: {SOURCE_DB}")
    sqlite = sqlite3.connect(f"file:{SOURCE_DB}?mode=ro", uri=True)
    sqlite.row_factory = sqlite3.Row
    storage = create_client(SUPABASE_URL, SERVICE_KEY)
    ensure_bucket(storage)

    with psycopg.connect(DATABASE_URL) as pg:
        with pg.cursor() as cur:
            cur.execute((ROOT / "schema.postgres.sql").read_text())
        pg.commit()

        for table in TABLES:
            rows = sqlite.execute(f'SELECT * FROM "{table}"').fetchall()
            if not rows:
                print(f"{table}: 0 rows")
                continue
            columns = list(rows[0].keys())
            insert = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT (id) DO NOTHING").format(
                sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
            )
            with pg.cursor() as cur:
                cur.executemany(insert, [tuple(row[col] for col in columns) for row in rows])
            pg.commit()
            print(f"{table}: migrated {len(rows)} rows (existing IDs preserved)")

        # Align identity sequences after preserving explicit SQLite IDs.
        with pg.cursor() as cur:
            for table in TABLES:
                cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({}, 'id'), COALESCE((SELECT MAX(id) FROM {}), 1), (SELECT COUNT(*) > 0 FROM {}))").format(
                    sql.Literal(table), sql.Identifier(table), sql.Identifier(table)))
        pg.commit()

    # Upload each submission's stored file under the same object key.
    submissions = sqlite.execute("SELECT id, stored_name FROM submissions").fetchall()
    uploaded = 0
    missing = []
    for row in submissions:
        stored = row["stored_name"]
        if not stored or not re.fullmatch(r"[0-9a-f]{32}\.(pdf|docx)", stored):
            missing.append((row["id"], stored)); continue
        candidates = [ROOT / "uploads" / "submissions" / stored, ROOT / "uploads" / stored]
        local = next((p for p in candidates if p.is_file()), None)
        if local is None:
            missing.append((row["id"], stored)); continue
        ext = local.suffix.lower()
        mime = "application/pdf" if ext == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        storage.storage.from_(BUCKET).upload(stored, local.read_bytes(), file_options={"content-type": mime, "upsert": "true"})
        uploaded += 1
    sqlite.close()
    print(f"\nStorage files uploaded: {uploaded}")
    if missing:
        print("Files referenced by DB but not found locally:")
        for item in missing: print(f"  submission_id={item[0]} stored_name={item[1]}")
        raise SystemExit("Migration stopped: resolve missing files before switching production traffic.")
    print("Migration completed. Verify row counts and file downloads before deploying.")


if __name__ == "__main__":
    main()
