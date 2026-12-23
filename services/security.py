"""Security, validation, CSRF, and safe upload helpers for BirdBuddy."""

from __future__ import annotations

import hmac
import re
import secrets
import uuid
from functools import wraps
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from flask import abort, current_app, flash, jsonify, redirect, request, session, url_for
from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Lightweight file signature prefixes for audio uploads
AUDIO_MAGIC_PREFIXES = (
    b"RIFF",       # WAV
    b"ID3",        # MP3 with ID3 tag
    b"\xff\xfb",   # MP3 frame sync
    b"\xff\xf3",   # MP3 frame sync
    b"\xff\xf2",   # MP3 frame sync
    b"OggS",       # OGG / Opus / Vorbis
    b"fLaC",       # FLAC
)


def get_csrf_token() -> str:
    """Return or generate a per-session CSRF token."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf() -> bool:
    """Check CSRF token from form data or X-CSRF-Token header."""
    expected = session.get("_csrf_token")
    if not expected:
        return False
    provided = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRF-Token")
        or (request.get_json(silent=True) or {}).get("csrf_token")
        or ""
    )
    return hmac.compare_digest(expected, str(provided))


def require_csrf() -> None:
    """Abort request with 400 if CSRF validation fails."""
    if not validate_csrf():
        if request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json":
            abort(400, description="Invalid or missing security token. Please refresh the page and try again.")
        abort(400, description="Invalid or missing CSRF security token. Please go back, refresh, and resubmit the form.")


def is_safe_redirect_url(target: str | None) -> bool:
    """Ensure redirect targets stay on the same origin."""
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in {"http", "https"} and ref_url.netloc == test_url.netloc


def login_required(view):
    """Redirect unauthenticated visitors to login, or return 401 for API endpoints."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Please log in to use this feature."}), 401
            flash("Please log in to access that page.", "info")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def validate_email(email: str) -> str | None:
    """Return error message if email is invalid, else None."""
    cleaned = email.strip()
    if not cleaned:
        return "Email address is required."
    if len(cleaned) > 254 or not EMAIL_REGEX.match(cleaned):
        return "Please enter a valid email address."
    return None


def validate_password(password: str, min_length: int = 8) -> str | None:
    """Return error message if password does not meet strength requirements."""
    if not password:
        return "Password is required."
    if len(password) < min_length:
        return f"Password must be at least {min_length} characters long."
    if len(password) > 128:
        return "Password is too long."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return "Password must include at least one letter and one number."
    return None


def get_file_extension(filename: str) -> str:
    """Return lowercase extension without leading dot."""
    safe = secure_filename(filename or "")
    if "." not in safe:
        return ""
    return safe.rsplit(".", 1)[1].lower()


def validate_and_save_image(file_storage: FileStorage) -> tuple[dict[str, Any] | None, str | None]:
    """Validate an uploaded bird photograph via extension, Pillow verify, and save safely."""
    if not file_storage or not file_storage.filename:
        return None, "Please select a bird photograph to upload."

    original_name = secure_filename(file_storage.filename)
    ext = get_file_extension(original_name)
    allowed = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    if ext not in allowed:
        return None, f"Unsupported image format. Please upload: {', '.join(sorted(allowed)).upper()}."

    raw_bytes = file_storage.read()
    if not raw_bytes:
        return None, "The uploaded image file is empty."

    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    if len(raw_bytes) > max_bytes:
        mb = round(max_bytes / (1024 * 1024), 1)
        return None, f"Image exceeds the maximum allowed size of {mb} MB."

    # Verify the bytes actually decode as a legitimate image using Pillow
    import io

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            width, height = img.size
            img_format = (img.format or ext).upper()
            mime_type = Image.MIME.get(img.format or "", f"image/{ext}")
    except (UnidentifiedImageError, OSError, ValueError):
        return None, "The uploaded file is not a valid or readable image."

    if width < 32 or height < 32:
        return None, "Image resolution is too small for identification (minimum 32×32 px)."

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"img_{uuid.uuid4().hex}.{ext}"
    target_path = upload_dir / stored_name
    target_path.write_bytes(raw_bytes)

    return {
        "original_filename": original_name or stored_name,
        "stored_filename": stored_name,
        "stored_path": str(target_path),
        "file_size_bytes": len(raw_bytes),
        "mime_type": mime_type,
        "width": width,
        "height": height,
        "format": img_format,
    }, None


def _looks_like_audio(header: bytes, ext: str) -> bool:
    """Validate audio header magic bytes so arbitrary binaries cannot masquerade as audio."""
    if not header:
        return False
    if any(header.startswith(prefix) for prefix in AUDIO_MAGIC_PREFIXES):
        return True
    # MP4 / M4A container carries 'ftyp' at byte offset 4
    if ext == "m4a" and len(header) >= 12 and header[4:8] == b"ftyp":
        return True
    return False


def validate_and_save_audio(file_storage: FileStorage) -> tuple[dict[str, Any] | None, str | None]:
    """Validate an uploaded bird-call recording and save it under a random UUID filename."""
    if not file_storage or not file_storage.filename:
        return None, "Please select a bird-call audio recording to upload."

    original_name = secure_filename(file_storage.filename)
    ext = get_file_extension(original_name)
    allowed = current_app.config["ALLOWED_AUDIO_EXTENSIONS"]
    if ext not in allowed:
        return None, f"Unsupported audio format. Please upload: {', '.join(sorted(allowed)).upper()}."

    raw_bytes = file_storage.read()
    if len(raw_bytes) < 64:
        return None, "The uploaded audio file is empty or too short to be valid."

    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    if len(raw_bytes) > max_bytes:
        mb = round(max_bytes / (1024 * 1024), 1)
        return None, f"Audio file exceeds the maximum allowed size of {mb} MB."

    if not _looks_like_audio(raw_bytes[:32], ext):
        return None, "File contents do not match a valid WAV, MP3, OGG, M4A, or FLAC audio recording."

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"aud_{uuid.uuid4().hex}.{ext}"
    target_path = upload_dir / stored_name
    target_path.write_bytes(raw_bytes)

    mime_map = {
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "ogg": "audio/ogg",
        "m4a": "audio/mp4",
        "flac": "audio/flac",
    }

    return {
        "original_filename": original_name or stored_name,
        "stored_filename": stored_name,
        "stored_path": str(target_path),
        "file_size_bytes": len(raw_bytes),
        "mime_type": mime_map.get(ext, "application/octet-stream"),
        "format": ext.upper(),
    }, None
