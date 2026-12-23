-- BirdBuddy SQLite Schema
-- Wild birds and birdwatching companion database (not for pet birds).

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    experience_level TEXT NOT NULL DEFAULT 'Beginner'
        CHECK (experience_level IN ('Beginner', 'Intermediate', 'Experienced', 'Ornithologist')),
    preferred_region TEXT DEFAULT '',
    bio TEXT DEFAULT '',
    is_sample INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS birds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    common_name TEXT NOT NULL,
    scientific_name TEXT NOT NULL,
    bird_family TEXT NOT NULL,
    bird_order TEXT NOT NULL,
    habitat TEXT NOT NULL,
    secondary_habitats TEXT DEFAULT '',
    size_category TEXT NOT NULL CHECK (size_category IN ('Small', 'Medium', 'Large')),
    length_cm TEXT NOT NULL,
    wingspan_cm TEXT NOT NULL,
    weight_g TEXT NOT NULL,
    diet TEXT NOT NULL,
    conservation_status TEXT NOT NULL
        CHECK (conservation_status IN (
            'Least Concern',
            'Near Threatened',
            'Vulnerable',
            'Endangered',
            'Critically Endangered'
        )),
    status_code TEXT NOT NULL CHECK (status_code IN ('LC', 'NT', 'VU', 'EN', 'CR')),
    migratory_status TEXT NOT NULL
        CHECK (migratory_status IN ('Resident', 'Partial Migrant', 'Migratory')),
    lifespan TEXT DEFAULT '',
    call_description TEXT DEFAULT '',
    description TEXT NOT NULL,
    field_marks TEXT NOT NULL,
    behavior TEXT NOT NULL,
    interesting_facts TEXT NOT NULL,
    image_path TEXT NOT NULL,
    image_credit TEXT NOT NULL DEFAULT 'Original AI-generated illustration for BirdBuddy (copyright-safe)',
    region_range TEXT NOT NULL DEFAULT '',
    peak_months TEXT NOT NULL DEFAULT '',
    is_featured INTEGER NOT NULL DEFAULT 0,
    is_sample INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS hotspots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    region TEXT NOT NULL,
    country TEXT NOT NULL,
    habitat_type TEXT NOT NULL,
    approx_latitude REAL NOT NULL,
    approx_longitude REAL NOT NULL,
    best_seasons TEXT NOT NULL,
    notable_species TEXT NOT NULL,
    description TEXT NOT NULL,
    visitor_tips TEXT NOT NULL,
    difficulty TEXT NOT NULL DEFAULT 'Easy'
        CHECK (difficulty IN ('Easy', 'Moderate', 'Challenging')),
    is_sample INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sightings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    bird_id INTEGER,
    custom_species_name TEXT DEFAULT '',
    hotspot_id INTEGER,
    observed_date TEXT NOT NULL,
    observed_time TEXT DEFAULT '',
    general_location TEXT NOT NULL,
    habitat_observed TEXT DEFAULT '',
    individual_count INTEGER NOT NULL DEFAULT 1 CHECK (individual_count >= 1 AND individual_count <= 10000),
    weather_conditions TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (bird_id) REFERENCES birds (id) ON DELETE SET NULL,
    FOREIGN KEY (hotspot_id) REFERENCES hotspots (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS favourites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    bird_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, bird_id),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY (bird_id) REFERENCES birds (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS migration_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bird_id INTEGER NOT NULL,
    season TEXT NOT NULL CHECK (season IN ('Spring', 'Summer', 'Autumn', 'Winter')),
    movement_type TEXT NOT NULL,
    flyway TEXT NOT NULL,
    region_summary TEXT NOT NULL,
    peak_months TEXT NOT NULL,
    active_month_nums TEXT NOT NULL,
    guidance_notes TEXT NOT NULL,
    is_sample INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (bird_id) REFERENCES birds (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS migration_alert_preferences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    region TEXT NOT NULL,
    season TEXT NOT NULL CHECK (season IN ('All Seasons', 'Spring', 'Summer', 'Autumn', 'Winter')),
    habitat_focus TEXT DEFAULT 'All Habitats',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, region, season),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS identification_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    media_type TEXT NOT NULL CHECK (media_type IN ('image', 'audio')),
    original_filename TEXT NOT NULL,
    stored_filename TEXT DEFAULT '',
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    mime_type TEXT DEFAULT '',
    provider TEXT NOT NULL DEFAULT 'none',
    status TEXT NOT NULL CHECK (status IN ('completed', 'provider_unconfigured', 'error')),
    summary_message TEXT NOT NULL,
    raw_metadata TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL
);

-- Indexes for fast searching and filtering
CREATE INDEX IF NOT EXISTS idx_birds_common_name ON birds (common_name);
CREATE INDEX IF NOT EXISTS idx_birds_scientific_name ON birds (scientific_name);
CREATE INDEX IF NOT EXISTS idx_birds_habitat ON birds (habitat);
CREATE INDEX IF NOT EXISTS idx_birds_family ON birds (bird_family);
CREATE INDEX IF NOT EXISTS idx_birds_status ON birds (conservation_status);
CREATE INDEX IF NOT EXISTS idx_sightings_user_date ON sightings (user_id, observed_date DESC);
CREATE INDEX IF NOT EXISTS idx_sightings_bird ON sightings (bird_id);
CREATE INDEX IF NOT EXISTS idx_favourites_user ON favourites (user_id);
CREATE INDEX IF NOT EXISTS idx_migration_season ON migration_patterns (season);
CREATE INDEX IF NOT EXISTS idx_ident_logs_user ON identification_logs (user_id, created_at DESC);
