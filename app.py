"""BirdBuddy – Smart Birdwatching Companion (Flask Application).

Exclusively focused on wild birds, nature observation, and conservation awareness.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database.db import get_db, init_db, register_db_helpers
from services.ai_identification import (
    get_ai_status,
    identify_bird_audio,
    identify_bird_image,
)
from services.security import (
    get_csrf_token,
    is_safe_redirect_url,
    login_required,
    require_csrf,
    validate_and_save_audio,
    validate_and_save_image,
    validate_email,
    validate_password,
)

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
SEASONS = ["Spring", "Summer", "Autumn", "Winter"]
EXPERIENCE_LEVELS = ["Beginner", "Intermediate", "Experienced", "Ornithologist"]
SAFE_UPLOAD_RE = re.compile(r"^(img|aud)_[0-9a-f]{32}\.(jpg|jpeg|png|webp|wav|mp3|ogg|m4a|flac)$")


def _safe_csv_cell(value: Any) -> str:
    """Protect exported CSV files against spreadsheet formula injection."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _load_birds_filtered(
    db,
    query: str = "",
    habitat: str = "",
    family: str = "",
    size: str = "",
    status: str = "",
    migratory: str = "",
    sort: str = "name_asc",
):
    """Query wild birds table with parameterized search, filters, and sort order."""
    sql = "SELECT * FROM birds WHERE 1=1"
    params: list[Any] = []

    if query:
        like = f"%{query}%"
        sql += (
            " AND (common_name LIKE ? OR scientific_name LIKE ?"
            " OR bird_family LIKE ? OR description LIKE ?)"
        )
        params.extend([like, like, like, like])
    if habitat:
        sql += " AND (habitat = ? OR secondary_habitats LIKE ?)"
        params.extend([habitat, f"%{habitat}%"])
    if family:
        sql += " AND bird_family = ?"
        params.append(family)
    if size:
        sql += " AND size_category = ?"
        params.append(size)
    if status:
        sql += " AND conservation_status = ?"
        params.append(status)
    if migratory:
        sql += " AND migratory_status = ?"
        params.append(migratory)

    order_map = {
        "name_asc": "common_name ASC",
        "name_desc": "common_name DESC",
        "size_asc": "CASE size_category WHEN 'Small' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, common_name ASC",
        "size_desc": "CASE size_category WHEN 'Large' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, common_name ASC",
        "status": (
            "CASE status_code WHEN 'CR' THEN 1 WHEN 'EN' THEN 2 WHEN 'VU' THEN 3"
            " WHEN 'NT' THEN 4 ELSE 5 END, common_name ASC"
        ),
    }
    sql += f" ORDER BY {order_map.get(sort, 'common_name ASC')}"
    return db.execute(sql, params).fetchall()


def _get_filter_options(db) -> dict[str, list[str]]:
    habitats = sorted(
        {row["habitat"] for row in db.execute("SELECT DISTINCT habitat FROM birds").fetchall()}
    )
    families = [
        row["bird_family"]
        for row in db.execute("SELECT DISTINCT bird_family FROM birds ORDER BY bird_family ASC").fetchall()
    ]
    return {
        "habitats": habitats,
        "families": families,
        "sizes": ["Small", "Medium", "Large"],
        "statuses": [
            "Least Concern",
            "Near Threatened",
            "Vulnerable",
            "Endangered",
            "Critically Endangered",
        ],
        "migratory_options": ["Resident", "Partial Migrant", "Migratory"],
    }


def _get_user_favourite_ids(db, user_id: int | None) -> set[int]:
    if not user_id:
        return set()
    rows = db.execute("SELECT bird_id FROM favourites WHERE user_id = ?", (user_id,)).fetchall()
    return {row["bird_id"] for row in rows}


