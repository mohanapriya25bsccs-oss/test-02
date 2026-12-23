"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    SECRET_KEY_IS_EPHEMERAL = not bool(os.environ.get("SECRET_KEY"))
    DEBUG = _get_bool("FLASK_DEBUG", False)

    DATABASE_PATH = Path(
        os.environ.get("DATABASE_PATH") or (BASE_DIR / "database" / "birdbuddy.db")
    )
    UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", 10 * 1024 * 1024))

    # Session & cookie security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _get_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 7  # 7 days

    # Upload allowlists
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
    ALLOWED_AUDIO_EXTENSIONS = {"wav", "mp3", "ogg", "m4a", "flac"}

    # AI Image Identification settings
    AI_IMAGE_PROVIDER = os.environ.get("AI_IMAGE_PROVIDER", "none").strip().lower()
    HF_API_TOKEN = os.environ.get("HF_API_TOKEN", "").strip()
    HF_BIRD_IMAGE_MODEL = os.environ.get(
        "HF_BIRD_IMAGE_MODEL", "chriamue/bird-species-classifier"
    ).strip()
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_VISION_MODEL = os.environ.get("GEMINI_VISION_MODEL", "gemini-2.0-flash").strip()
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
    OPENAI_VISION_MODEL = os.environ.get("OPENAI_VISION_MODEL", "gpt-4o-mini").strip()
    INATURALIST_API_TOKEN = os.environ.get("INATURALIST_API_TOKEN", "").strip()
    INATURALIST_API_URL = os.environ.get(
        "INATURALIST_API_URL",
        "https://api.inaturalist.org/v1/computervision/score_image",
    ).strip()

    # AI Audio Identification settings
    AI_AUDIO_PROVIDER = os.environ.get("AI_AUDIO_PROVIDER", "none").strip().lower()
    HF_BIRD_AUDIO_MODEL = os.environ.get("HF_BIRD_AUDIO_MODEL", "").strip()
    AUDIO_API_URL = os.environ.get("AUDIO_API_URL", "").strip()
    AUDIO_API_KEY = os.environ.get("AUDIO_API_KEY", "").strip()
