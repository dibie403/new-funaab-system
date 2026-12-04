"""Vercel entrypoint when the downloaded folder is deployed as the project root.

Delegates to the existing Flask application factory; no application logic is
changed or duplicated here.
"""
import os
import sys

OUTER_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_ROOT = os.path.join(OUTER_ROOT, "project-management-system")
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from app import create_app  # noqa: E402

app = create_app()