def _validate_sighting_form(form_data, db) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    bird_id_raw = (form_data.get("bird_id") or "").strip()
    custom_species = (form_data.get("custom_species_name") or "").strip()
    hotspot_id_raw = (form_data.get("hotspot_id") or "").strip()
    observed_date = (form_data.get("observed_date") or "").strip()
    observed_time = (form_data.get("observed_time") or "").strip()
    general_location = (form_data.get("general_location") or "").strip()
    habitat_observed = (form_data.get("habitat_observed") or "").strip()
    count_raw = (form_data.get("individual_count") or "1").strip()
    weather = (form_data.get("weather_conditions") or "").strip()
    notes = (form_data.get("notes") or "").strip()

    bird_id: int | None = None
    if bird_id_raw and bird_id_raw != "other":
        try:
            bird_id = int(bird_id_raw)
        except ValueError:
            errors.append("Selected bird species is invalid.")
        else:
            exists = db.execute("SELECT id FROM birds WHERE id = ?", (bird_id,)).fetchone()
            if not exists:
                errors.append("Selected bird species was not found in the catalog.")
    elif not custom_species:
        errors.append("Please select a bird species from the list or enter an unlisted wild species name.")

    if custom_species and len(custom_species) > 120:
        errors.append("Custom species name must be 120 characters or fewer.")

    hotspot_id: int | None = None
    if hotspot_id_raw:
        try:
            hotspot_id = int(hotspot_id_raw)
        except ValueError:
            errors.append("Selected birdwatching location is invalid.")
        else:
            exists = db.execute("SELECT id FROM hotspots WHERE id = ?", (hotspot_id,)).fetchone()
            if not exists:
                errors.append("Selected birdwatching location was not found.")

    if not observed_date:
        errors.append("Observation date is required.")
    else:
        try:
            parsed_date = date.fromisoformat(observed_date)
            if parsed_date > date.today():
                errors.append("Observation date cannot be in the future.")
        except ValueError:
            errors.append("Please enter a valid date (YYYY-MM-DD).")

    if observed_time:
        try:
            datetime.strptime(observed_time, "%H:%M")
        except ValueError:
            errors.append("Please enter a valid time (HH:MM).")

    if not general_location:
        errors.append("Please enter a general location (park, wetland, or region).")
    elif len(general_location) > 160:
        errors.append("Location must be 160 characters or fewer.")

    try:
        individual_count = int(count_raw)
        if individual_count < 1 or individual_count > 10000:
            errors.append("Number of individuals observed must be between 1 and 10,000.")
    except ValueError:
        individual_count = 1
        errors.append("Number of individuals must be a whole number.")

    if len(weather) > 100:
        errors.append("Weather description must be 100 characters or fewer.")
    if len(notes) > 2000:
        errors.append("Field notes must be 2,000 characters or fewer.")

    cleaned = {
        "bird_id": bird_id,
        "custom_species_name": "" if bird_id else custom_species,
        "hotspot_id": hotspot_id,
        "observed_date": observed_date,
        "observed_time": observed_time,
        "general_location": general_location,
        "habitat_observed": habitat_observed[:80],
        "individual_count": individual_count,
        "weather_conditions": weather,
        "notes": notes,
    }
    return cleaned, errors


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Application factory for BirdBuddy."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    register_db_helpers(app)
    init_db(app, seed_if_empty=True)

    @app.before_request
    def load_current_user():
        g.user = None
        user_id = session.get("user_id")
        if user_id:
            row = get_db().execute(
                """
                SELECT id, full_name, email, experience_level, preferred_region, bio, created_at
                FROM users WHERE id = ?
                """,
                (user_id,),
            ).fetchone()
            if row:
                g.user = row
            else:
                session.clear()

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": get_csrf_token,
            "current_user": g.user,
            "current_year": date.today().year,
            "today_iso": date.today().isoformat(),
            "month_labels": MONTH_LABELS,
        }

    @app.after_request
    def apply_security_headers(response: Response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(self)"
        return response

    # ------------------------------------------------------------------
    # Public Pages
    # ------------------------------------------------------------------

    @app.route("/")
    def index():
        db = get_db()
        stats = {
            "species_count": db.execute("SELECT COUNT(*) FROM birds").fetchone()[0],
            "hotspot_count": db.execute("SELECT COUNT(*) FROM hotspots").fetchone()[0],
            "migration_count": db.execute("SELECT COUNT(*) FROM migration_patterns").fetchone()[0],
            "family_count": db.execute("SELECT COUNT(DISTINCT bird_family) FROM birds").fetchone()[0],
        }
        featured_birds = db.execute(
            "SELECT * FROM birds WHERE is_featured = 1 ORDER BY common_name ASC LIMIT 6"
        ).fetchall()
        sample_hotspots = db.execute(
            "SELECT * FROM hotspots ORDER BY id ASC LIMIT 3"
        ).fetchall()
        seasonal_preview = db.execute(
            """
            SELECT mp.*, b.common_name, b.scientific_name, b.slug, b.image_path, b.status_code
            FROM migration_patterns mp
            JOIN birds b ON b.id = mp.bird_id
            ORDER BY mp.id ASC
            LIMIT 4
            """
        ).fetchall()
        fav_ids = _get_user_favourite_ids(db, session.get("user_id"))
        return render_template(
            "index.html",
            stats=stats,
            featured_birds=featured_birds,
            sample_hotspots=sample_hotspots,
            seasonal_preview=seasonal_preview,
            fav_ids=fav_ids,
        )

    @app.route("/about")
    def about():
        db = get_db()
        ai_status = get_ai_status()
        counts = {
            "birds": db.execute("SELECT COUNT(*) FROM birds").fetchone()[0],
            "hotspots": db.execute("SELECT COUNT(*) FROM hotspots").fetchone()[0],
            "migrations": db.execute("SELECT COUNT(*) FROM migration_patterns").fetchone()[0],
        }
        return render_template("about.html", ai_status=ai_status, counts=counts)

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------

    @app.route("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        uid = session["user_id"]

        total_sightings = db.execute(
            "SELECT COUNT(*) FROM sightings WHERE user_id = ?", (uid,)
        ).fetchone()[0]
        total_individuals = db.execute(
            "SELECT COALESCE(SUM(individual_count), 0) FROM sightings WHERE user_id = ?", (uid,)
        ).fetchone()[0]
        unique_species = db.execute(
            """
            SELECT COUNT(DISTINCT COALESCE(CAST(bird_id AS TEXT), LOWER(TRIM(custom_species_name))))
            FROM sightings
            WHERE user_id = ?
            """,
            (uid,),
        ).fetchone()[0]
        favourites_count = db.execute(
            "SELECT COUNT(*) FROM favourites WHERE user_id = ?", (uid,)
        ).fetchone()[0]
        catalog_total = db.execute("SELECT COUNT(*) FROM birds").fetchone()[0]

        current_month_prefix = date.today().strftime("%Y-%m")
        this_month_count = db.execute(
            "SELECT COUNT(*) FROM sightings WHERE user_id = ? AND observed_date LIKE ?",
            (uid, f"{current_month_prefix}%"),
        ).fetchone()[0]

        recent_sightings = db.execute(
            """
            SELECT s.*, b.common_name, b.scientific_name, b.slug AS bird_slug,
                   b.image_path, b.habitat AS bird_habitat, h.name AS hotspot_name
            FROM sightings s
            LEFT JOIN birds b ON b.id = s.bird_id
            LEFT JOIN hotspots h ON h.id = s.hotspot_id
            WHERE s.user_id = ?
            ORDER BY s.observed_date DESC, s.id DESC
            LIMIT 6
            """,
            (uid,),
        ).fetchall()

        habitat_rows = db.execute(
            """
            SELECT COALESCE(NULLIF(s.habitat_observed, ''), b.habitat, 'Unspecified') AS label,
                   COUNT(*) AS cnt
            FROM sightings s
            LEFT JOIN birds b ON b.id = s.bird_id
            WHERE s.user_id = ?
            GROUP BY label
            ORDER BY cnt DESC
            LIMIT 6
            """,
            (uid,),
        ).fetchall()
        max_habitat = max((r["cnt"] for r in habitat_rows), default=1)

        fav_birds = db.execute(
            """
            SELECT b.*
            FROM favourites f
            JOIN birds b ON b.id = f.bird_id
            WHERE f.user_id = ?
            ORDER BY f.created_at DESC
            LIMIT 4
            """,
            (uid,),
        ).fetchall()

        # Monthly activity for the last 6 months
        today = date.today()
        month_buckets: list[dict[str, Any]] = []
        for offset in range(5, -1, -1):
            y = today.year
            m = today.month - offset
            while m <= 0:
                m += 12
                y -= 1
            key = f"{y:04d}-{m:02d}"
            cnt = db.execute(
                "SELECT COUNT(*) FROM sightings WHERE user_id = ? AND observed_date LIKE ?",
                (uid, f"{key}%"),
            ).fetchone()[0]
            month_buckets.append({"label": f"{MONTH_LABELS[m - 1]} '{str(y)[2:]}", "count": cnt})
        max_monthly = max((b["count"] for b in month_buckets), default=1) or 1

        alert_count = db.execute(
            "SELECT COUNT(*) FROM migration_alert_preferences WHERE user_id = ?", (uid,)
        ).fetchone()[0]

        catalog_pct = round((unique_species / catalog_total) * 100) if catalog_total else 0

        return render_template(
            "dashboard.html",
            stats={
                "total_sightings": total_sightings,
                "total_individuals": total_individuals,
                "unique_species": unique_species,
                "favourites_count": favourites_count,
                "this_month_count": this_month_count,
                "catalog_total": catalog_total,
                "catalog_pct": min(100, catalog_pct),
                "alert_count": alert_count,
            },
            recent_sightings=recent_sightings,
            habitat_rows=habitat_rows,
            max_habitat=max_habitat,
            fav_birds=fav_birds,
            month_buckets=month_buckets,
            max_monthly=max_monthly,
        )

    # ------------------------------------------------------------------
    # Explore Birds & Species Details
    # ------------------------------------------------------------------

    @app.route("/birds")
    def explore_birds():
        db = get_db()
        filters = {
            "q": (request.args.get("q") or "").strip(),
            "habitat": (request.args.get("habitat") or "").strip(),
            "family": (request.args.get("family") or "").strip(),
            "size": (request.args.get("size") or "").strip(),
            "status": (request.args.get("status") or "").strip(),
            "migratory": (request.args.get("migratory") or "").strip(),
            "sort": (request.args.get("sort") or "name_asc").strip(),
        }
        birds = _load_birds_filtered(
            db,
            query=filters["q"],
            habitat=filters["habitat"],
            family=filters["family"],
            size=filters["size"],
            status=filters["status"],
            migratory=filters["migratory"],
            sort=filters["sort"],
        )
        options = _get_filter_options(db)
        fav_ids = _get_user_favourite_ids(db, session.get("user_id"))
        return render_template(
            "birds.html",
            birds=birds,
            filters=filters,
            options=options,
            fav_ids=fav_ids,
        )

    @app.route("/api/birds")
    def api_birds():
        db = get_db()
        birds = _load_birds_filtered(
            db,
            query=(request.args.get("q") or "").strip(),
            habitat=(request.args.get("habitat") or "").strip(),
            family=(request.args.get("family") or "").strip(),
            size=(request.args.get("size") or "").strip(),
            status=(request.args.get("status") or "").strip(),
            migratory=(request.args.get("migratory") or "").strip(),
            sort=(request.args.get("sort") or "name_asc").strip(),
        )
        fav_ids = _get_user_favourite_ids(db, session.get("user_id"))
        payload = [
            {
                "id": b["id"],
                "slug": b["slug"],
                "common_name": b["common_name"],
                "scientific_name": b["scientific_name"],
                "bird_family": b["bird_family"],
                "habitat": b["habitat"],
                "size_category": b["size_category"],
                "conservation_status": b["conservation_status"],
                "status_code": b["status_code"],
                "migratory_status": b["migratory_status"],
                "image_url": url_for("static", filename=b["image_path"]),
                "detail_url": url_for("bird_detail", slug=b["slug"]),
                "is_favourite": b["id"] in fav_ids,
                "is_sample": bool(b["is_sample"]),
            }
            for b in birds
        ]
        return jsonify({"ok": True, "count": len(payload), "birds": payload})

    @app.route("/birds/<slug>")
    def bird_detail(slug: str):
        db = get_db()
        bird = db.execute("SELECT * FROM birds WHERE slug = ?", (slug,)).fetchone()
        if not bird:
            abort(404)

        fav_ids = _get_user_favourite_ids(db, session.get("user_id"))
        is_favourite = bird["id"] in fav_ids

        migrations = db.execute(
            "SELECT * FROM migration_patterns WHERE bird_id = ? ORDER BY id ASC",
            (bird["id"],),
        ).fetchall()

        related_birds = db.execute(
            """
            SELECT * FROM birds
            WHERE id != ? AND (habitat = ? OR bird_family = ?)
            ORDER BY CASE WHEN bird_family = ? THEN 0 ELSE 1 END, common_name ASC
            LIMIT 3
            """,
            (bird["id"], bird["habitat"], bird["bird_family"], bird["bird_family"]),
        ).fetchall()

        user_sighting_count = 0
        if session.get("user_id"):
            user_sighting_count = db.execute(
                "SELECT COUNT(*) FROM sightings WHERE user_id = ? AND bird_id = ?",
                (session["user_id"], bird["id"]),
            ).fetchone()[0]

        return render_template(
            "bird_detail.html",
            bird=bird,
            is_favourite=is_favourite,
            migrations=migrations,
            related_birds=related_birds,
            fav_ids=fav_ids,
            user_sighting_count=user_sighting_count,
        )

    # ------------------------------------------------------------------
    # AI Bird Image & Audio Identification
    # ------------------------------------------------------------------

    @app.route("/identify")
    def identify():
        db = get_db()
        active_tab = "audio" if request.args.get("tab") == "audio" else "image"
        ai_status = get_ai_status()
        logs = []
        if session.get("user_id"):
            logs = db.execute(
                """
                SELECT * FROM identification_logs
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 8
                """,
                (session["user_id"],),
            ).fetchall()
        sample_birds = db.execute(
            "SELECT common_name, scientific_name, slug, habitat, field_marks FROM birds ORDER BY common_name ASC"
        ).fetchall()
        return render_template(
            "identify.html",
            active_tab=active_tab,
            ai_status=ai_status,
            logs=logs,
            sample_birds=sample_birds,
        )

    @app.route("/api/identify/image", methods=["POST"])
    def api_identify_image():
        require_csrf()
        uploaded = request.files.get("bird_image")
        file_info, err = validate_and_save_image(uploaded)
        if err:
            return jsonify({"ok": False, "error": err}), 400

        result = identify_bird_image(file_info)
        metadata = {
            "width": file_info["width"],
            "height": file_info["height"],
            "format": file_info["format"],
            "size_kb": round(file_info["file_size_bytes"] / 1024, 1),
        }

        db = get_db()
        db.execute(
            """
            INSERT INTO identification_logs (
                user_id, media_type, original_filename, stored_filename,
                file_size_bytes, mime_type, provider, status, summary_message, raw_metadata
            ) VALUES (?, 'image', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session.get("user_id"),
                file_info["original_filename"],
                file_info["stored_filename"],
                file_info["file_size_bytes"],
                file_info["mime_type"],
                result["provider"],
                result["status"],
                result["message"],
                json.dumps(metadata),
            ),
        )
        db.commit()

        http_status = 200 if result["status"] == "completed" else 503
        return (
            jsonify(
                {
                    "ok": result["status"] == "completed",
                    "status": result["status"],
                    "provider": result["provider"],
                    "message": result["message"],
                    "setup_hint": result.get("setup_hint", []),
                    "predictions": result.get("predictions", []),
                    "file": {
                        "name": file_info["original_filename"],
                        "preview_url": url_for("serve_upload", filename=file_info["stored_filename"]),
                        "metadata": metadata,
                    },
                }
            ),
            http_status,
        )

    @app.route("/api/identify/audio", methods=["POST"])
    def api_identify_audio():
        require_csrf()
        uploaded = request.files.get("bird_audio")
        file_info, err = validate_and_save_audio(uploaded)
        if err:
            return jsonify({"ok": False, "error": err}), 400

        result = identify_bird_audio(file_info)
        metadata = {
            "format": file_info["format"],
            "size_kb": round(file_info["file_size_bytes"] / 1024, 1),
        }

        db = get_db()
        db.execute(
            """
            INSERT INTO identification_logs (
                user_id, media_type, original_filename, stored_filename,
                file_size_bytes, mime_type, provider, status, summary_message, raw_metadata
            ) VALUES (?, 'audio', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session.get("user_id"),
                file_info["original_filename"],
                file_info["stored_filename"],
                file_info["file_size_bytes"],
                file_info["mime_type"],
                result["provider"],
                result["status"],
                result["message"],
                json.dumps(metadata),
            ),
        )
        db.commit()

        http_status = 200 if result["status"] == "completed" else 503
        return (
            jsonify(
                {
                    "ok": result["status"] == "completed",
                    "status": result["status"],
                    "provider": result["provider"],
                    "message": result["message"],
                    "setup_hint": result.get("setup_hint", []),
                    "predictions": result.get("predictions", []),
                    "file": {
                        "name": file_info["original_filename"],
                        "audio_url": url_for("serve_upload", filename=file_info["stored_filename"]),
                        "mime_type": file_info["mime_type"],
                        "metadata": metadata,
                    },
                }
            ),
            http_status,
        )

    @app.route("/uploads/<filename>")
    def serve_upload(filename: str):
        if not SAFE_UPLOAD_RE.match(filename):
            abort(404)
        response = send_from_directory(app.config["UPLOAD_FOLDER"], filename)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        return response

    # ------------------------------------------------------------------
    # Sighting Journal, History & CSV Export
    # ------------------------------------------------------------------

    @app.route("/sightings")
    @login_required
    def sightings():
        db = get_db()
        uid = session["user_id"]
        q = (request.args.get("q") or "").strip()
        date_from = (request.args.get("from") or "").strip()
        date_to = (request.args.get("to") or "").strip()
        view_mode = "list" if request.args.get("view") == "list" else "card"

        sql = """
            SELECT s.*, b.common_name, b.scientific_name, b.slug AS bird_slug,
                   b.image_path, b.status_code, h.name AS hotspot_name
            FROM sightings s
            LEFT JOIN birds b ON b.id = s.bird_id
            LEFT JOIN hotspots h ON h.id = s.hotspot_id
            WHERE s.user_id = ?
        """
        params: list[Any] = [uid]
        if q:
            like = f"%{q}%"
            sql += (
                " AND (COALESCE(b.common_name, s.custom_species_name) LIKE ?"
                " OR COALESCE(b.scientific_name, '') LIKE ?"
                " OR s.general_location LIKE ? OR s.notes LIKE ?)"
            )
            params.extend([like, like, like, like])
        if date_from:
            sql += " AND s.observed_date >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND s.observed_date <= ?"
            params.append(date_to)
        sql += " ORDER BY s.observed_date DESC, s.observed_time DESC, s.id DESC"

        rows = db.execute(sql, params).fetchall()
        return render_template(
            "sightings.html",
            sightings=rows,
            filters={"q": q, "from": date_from, "to": date_to, "view": view_mode},
        )

    @app.route("/sightings/new", methods=["GET", "POST"])
    @login_required
    def new_sighting():
        db = get_db()
        birds = db.execute(
            "SELECT id, slug, common_name, scientific_name, habitat FROM birds ORDER BY common_name ASC"
        ).fetchall()
        hotspots = db.execute(
            "SELECT id, slug, name, region, habitat_type FROM hotspots ORDER BY name ASC"
        ).fetchall()

        form_values: dict[str, Any] = {
            "bird_id": "",
            "custom_species_name": "",
            "hotspot_id": "",
            "observed_date": date.today().isoformat(),
            "observed_time": "",
            "general_location": "",
            "habitat_observed": "",
            "individual_count": 1,
            "weather_conditions": "",
            "notes": "",
        }

        if request.method == "GET":
            prefill_bird = (request.args.get("bird") or "").strip()
            if prefill_bird:
                b = db.execute("SELECT id, habitat FROM birds WHERE slug = ?", (prefill_bird,)).fetchone()
                if b:
                    form_values["bird_id"] = str(b["id"])
                    form_values["habitat_observed"] = b["habitat"]
            prefill_hotspot = (request.args.get("hotspot") or "").strip()
            if prefill_hotspot:
                h = db.execute(
                    "SELECT id, name, region, habitat_type FROM hotspots WHERE slug = ?",
                    (prefill_hotspot,),
                ).fetchone()
                if h:
                    form_values["hotspot_id"] = str(h["id"])
                    form_values["general_location"] = f"{h['name']}, {h['region']}"
                    if not form_values["habitat_observed"]:
                        form_values["habitat_observed"] = h["habitat_type"]
            return render_template(
                "sighting_form.html",
                mode="create",
                sighting_id=None,
                birds=birds,
                hotspots=hotspots,
                values=form_values,
                errors=[],
            )

        require_csrf()
        cleaned, errors = _validate_sighting_form(request.form, db)
        if errors:
            values = dict(request.form)
            return (
                render_template(
                    "sighting_form.html",
                    mode="create",
                    sighting_id=None,
                    birds=birds,
                    hotspots=hotspots,
                    values=values,
                    errors=errors,
                ),
                400,
            )

        db.execute(
            """
            INSERT INTO sightings (
                user_id, bird_id, custom_species_name, hotspot_id,
                observed_date, observed_time, general_location, habitat_observed,
                individual_count, weather_conditions, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session["user_id"],
                cleaned["bird_id"],
                cleaned["custom_species_name"],
                cleaned["hotspot_id"],
                cleaned["observed_date"],
                cleaned["observed_time"],
                cleaned["general_location"],
                cleaned["habitat_observed"],
                cleaned["individual_count"],
                cleaned["weather_conditions"],
                cleaned["notes"],
            ),
        )
        db.commit()
        flash("Wild bird sighting recorded in your journal!", "success")
        return redirect(url_for("sightings"))

    @app.route("/sightings/<int:sighting_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_sighting(sighting_id: int):
        db = get_db()
        sighting = db.execute(
            "SELECT * FROM sightings WHERE id = ? AND user_id = ?",
            (sighting_id, session["user_id"]),
        ).fetchone()
        if not sighting:
            abort(404)

        birds = db.execute(
            "SELECT id, slug, common_name, scientific_name, habitat FROM birds ORDER BY common_name ASC"
        ).fetchall()
        hotspots = db.execute(
            "SELECT id, slug, name, region, habitat_type FROM hotspots ORDER BY name ASC"
        ).fetchall()

        if request.method == "GET":
            values = dict(sighting)
            values["bird_id"] = str(sighting["bird_id"]) if sighting["bird_id"] else "other"
            values["hotspot_id"] = str(sighting["hotspot_id"]) if sighting["hotspot_id"] else ""
            return render_template(
                "sighting_form.html",
                mode="edit",
                sighting_id=sighting_id,
                birds=birds,
                hotspots=hotspots,
                values=values,
                errors=[],
            )

        require_csrf()
        cleaned, errors = _validate_sighting_form(request.form, db)
        if errors:
            values = dict(request.form)
            return (
                render_template(
                    "sighting_form.html",
                    mode="edit",
                    sighting_id=sighting_id,
                    birds=birds,
                    hotspots=hotspots,
                    values=values,
                    errors=errors,
                ),
                400,
            )

        db.execute(
            """
            UPDATE sightings SET
                bird_id = ?, custom_species_name = ?, hotspot_id = ?,
                observed_date = ?, observed_time = ?, general_location = ?,
                habitat_observed = ?, individual_count = ?, weather_conditions = ?,
                notes = ?, updated_at = datetime('now')
            WHERE id = ? AND user_id = ?
            """,
            (
                cleaned["bird_id"],
                cleaned["custom_species_name"],
                cleaned["hotspot_id"],
                cleaned["observed_date"],
                cleaned["observed_time"],
                cleaned["general_location"],
                cleaned["habitat_observed"],
                cleaned["individual_count"],
                cleaned["weather_conditions"],
                cleaned["notes"],
                sighting_id,
                session["user_id"],
            ),
        )
        db.commit()
        flash("Sighting updated successfully.", "success")
        return redirect(url_for("sightings"))

    @app.route("/sightings/<int:sighting_id>/delete", methods=["POST"])
    @login_required
    def delete_sighting(sighting_id: int):
        require_csrf()
        db = get_db()
        cur = db.execute(
            "DELETE FROM sightings WHERE id = ? AND user_id = ?",
            (sighting_id, session["user_id"]),
        )
        db.commit()
        if cur.rowcount == 0:
            abort(404)
        flash("Sighting removed from your journal.", "info")
        return redirect(url_for("sightings"))

    @app.route("/sightings/export.csv")
    @login_required
    def export_sightings_csv():
        db = get_db()
        rows = db.execute(
            """
            SELECT COALESCE(b.common_name, s.custom_species_name) AS species,
                   COALESCE(b.scientific_name, '') AS scientific_name,
                   s.observed_date, s.observed_time, s.individual_count,
                   s.general_location, s.habitat_observed, s.weather_conditions, s.notes
            FROM sightings s
            LEFT JOIN birds b ON b.id = s.bird_id
            WHERE s.user_id = ?
            ORDER BY s.observed_date DESC, s.id DESC
            """,
            (session["user_id"],),
        ).fetchall()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["Species", "Scientific Name", "Date", "Time", "Count", "General Location", "Habitat", "Weather", "Notes"]
        )
        for r in rows:
            writer.writerow(
                [
                    _safe_csv_cell(r["species"]),
                    _safe_csv_cell(r["scientific_name"]),
                    _safe_csv_cell(r["observed_date"]),
                    _safe_csv_cell(r["observed_time"]),
                    _safe_csv_cell(r["individual_count"]),
                    _safe_csv_cell(r["general_location"]),
                    _safe_csv_cell(r["habitat_observed"]),
                    _safe_csv_cell(r["weather_conditions"]),
                    _safe_csv_cell(r["notes"]),
                ]
            )
        return Response(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="birdbuddy-sightings.csv"'},
        )

    # ------------------------------------------------------------------
    # Life List & Favourites
    # ------------------------------------------------------------------

    @app.route("/life-list")
    @login_required
    def life_list():
        db = get_db()
        uid = session["user_id"]
        sort = request.args.get("sort", "first_desc")
        order_map = {
            "first_desc": "first_seen DESC, display_name ASC",
            "first_asc": "first_seen ASC, display_name ASC",
            "name_asc": "display_name ASC",
            "count_desc": "sighting_count DESC, display_name ASC",
        }
        order_sql = order_map.get(sort, "first_seen DESC, display_name ASC")

        entries = db.execute(
            f"""
            SELECT
                COALESCE(b.common_name, TRIM(s.custom_species_name)) AS display_name,
                b.scientific_name,
                b.slug AS bird_slug,
                b.bird_family,
                b.habitat,
                b.conservation_status,
                b.status_code,
                b.image_path,
                MIN(s.observed_date) AS first_seen,
                MAX(s.observed_date) AS last_seen,
                COUNT(s.id) AS sighting_count,
                SUM(s.individual_count) AS total_individuals,
                GROUP_CONCAT(DISTINCT s.general_location) AS locations
            FROM sightings s
            LEFT JOIN birds b ON b.id = s.bird_id
            WHERE s.user_id = ?
            GROUP BY COALESCE(CAST(s.bird_id AS TEXT), LOWER(TRIM(s.custom_species_name)))
            ORDER BY {order_sql}
            """,
            (uid,),
        ).fetchall()

        catalog_total = db.execute("SELECT COUNT(*) FROM birds").fetchone()[0]
        catalog_seen = sum(1 for e in entries if e["bird_slug"])
        family_counts = Counter(e["bird_family"] or "Unlisted" for e in entries).most_common(8)

        return render_template(
            "life_list.html",
            entries=entries,
            sort=sort,
            catalog_total=catalog_total,
            catalog_seen=catalog_seen,
            progress_pct=round((catalog_seen / catalog_total) * 100) if catalog_total else 0,
            family_counts=family_counts,
        )

    @app.route("/favourites")
    @login_required
    def favourites():
        db = get_db()
        fav_birds = db.execute(
            """
            SELECT b.*, f.created_at AS favourited_at
            FROM favourites f
            JOIN birds b ON b.id = f.bird_id
            WHERE f.user_id = ?
            ORDER BY f.created_at DESC
            """,
            (session["user_id"],),
        ).fetchall()
        fav_ids = {b["id"] for b in fav_birds}
        return render_template("favourites.html", birds=fav_birds, fav_ids=fav_ids)

    @app.route("/api/favourites/toggle", methods=["POST"])
    @login_required
    def api_toggle_favourite():
        require_csrf()
        payload = request.get_json(silent=True) or {}
        try:
            bird_id = int(payload.get("bird_id") or request.form.get("bird_id") or 0)
        except ValueError:
            return jsonify({"ok": False, "error": "Invalid bird identifier."}), 400

        db = get_db()
        bird = db.execute("SELECT id, common_name FROM birds WHERE id = ?", (bird_id,)).fetchone()
        if not bird:
            return jsonify({"ok": False, "error": "Species not found."}), 404

        existing = db.execute(
            "SELECT id FROM favourites WHERE user_id = ? AND bird_id = ?",
            (session["user_id"], bird_id),
        ).fetchone()
        if existing:
            db.execute("DELETE FROM favourites WHERE id = ?", (existing["id"],))
            db.commit()
            return jsonify(
                {
                    "ok": True,
                    "favourited": False,
                    "message": f"Removed {bird['common_name']} from favourites.",
                }
            )
        db.execute(
            "INSERT INTO favourites (user_id, bird_id) VALUES (?, ?)",
            (session["user_id"], bird_id),
        )
        db.commit()
        return jsonify(
            {
                "ok": True,
                "favourited": True,
                "message": f"Saved {bird['common_name']} to your favourites!",
            }
        )

    # ------------------------------------------------------------------
    # Migration Information & Educational Seasonal Alerts
    # ------------------------------------------------------------------

    @app.route("/migration")
    def migration():
        db = get_db()
        selected_season = (request.args.get("season") or "").strip()
        if selected_season not in SEASONS:
            selected_season = ""

        sql = """
            SELECT mp.*, b.common_name, b.scientific_name, b.slug, b.image_path,
                   b.habitat, b.conservation_status, b.status_code, b.migratory_status
            FROM migration_patterns mp
            JOIN birds b ON b.id = mp.bird_id
        """
        params: list[Any] = []
        if selected_season:
            sql += " WHERE mp.season = ?"
            params.append(selected_season)
        sql += " ORDER BY CASE mp.season WHEN 'Spring' THEN 1 WHEN 'Summer' THEN 2 WHEN 'Autumn' THEN 3 ELSE 4 END, b.common_name ASC"

        patterns = db.execute(sql, params).fetchall()
        season_counts = {
            row["season"]: row["cnt"]
            for row in db.execute(
                "SELECT season, COUNT(*) AS cnt FROM migration_patterns GROUP BY season"
            ).fetchall()
        }

        alerts = []
        if session.get("user_id"):
            alerts = db.execute(
                "SELECT * FROM migration_alert_preferences WHERE user_id = ? ORDER BY created_at DESC",
                (session["user_id"],),
            ).fetchall()

        return render_template(
            "migration.html",
            patterns=patterns,
            selected_season=selected_season,
            seasons=SEASONS,
            season_counts=season_counts,
            alerts=alerts,
            habitats=_get_filter_options(db)["habitats"],
        )

    @app.route("/migration/alerts", methods=["POST"])
    @login_required
    def add_migration_alert():
        require_csrf()
        region = (request.form.get("region") or "").strip()
        season = (request.form.get("season") or "All Seasons").strip()
        habitat_focus = (request.form.get("habitat_focus") or "All Habitats").strip()

        if not region or len(region) < 2 or len(region) > 100:
            flash("Please enter a region name (2–100 characters) for your seasonal reminder.", "error")
            return redirect(url_for("migration") + "#alerts")

        if season not in ["All Seasons"] + SEASONS:
            flash("Invalid season selected.", "error")
            return redirect(url_for("migration") + "#alerts")

        db = get_db()
        existing = db.execute(
            """
            SELECT id FROM migration_alert_preferences
            WHERE user_id = ? AND LOWER(region) = LOWER(?) AND season = ?
            """,
            (session["user_id"], region, season),
        ).fetchone()
        if existing:
            flash("You already have a seasonal reminder saved for that region and season.", "info")
            return redirect(url_for("migration") + "#alerts")

        db.execute(
            """
            INSERT INTO migration_alert_preferences (user_id, region, season, habitat_focus)
            VALUES (?, ?, ?, ?)
            """,
            (session["user_id"], region, season, habitat_focus[:60]),
        )
        db.commit()
        flash("Seasonal migration reminder preference saved (educational guidance only, not live alerts).", "success")
        return redirect(url_for("migration") + "#alerts")

    @app.route("/migration/alerts/<int:alert_id>/delete", methods=["POST"])
    @login_required
    def delete_migration_alert(alert_id: int):
        require_csrf()
        db = get_db()
        db.execute(
            "DELETE FROM migration_alert_preferences WHERE id = ? AND user_id = ?",
            (alert_id, session["user_id"]),
        )
        db.commit()
        flash("Seasonal migration preference removed.", "info")
        return redirect(url_for("migration") + "#alerts")

    # ------------------------------------------------------------------
    # Birdwatching Locations & Interactive Leaflet Map
    # ------------------------------------------------------------------

    @app.route("/hotspots")
    def hotspots():
        db = get_db()
        habitat = (request.args.get("habitat") or "").strip()
        q = (request.args.get("q") or "").strip()
        sql = "SELECT * FROM hotspots WHERE 1=1"
        params: list[Any] = []
        if habitat:
            sql += " AND habitat_type = ?"
            params.append(habitat)
        if q:
            like = f"%{q}%"
            sql += " AND (name LIKE ? OR region LIKE ? OR country LIKE ? OR notable_species LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY name ASC"
        rows = db.execute(sql, params).fetchall()
        habitats = [
            r["habitat_type"]
            for r in db.execute("SELECT DISTINCT habitat_type FROM hotspots ORDER BY habitat_type ASC").fetchall()
        ]
        return render_template(
            "hotspots.html",
            hotspots=rows,
            habitats=habitats,
            filters={"habitat": habitat, "q": q},
        )

    @app.route("/api/hotspots")
    def api_hotspots():
        db = get_db()
        habitat = (request.args.get("habitat") or "").strip()
        q = (request.args.get("q") or "").strip()
        sql = "SELECT * FROM hotspots WHERE 1=1"
        params: list[Any] = []
        if habitat:
            sql += " AND habitat_type = ?"
            params.append(habitat)
        if q:
            like = f"%{q}%"
            sql += " AND (name LIKE ? OR region LIKE ? OR country LIKE ? OR notable_species LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY name ASC"
        rows = db.execute(sql, params).fetchall()
        data = [
            {
                "id": r["id"],
                "slug": r["slug"],
                "name": r["name"],
                "region": r["region"],
                "country": r["country"],
                "habitat_type": r["habitat_type"],
                "lat": r["approx_latitude"],
                "lng": r["approx_longitude"],
                "best_seasons": r["best_seasons"],
                "notable_species": r["notable_species"],
                "difficulty": r["difficulty"],
                "log_url": url_for("new_sighting", hotspot=r["slug"]),
            }
            for r in rows
        ]
        return jsonify({"ok": True, "hotspots": data})

    # ------------------------------------------------------------------
    # Authentication & User Profile
    # ------------------------------------------------------------------

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))

        if request.method == "GET":
            return render_template(
                "register.html",
                values={},
                errors=[],
                levels=EXPERIENCE_LEVELS,
            )

        require_csrf()
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        experience_level = (request.form.get("experience_level") or "Beginner").strip()
        preferred_region = (request.form.get("preferred_region") or "").strip()

        errors: list[str] = []
        if len(full_name) < 2 or len(full_name) > 100:
            errors.append("Full name must be between 2 and 100 characters.")
        email_err = validate_email(email)
        if email_err:
            errors.append(email_err)
        pw_err = validate_password(password)
        if pw_err:
            errors.append(pw_err)
        if password != confirm_password:
            errors.append("Passwords do not match.")
        if experience_level not in EXPERIENCE_LEVELS:
            experience_level = "Beginner"
        if len(preferred_region) > 100:
            errors.append("Preferred region must be 100 characters or fewer.")

        db = get_db()
        if not email_err:
            existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                errors.append("An account with that email address already exists. Please log in instead.")

        if errors:
            return (
                render_template(
                    "register.html",
                    values={
                        "full_name": full_name,
                        "email": email,
                        "experience_level": experience_level,
                        "preferred_region": preferred_region,
                    },
                    errors=errors,
                    levels=EXPERIENCE_LEVELS,
                ),
                400,
            )

        pw_hash = generate_password_hash(password)
        cur = db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, experience_level, preferred_region)
            VALUES (?, ?, ?, ?, ?)
            """,
            (full_name, email, pw_hash, experience_level, preferred_region),
        )
        db.commit()

        session.clear()
        session.permanent = True
        session["user_id"] = cur.lastrowid
        get_csrf_token()
        flash(f"Welcome to BirdBuddy, {full_name}! Your account is ready.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))

        next_url = request.args.get("next") or request.form.get("next") or ""
        if request.method == "GET":
            return render_template("login.html", email="", errors=[], next_url=next_url)

        require_csrf()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        errors: list[str] = []
        if not email or not password:
            errors.append("Please enter both your email address and password.")
            return render_template("login.html", email=email, errors=errors, next_url=next_url), 400

        db = get_db()
        user = db.execute(
            "SELECT id, full_name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            errors.append("Invalid email address or password. Please try again.")
            return render_template("login.html", email=email, errors=errors, next_url=next_url), 401

        session.clear()
        session.permanent = True
        session["user_id"] = user["id"]
        get_csrf_token()
        flash(f"Welcome back, {user['full_name']}!", "success")
        if is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for("dashboard"))

    @app.route("/logout", methods=["POST"])
    def logout():
        require_csrf()
        session.clear()
        flash("You have been safely logged out.", "info")
        return redirect(url_for("index"))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        db = get_db()
        uid = session["user_id"]

        if request.method == "POST":
            require_csrf()
            full_name = (request.form.get("full_name") or "").strip()
            experience_level = (request.form.get("experience_level") or "Beginner").strip()
            preferred_region = (request.form.get("preferred_region") or "").strip()
            bio = (request.form.get("bio") or "").strip()

            errors = []
            if len(full_name) < 2 or len(full_name) > 100:
                errors.append("Full name must be between 2 and 100 characters.")
            if experience_level not in EXPERIENCE_LEVELS:
                experience_level = "Beginner"
            if len(preferred_region) > 100:
                errors.append("Preferred region must be 100 characters or fewer.")
            if len(bio) > 500:
                errors.append("Bio must be 500 characters or fewer.")

            if errors:
                for err in errors:
                    flash(err, "error")
            else:
                db.execute(
                    """
                    UPDATE users SET full_name = ?, experience_level = ?, preferred_region = ?,
                                     bio = ?, updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (full_name, experience_level, preferred_region, bio, uid),
                )
                db.commit()
                flash("Profile updated successfully.", "success")
            return redirect(url_for("profile"))

        stats = {
            "sightings": db.execute("SELECT COUNT(*) FROM sightings WHERE user_id = ?", (uid,)).fetchone()[0],
            "species": db.execute(
                """
                SELECT COUNT(DISTINCT COALESCE(CAST(bird_id AS TEXT), LOWER(TRIM(custom_species_name))))
                FROM sightings WHERE user_id = ?
                """,
                (uid,),
            ).fetchone()[0],
            "favourites": db.execute("SELECT COUNT(*) FROM favourites WHERE user_id = ?", (uid,)).fetchone()[0],
            "alerts": db.execute(
                "SELECT COUNT(*) FROM migration_alert_preferences WHERE user_id = ?", (uid,)
            ).fetchone()[0],
        }
        recent_activity = db.execute(
            """
            SELECT s.id, s.observed_date, s.general_location,
                   COALESCE(b.common_name, s.custom_species_name) AS species_name,
                   b.slug AS bird_slug
            FROM sightings s
            LEFT JOIN birds b ON b.id = s.bird_id
            WHERE s.user_id = ?
            ORDER BY s.observed_date DESC, s.id DESC
            LIMIT 6
            """,
            (uid,),
        ).fetchall()
        alerts = db.execute(
            "SELECT * FROM migration_alert_preferences WHERE user_id = ? ORDER BY created_at DESC",
            (uid,),
        ).fetchall()
        ident_logs = db.execute(
            "SELECT * FROM identification_logs WHERE user_id = ? ORDER BY created_at DESC LIMIT 6",
            (uid,),
        ).fetchall()
        return render_template(
            "profile.html",
            stats=stats,
            recent_activity=recent_activity,
            alerts=alerts,
            ident_logs=ident_logs,
            levels=EXPERIENCE_LEVELS,
        )

    @app.route("/profile/password", methods=["POST"])
    @login_required
    def change_password():
        require_csrf()
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        db = get_db()
        user = db.execute(
            "SELECT password_hash FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if not user or not check_password_hash(user["password_hash"], current_pw):
            flash("Your current password is incorrect.", "error")
            return redirect(url_for("profile"))

        pw_err = validate_password(new_pw)
        if pw_err:
            flash(pw_err, "error")
            return redirect(url_for("profile"))
        if new_pw != confirm_pw:
            flash("New passwords do not match.", "error")
            return redirect(url_for("profile"))

        db.execute(
            "UPDATE users SET password_hash = ?, updated_at = datetime('now') WHERE id = ?",
            (generate_password_hash(new_pw), session["user_id"]),
        )
        db.commit()
        flash("Password updated securely.", "success")
        return redirect(url_for("profile"))

    # ------------------------------------------------------------------
    # Error Handlers
    # ------------------------------------------------------------------

    @app.errorhandler(400)
    def handle_400(err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": getattr(err, "description", "Bad request.")}), 400
        return render_template("error.html", code=400, title="Bad Request", message=getattr(err, "description", "We could not process that request.")), 400

    @app.errorhandler(404)
    def handle_404(_err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Resource not found."}), 404
        return render_template("error.html", code=404, title="Page Not Found", message="That trail seems to have wandered off the map. Let's head back to the bird sanctuary."), 404

    @app.errorhandler(413)
    def handle_413(_err):
        msg = "The uploaded file is too large. Please choose a file under 10 MB."
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": msg}), 413
        return render_template("error.html", code=413, title="File Too Large", message=msg), 413

    @app.errorhandler(500)
    def handle_500(_err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "An unexpected server error occurred."}), 500
        return render_template("error.html", code=500, title="Something Went Wrong", message="An unexpected issue occurred. Please try again shortly."), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=app.config["DEBUG"],
    )
