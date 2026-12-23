# BirdBuddy – Smart Birdwatching Companion

A complete, responsive Flask web application for **wild bird discovery, identification, learning, and field journaling**. BirdBuddy is built exclusively for free-living wild birds and ethical birdwatching — it is **not** a pet bird management app.

The application combines a curated wild-bird field guide, a personal sightings journal and life list, seasonal migration education, privacy-safe public hotspot mapping (Leaflet + OpenStreetMap), user accounts, and **honest pluggable AI integration** for bird photographs and bird-call recordings.

---

## Objectives

1. Help birdwatchers discover wild birds by common name, scientific name, habitat, family, size, conservation status, and migration behaviour.
2. Provide detailed, educational species profiles with field marks, diet, vocalisation, range, and conservation context.
3. Allow users to record, edit, search, filter, and export personal wild-bird sightings.
4. Automatically maintain a personal life list of unique observed species, favourites, and birding statistics.
5. Offer seasonal migration reference patterns and personal seasonal reminder preferences without pretending to provide live radar or real-time alerts.
6. Present public birdwatching hotspots on an interactive map with approximate coordinates and explicit consent before using device location.
7. Integrate **real** image and audio recognition providers via environment configuration while never fabricating predictions.
8. Follow secure development practices: salted password hashing, CSRF protection, safe file uploads, parameterised SQL, and environment-based secrets.

---

## Technology Used

| Layer | Technology |
| --- | --- |
| Frontend | HTML5, CSS3, Vanilla JavaScript (no React/Flutter/heavy frameworks) |
| Backend | Python 3 + Flask 3 (`app.py` application factory) |
| Database | SQLite with `PRAGMA foreign_keys = ON` and schema in `database/schema.sql` |
| Maps | Leaflet 1.9.4 + OpenStreetMap tiles |
| Icons | Font Awesome 6 Free (CDN) |
| Fonts | Inter & Playfair Display (Google Fonts, graceful local fallbacks) |
| Security | Werkzeug password hashing, per-session CSRF tokens, Pillow image verification, audio magic-byte checks, UUID upload filenames, security headers |
| AI | Pluggable real providers: iNaturalist Computer Vision, Hugging Face Inference API, Gemini Vision, OpenAI Vision, or a custom BirdNET-compatible audio REST endpoint |
| Environment | VS Code / Antigravity ready; `.env` via `python-dotenv` |

Python dependencies (`requirements.txt`):

```
Flask>=3.0,<4.0
Werkzeug>=3.0,<4.0
python-dotenv>=1.0,<2.0
Pillow>=10.0
requests>=2.31,<3.0
```

---

## Folder Structure

```
BirdBuddy-Web/
├── app.py                          # Flask app factory, routes, validation, error handlers
├── config.py                       # Environment-based configuration & secrets
├── requirements.txt                # Minimal Python dependencies
├── .env.example                    # Template for API keys and Flask settings (copy to .env)
├── .gitignore                      # Ignores .env, SQLite DB, uploads, caches
├── README.md                       # This documentation
├── database/
│   ├── __init__.py
│   ├── db.py                       # Per-request SQLite connection + init helpers
│   ├── schema.sql                  # Relational schema with foreign keys & indexes
│   ├── seed.py                     # Curated sample birds, hotspots, migration patterns
│   └── birdbuddy.db                # Created automatically on first run (gitignored)
├── services/
│   ├── __init__.py
│   ├── ai_identification.py        # Real image/audio provider integrations (no fake results)
│   └── security.py                 # CSRF, login decorator, validation, safe uploads
├── templates/
│   ├── base.html                   # Responsive navigation bar, footer, flash/toast system
│   ├── index.html                  # Landing page (hero, features, stats, previews)
│   ├── about.html                  # Mission, integrity principles, AI status
│   ├── dashboard.html              # Personal statistics & activity charts
│   ├── identify.html               # Image & audio identification interface
│   ├── birds.html                  # Search + multi-filter species catalog
│   ├── _bird_card.html             # Reusable bird card Jinja macro
│   ├── bird_detail.html            # Individual species profile
│   ├── sightings.html              # Sighting history (card & list views + filters)
│   ├── sighting_form.html          # Create / edit sighting journal entry
│   ├── life_list.html              # Unique observed species list & progress
│   ├── favourites.html             # Saved favourite species
│   ├── migration.html              # Seasonal flyways, timelines & reminder preferences
│   ├── hotspots.html               # Hotspot directory + Leaflet map container
│   ├── register.html               # Registration form
│   ├── login.html                  # Login form
│   ├── profile.html                # Profile editing, password change, activity
│   └── error.html                  # Friendly 400/404/413/500 pages
└── static/
    ├── css/style.css               # Nature-inspired responsive design system
    ├── js/main.js                  # Navigation, toasts, favourites, AJAX filters, identify forms
    ├── js/map.js                   # Leaflet map, markers, consent-based approximate geolocation
    ├── images/hero-wetland.jpg     # Original AI-generated hero photograph (copyright-safe)
    ├── images/birds/               # Original AI-generated photos & vector field illustrations
    └── uploads/                    # Validated user uploads (UUID filenames; gitignored)
```

