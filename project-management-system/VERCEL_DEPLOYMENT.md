# Deploying to Vercel

Vercel deployment files have been added at two levels so the app works either
way. Application logic was **not** changed.

## Option A — deploy the inner folder (recommended)

Set Vercel **Root Directory** to `project-management-system` and deploy.

Files used:

- `project-management-system/vercel.json`
- `project-management-system/api/index.py` (exposes the existing `create_app()` as `app`)
- `project-management-system/.vercelignore`
- `project-management-system/.python-version`
- `project-management-system/instance/.gitkeep` (keeps the Flask instance path present on the read-only filesystem)

## Option B — deploy the downloaded folder directly

Deploy the outer folder `project-management-system-supabase-ready` as-is.

Files used:

- `vercel.json`
- `api/index.py`
- `requirements.txt` (mirrors the inner requirements file)
- `.vercelignore`
- `.python-version`

## Environment variables (required)

Set these in the Vercel project dashboard (Settings → Environment Variables):

- `SECRET_KEY`
- `DATABASE_URL`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_STORAGE_BUCKET` (defaults to `submissions` if omitted)

The local `.env` file is deliberately excluded by `.vercelignore`; Vercel uses
the dashboard values instead. Do not commit or upload real credentials.

## Notes

- Python 3.13 is pinned via `.python-version`.
- Templates, static assets, and `schema.postgres.sql` are explicitly included
  in the function bundle because Flask loads them at runtime.
- `framework: null` keeps this as a file-based Python function so the existing
  app factory is used without changing source files.
- Uploads use Supabase Storage in production; no writable local folder is needed.
