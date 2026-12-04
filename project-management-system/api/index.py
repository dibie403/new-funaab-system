"""Vercel entrypoint for the Flask application.

This file only exposes the existing application factory as a WSGI ``app``;
no application logic lives here.
"""
import os
import sys

# Vercel runs the function from a bundle where the project root is the parent
# of this file. Make sure the application modules (app.py, models.py, ...) are
# importable regardless of the working directory used by the runtime.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import create_app  # noqa: E402

app = create_app()