---

## Installation Instructions

1. **Install Python 3.10+** (3.15 tested) and verify:
   ```powershell
   python --version
   ```
2. **Open the project** in VS Code or Antigravity:
   ```powershell
   cd BirdBuddy-Web
   ```
3. **Create and activate a virtual environment** (recommended):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
4. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
5. **Configure secrets and optional AI credentials**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Generate a real `SECRET_KEY`:
   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Paste it into `.env` as `SECRET_KEY=...`. **Never commit `.env`.** If `SECRET_KEY` is unset, Flask uses an ephemeral random key (all sessions reset on restart) and the application reports it as ephemeral.
6. **Run the app**:
   ```powershell
   python app.py
   ```
7. **Open** `http://127.0.0.1:5000` in your browser.

On first startup, `init_db()` creates `database/birdbuddy.db` from `database/schema.sql` and seeds curated sample records if the tables are empty.

---

## How to Run the Project

```powershell
# Standard run
python app.py

# Optional: custom port
$env:PORT=8080
python app.py

# Optional: enable debug mode via .env
FLASK_DEBUG=1
```

For a production demonstration, set a persistent `SECRET_KEY`, `FLASK_DEBUG=0`, and `SESSION_COOKIE_SECURE=1` when serving over HTTPS.

---

## Database Details

SQLite database: `database/birdbuddy.db` (path overridable with `DATABASE_PATH`). Foreign keys are enabled on every connection.

| Table | Purpose | Key relationships |
| --- | --- | --- |
| `users` | Accounts: name, email (unique, case-insensitive), `password_hash`, experience level, region, bio | Parent of `sightings`, `favourites`, `migration_alert_preferences`, `identification_logs` |
| `birds` | Wild bird catalog: common/scientific name, family, order, habitat, size, measurements, diet, conservation status & code, migratory status, description, field marks, behaviour, facts, image credit, sample flag | Parent of `sightings`, `favourites`, `migration_patterns` |
| `hotspots` | Public birdwatching locations with approximate public lat/lng, habitat type, seasons, notable species, visitor tips | Referenced by `sightings.hotspot_id` (`ON DELETE SET NULL`) |
| `sightings` | Personal journal: species (catalog `bird_id` or unlisted custom name), date, time, general location, habitat, count, weather, notes | `user_id` → `users` (`CASCADE`); `bird_id` → `birds` (`SET NULL`); `hotspot_id` → `hotspots` (`SET NULL`) |
| `favourites` | Bookmarked species per user | `user_id` → `users` (`CASCADE`), `bird_id` → `birds` (`CASCADE`), `UNIQUE(user_id, bird_id)` |
| `migration_patterns` | Seasonal educational flyway patterns and active month numbers | `bird_id` → `birds` (`CASCADE`) |
| `migration_alert_preferences` | User's saved seasonal planning reminders (not live alerts) | `user_id` → `users` (`CASCADE`), `UNIQUE(user_id, region, season)` |
| `identification_logs` | Audit trail of validated image/audio uploads, provider used, status, summary | `user_id` → `users` (`SET NULL`) |

Indexes on species names, habitat, family, status, sightings by user/date and bird, favourites by user, migration season, and identification logs support responsive searching and filtering.

### Sample Data Transparency

All seeded catalog content is explicitly flagged `is_sample = 1` and labelled **Sample** throughout the UI. `seed.py` includes **18 wild bird species**, **10 public birdwatching hotspots**, and **14 educational seasonal migration patterns**. Images are original AI-generated wildlife photographs and original vector field-guide illustrations created for BirdBuddy (copyright-safe). No sample user accounts or passwords are seeded.

---

## Application Features

### Public Exploration
- **Landing Page**: hero with bird photography, live database stats, feature highlights, featured species, migration and hotspot previews.
- **Responsive Navigation Bar**: Home, Identify Birds, Explore Birds, My Sightings, Life List, Migration, About, plus auth/dashboard controls; collapsible mobile menu.
- **Bird Information Database & Profiles**: common/scientific name, family, order, habitat, diet, size/measurements, conservation status (IUCN category code), field marks, call description, behaviour, interesting facts, range, and related species.
- **Search & Filters**: live/parameterised search by common or scientific name plus habitat, family, size, conservation status, migratory status, and sorting.
- **Birdwatching Locations & Interactive Map**: Leaflet + OpenStreetMap with approximate public reserve markers, popups, linked directory, habitat search, and **consent-based** "Center Near Me" that rounds coordinates to ~1 km and never stores or transmits private location.

