"""Shared renderer for sidebar pages whose workflows arrive in later stages."""

from flask import render_template


def render_section(title, eyebrow, description, stats=None, coming=None):
    """Render a role-protected page with real counts and an honest status note.

    ``stats`` is a list of (label, value, note) tuples computed from the
    database. ``coming`` describes what will be added in a later stage.
    """
    return render_template(
        "section.html",
        title=title,
        eyebrow=eyebrow,
        description=description,
        stats=stats or [],
        coming=coming,
    )
