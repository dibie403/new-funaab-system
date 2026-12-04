"""Validated document uploads backed by Supabase Storage in production.

The local filesystem branch is deliberately restricted to automated tests.
"""
import io
import os
import re
import uuid
import zipfile

from flask import current_app, send_file
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = ("pdf", "docx")
DEFAULT_MAX_BYTES = 10 * 1024 * 1024
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
STORED_NAME_PATTERN = re.compile(r"^[0-9a-f]{32}\.(pdf|docx)$")
EXECUTABLE_EXTENSIONS = {"exe","msi","bat","cmd","com","scr","pif","dll","sys","jar","js","jse","vbs","vbe","wsf","ps1","psm1","sh","bash","bin","app","apk","dmg","php","phtml","py","pl","rb","cgi","lnk","reg","hta","cpl","msc"}
MIME_TYPES = {"pdf":"application/pdf", "docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _storage():
    from supabase import create_client
    url = current_app.config.get("SUPABASE_URL")
    key = current_app.config.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for document storage.")
    return create_client(url, key).storage.from_(current_app.config.get("SUPABASE_STORAGE_BUCKET", "submissions"))


def max_upload_bytes():
    return int(current_app.config.get("MAX_UPLOAD_BYTES", DEFAULT_MAX_BYTES))


def upload_dir():
    """Test-only upload directory."""
    if not current_app.config.get("TESTING"):
        raise RuntimeError("Local upload directories are disabled outside tests.")
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], "submissions")
    os.makedirs(path, exist_ok=True)
    return path


def _extension_parts(filename):
    base = filename.replace("\\", "/").split("/")[-1]
    return [part.lower() for part in base.split(".")[1:]]


def _looks_like_docx(stream):
    try:
        with zipfile.ZipFile(stream) as archive:
            names = archive.namelist()
            return "[Content_Types].xml" in names and any(n.startswith("word/") for n in names) and sum(i.file_size for i in archive.infolist()) <= MAX_UNZIPPED_BYTES
    except (zipfile.BadZipFile, OSError, ValueError):
        return False


def validate_upload(file):
    if file is None or not (file.filename or "").strip():
        return "Choose a file to upload.", None, 0, None
    parts = _extension_parts(file.filename)
    ext = parts[-1] if parts else ""
    if ext not in ALLOWED_EXTENSIONS:
        return "Only PDF and DOCX files are allowed.", None, 0, None
    if any(part in EXECUTABLE_EXTENSIONS for part in parts[:-1]):
        return "Executable files are not allowed.", None, 0, None
    stream = file.stream
    stream.seek(0, os.SEEK_END); size = stream.tell(); stream.seek(0)
    if size == 0:
        return "The file is empty.", None, 0, None
    limit = max_upload_bytes()
    if size > limit:
        return f"The file is too large. The limit is {limit / (1024 * 1024):g} MB.", None, 0, None
    head = stream.read(1024); stream.seek(0)
    if ext == "pdf" and b"%PDF-" not in head:
        return "This file is not a valid PDF.", None, 0, None
    if ext == "docx" and (not head.startswith(b"PK\x03\x04") or not _looks_like_docx(stream)):
        stream.seek(0)
        return "This file is not a valid DOCX document.", None, 0, None
    stream.seek(0)
    cleaned = secure_filename(file.filename.replace("\\", "/").split("/")[-1])
    if not cleaned or not cleaned.lower().endswith("." + ext): cleaned = f"document.{ext}"
    return None, ext, size, cleaned[-150:]


def store_upload(file, ext):
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    file.stream.seek(0)
    if current_app.config.get("TESTING"):
        file.save(os.path.join(upload_dir(), stored_name))
    else:
        content = file.stream.read()
        _storage().upload(stored_name, content, file_options={"content-type": MIME_TYPES[ext], "upsert": "false"})
    return stored_name


def delete_stored_file(stored_name):
    if not stored_name or not STORED_NAME_PATTERN.fullmatch(stored_name):
        return
    if current_app.config.get("TESTING"):
        path = resolve_stored_file(stored_name)
        if path:
            try: os.remove(path)
            except OSError: pass
    else:
        _storage().remove([stored_name])


def resolve_stored_file(stored_name):
    """Test-only local path resolver; production downloads use Storage."""
    if not current_app.config.get("TESTING") or not stored_name or not STORED_NAME_PATTERN.fullmatch(stored_name):
        return None
    folder = os.path.realpath(upload_dir())
    path = os.path.realpath(os.path.join(folder, stored_name))
    return path if os.path.dirname(path) == folder and os.path.isfile(path) else None


def send_submission_file(submission):
    stored_name = submission["stored_name"]
    if not stored_name or not STORED_NAME_PATTERN.fullmatch(stored_name):
        return None
    ext = stored_name.rsplit(".", 1)[-1]
    if current_app.config.get("TESTING"):
        path = resolve_stored_file(stored_name)
        if path is None: return None
        response = send_file(path, mimetype=MIME_TYPES[ext], as_attachment=True, download_name=submission["original_name"], max_age=0)
    else:
        content = _storage().download(stored_name)
        response = send_file(io.BytesIO(content), mimetype=MIME_TYPES[ext], as_attachment=True, download_name=submission["original_name"], max_age=0)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