### AI Identification (Honest Integration)
- **Image Upload**: drag-and-drop or file picker, extension allowlist, Pillow verification, dimension & size checks, preview, UUID filename storage.
- **Audio Upload**: WAV/MP3/OGG/M4A/FLAC allowlist, magic-byte header verification, audio playback preview.
- **Real Provider Integrations** in `services/ai_identification.py`:
  - Image: `inaturalist` (iNaturalist Computer Vision), `huggingface` (bird image classifier), `gemini` (Gemini Vision), `openai` (OpenAI Vision).
  - Audio: `custom` (BirdNET-Analyzer compatible REST endpoint) or `huggingface` (audio classification model).
- **Integrity Guarantee**: when no provider/credential is configured, the API returns `503` with `status: provider_unconfigured` and clear setup instructions. **No fabricated species predictions are ever generated.** Uploads are logged in `identification_logs` for the signed-in user.

### Personal Birding Workspace (requires login)
- **Registration / Login / Logout**: Werkzeug salted password hashing (`scrypt` by default), session cookies (`HttpOnly`, `SameSite=Lax`), safe same-origin redirects, profile editing, password change.
- **Dashboard**: total sightings, unique species, this-month count, favourites, individuals counted, 6-month activity chart, habitat breakdown, recent observations, and favourite preview.
- **Sightings Journal**: create/edit/delete observations with species (or unlisted wild species), date (no future dates), time, general location, habitat, count, weather, and notes; card and list views, search/date filters, CSV export with formula-injection protection.
- **Life List**: unique species grouped from sightings with first/last seen dates, total counts, catalog completion progress, and family counts.
- **Favourites**: save/remove species from cards or detail pages via CSRF-protected AJAX, with instant UI feedback.
- **Migration Information & Alerts**: educational spring/summer/autumn/winter flyway cards with 12-month active windows; optional saved seasonal region/habitat preferences clearly labelled as planning reminders, **not** live alerts.
- **Profile**: account details, birdwatching statistics, recent activity, saved reminders, and identification attempt history.

---

## Form Validation & Security

**Frontend**: required fields, length/format limits, date max (today), number ranges, live character counter, password strength meter, custom species field toggling, drag-and-drop file hints, confirmation dialogs on deletes.

**Backend**: `services/security.py` and `app.py` re-validate every input with meaningful error messages. Parameterised SQL throughout. CSRF tokens on every state-changing form and AJAX call. Uploads require allowlisted extensions, file size limits (10 MB default), Pillow `verify()` for images, and magic-byte checks for audio; files are saved under random UUID names and served with `X-Content-Type-Options: nosniff` and restrictive CSP. CSV exports neutralise spreadsheet formula prefixes. Security headers (`X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) are set on every response.

---

## Connecting a Real AI Provider

1. Copy `.env.example` to `.env`.
2. Set `SECRET_KEY` to a long random value.
3. Pick **one** image provider:
   - `AI_IMAGE_PROVIDER=inaturalist` + `INATURALIST_API_TOKEN`
   - `AI_IMAGE_PROVIDER=huggingface` + `HF_API_TOKEN` + `HF_BIRD_IMAGE_MODEL`
   - `AI_IMAGE_PROVIDER=gemini` + `GEMINI_API_KEY`
   - `AI_IMAGE_PROVIDER=openai` + `OPENAI_API_KEY`
4. Pick **one** audio provider:
   - `AI_AUDIO_PROVIDER=custom` + `AUDIO_API_URL` (a BirdNET-Analyzer-compatible endpoint accepting multipart `audio` and returning `{"predictions": [{"common_name", "scientific_name", "confidence"}]}`) and optionally `AUDIO_API_KEY`
   - `AI_AUDIO_PROVIDER=huggingface` + `HF_API_TOKEN` + `HF_BIRD_AUDIO_MODEL`
5. Restart Flask and check the **Live AI Integration Status** banner on `/identify` or the status card on `/about`.

If credentials are missing or a provider is unreachable, the UI reports the honest status and never displays invented results.

---

## Future Enhancements

- Local offline bird classifier (e.g. Timed-flash / BirdNET embedded model) for demonstrations without external API keys.
- Optional scheduled email digest for saved seasonal migration preferences (with explicit opt-in and verified live data source).
- Multi-user public checklists and regional hotspot submissions with moderation.
- Offline-capable field journal via service workers and IndexedDB sync.
- Accessibility audit (WCAG 2.2 AA), i18n/localisation, and automated pytest/Playwright test suite.
- Integration with eBird / GBIF / Xeno-canto reference APIs (subject to their terms and attribution requirements).

---

## Ethics & Attribution

Observe wild birds from a respectful distance, stay on marked trails, avoid playback near nests, and never publish exact coordinates of sensitive nests or roosts. Map tiles © OpenStreetMap contributors. Sample species profiles are educational reference records, not a substitute for regional field guides or official conservation assessments.
