-- Canonical schema v1. Date intervals use [effective_from, effective_to).
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS exchange_rates (
    id TEXT PRIMARY KEY, base_currency TEXT NOT NULL, quote_currency TEXT NOT NULL,
    effective_date TEXT NOT NULL, rate REAL NOT NULL CHECK (rate > 0),
    definition_version TEXT NOT NULL,
    CHECK (base_currency != quote_currency)
);

-- Reviewed recruitment assumptions; revisions preserve the original knowledge date.
CREATE TABLE IF NOT EXISTS recruitment_inputs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('manager_requirements','candidate','club_constraints')),
    subject_id TEXT NOT NULL, effective_from TEXT NOT NULL, effective_to TEXT,
    definition_version TEXT NOT NULL, details_json TEXT NOT NULL,
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

-- Pre-forecast observations are revisioned through the canonical store.
CREATE TABLE IF NOT EXISTS condition_observations (
    id TEXT PRIMARY KEY, fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    club_id TEXT REFERENCES clubs(id),
    category TEXT NOT NULL CHECK (category IN ('travel','weather','pitch')),
    valid_from TEXT NOT NULL, valid_until TEXT NOT NULL,
    reliability TEXT NOT NULL CHECK (reliability IN ('reviewed','unverified')),
    metrics_json TEXT NOT NULL, definition_version TEXT NOT NULL,
    CHECK (valid_until > valid_from)
);

-- Additive personnel extension; compatible with existing schema-v1 databases.
CREATE TABLE IF NOT EXISTS profile_inputs (
    id TEXT PRIMARY KEY, subject_kind TEXT NOT NULL CHECK (subject_kind IN ('player','club')),
    subject_id TEXT NOT NULL, club_id TEXT NOT NULL REFERENCES clubs(id),
    fixture_id TEXT REFERENCES fixtures(id), competition_id TEXT NOT NULL REFERENCES competitions(id),
    effective_date TEXT NOT NULL, position TEXT, minutes REAL NOT NULL CHECK (minutes > 0),
    metrics_json TEXT NOT NULL, definition_version TEXT NOT NULL,
    opposition_strength REAL CHECK (opposition_strength > 0),
    FOREIGN KEY (subject_kind, subject_id) REFERENCES entity_keys(entity_kind, entity_id)
);
CREATE TABLE IF NOT EXISTS personnel_coverage (
    id TEXT PRIMARY KEY, competition_id TEXT NOT NULL REFERENCES competitions(id),
    club_id TEXT REFERENCES clubs(id), data_type TEXT NOT NULL,
    effective_from TEXT NOT NULL, effective_to TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('available','partial','unavailable')),
    complete INTEGER NOT NULL CHECK (complete IN (0,1)), fields_json TEXT NOT NULL,
    CHECK (effective_to > effective_from), CHECK (complete = 0 OR status = 'available')
);
CREATE TABLE IF NOT EXISTS lineups (
    id TEXT PRIMARY KEY, fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    club_id TEXT NOT NULL REFERENCES clubs(id), effective_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('likely','confirmed')),
    formation TEXT, player_ids_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS availability (
    id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id),
    club_id TEXT NOT NULL REFERENCES clubs(id),
    reason TEXT NOT NULL CHECK (reason IN ('injury','suspension','available')),
    effective_from TEXT NOT NULL, effective_to TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE TABLE IF NOT EXISTS style_profiles (
    id TEXT PRIMARY KEY, subject_kind TEXT NOT NULL CHECK (subject_kind IN ('player','club','manager')),
    subject_id TEXT NOT NULL, effective_date TEXT NOT NULL, data_cutoff TEXT NOT NULL,
    methodology_version TEXT NOT NULL, profile_json TEXT NOT NULL,
    FOREIGN KEY (subject_kind, subject_id) REFERENCES entity_keys(entity_kind, entity_id)
);

CREATE TABLE IF NOT EXISTS entity_keys (
    entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL,
    PRIMARY KEY (entity_kind, entity_id)
);
CREATE TABLE IF NOT EXISTS competitions (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL,
    division INTEGER CHECK (division IS NULL OR division > 0),
    competition_type TEXT NOT NULL CHECK (competition_type IN ('league','domestic_cup','continental','friendly')),
    season_format TEXT NOT NULL CHECK (season_format IN ('autumn_spring','calendar_year')),
    historical_names_json TEXT NOT NULL DEFAULT '[]',
    promotion_to_json TEXT NOT NULL DEFAULT '[]', relegation_to_json TEXT NOT NULL DEFAULT '[]',
    CHECK ((competition_type = 'league' AND division IS NOT NULL) OR
           (competition_type != 'league' AND division IS NULL))
);
CREATE TABLE IF NOT EXISTS seasons (
    id TEXT PRIMARY KEY, competition_id TEXT NOT NULL REFERENCES competitions(id),
    label TEXT NOT NULL, start_year INTEGER NOT NULL CHECK (start_year > 0),
    effective_from TEXT, effective_to TEXT,
    boundary_precision TEXT NOT NULL DEFAULT 'unknown' CHECK (boundary_precision IN ('unknown','observed','exact')),
    UNIQUE (competition_id, start_year),
    CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from)
);
CREATE TABLE IF NOT EXISTS clubs (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL,
    founded_on TEXT, dissolved_on TEXT
);
CREATE TABLE IF NOT EXISTS players (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, birth_date TEXT,
    nationality TEXT, position TEXT
);
CREATE TABLE IF NOT EXISTS managers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, birth_date TEXT, nationality TEXT
);
CREATE TABLE IF NOT EXISTS venues (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT, city TEXT, timezone TEXT
);
CREATE TABLE IF NOT EXISTS fixtures (
    id TEXT PRIMARY KEY, competition_id TEXT NOT NULL REFERENCES competitions(id),
    season_id TEXT NOT NULL REFERENCES seasons(id),
    home_club_id TEXT NOT NULL REFERENCES clubs(id), away_club_id TEXT NOT NULL REFERENCES clubs(id),
    venue_id TEXT REFERENCES venues(id), round TEXT,
    neutral_site INTEGER CHECK (neutral_site IS NULL OR neutral_site IN (0,1)),
    status TEXT NOT NULL CHECK (status IN ('scheduled','postponed','in_progress','completed','cancelled','abandoned')),
    scheduled_date TEXT, scheduled_time TEXT, scheduled_utc TEXT,
    actual_date TEXT, actual_time TEXT, actual_utc TEXT,
    source_timezone TEXT, venue_timezone TEXT,
    scheduled_precision TEXT NOT NULL DEFAULT 'unknown', actual_precision TEXT NOT NULL DEFAULT 'unknown',
    scheduled_fold INTEGER CHECK (scheduled_fold IS NULL OR scheduled_fold IN (0,1)),
    actual_fold INTEGER CHECK (actual_fold IS NULL OR actual_fold IN (0,1)),
    tzdata_version TEXT,
    CHECK (home_club_id != away_club_id),
    CHECK (scheduled_time IS NULL OR scheduled_date IS NOT NULL),
    CHECK (actual_time IS NULL OR actual_date IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS results (
    id TEXT PRIMARY KEY, fixture_id TEXT NOT NULL UNIQUE REFERENCES fixtures(id),
    result_status TEXT NOT NULL DEFAULT 'played' CHECK (result_status IN ('played','awarded')),
    regular_home_goals INTEGER NOT NULL CHECK (regular_home_goals >= 0),
    regular_away_goals INTEGER NOT NULL CHECK (regular_away_goals >= 0),
    halftime_home_goals INTEGER CHECK (halftime_home_goals >= 0 AND halftime_home_goals <= regular_home_goals),
    halftime_away_goals INTEGER CHECK (halftime_away_goals >= 0 AND halftime_away_goals <= regular_away_goals),
    extra_home_goals INTEGER CHECK (extra_home_goals >= 0), extra_away_goals INTEGER CHECK (extra_away_goals >= 0),
    penalty_home_goals INTEGER CHECK (penalty_home_goals >= 0), penalty_away_goals INTEGER CHECK (penalty_away_goals >= 0),
    CHECK ((halftime_home_goals IS NULL) = (halftime_away_goals IS NULL)),
    CHECK ((extra_home_goals IS NULL) = (extra_away_goals IS NULL)),
    CHECK ((penalty_home_goals IS NULL) = (penalty_away_goals IS NULL))
);
CREATE TABLE IF NOT EXISTS match_statistics (
    id TEXT PRIMARY KEY, fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    club_id TEXT REFERENCES clubs(id), player_id TEXT REFERENCES players(id),
    metric TEXT NOT NULL, value REAL, unit TEXT, period TEXT NOT NULL,
    definition_version TEXT NOT NULL, sample_size INTEGER CHECK (sample_size >= 0)
);
CREATE TABLE IF NOT EXISTS club_memberships (
    id TEXT PRIMARY KEY, club_id TEXT NOT NULL REFERENCES clubs(id),
    competition_id TEXT NOT NULL REFERENCES competitions(id), season_id TEXT NOT NULL REFERENCES seasons(id),
    effective_from TEXT NOT NULL, effective_to TEXT,
    boundary_precision TEXT NOT NULL CHECK (boundary_precision IN ('observed','exact')),
    basis TEXT NOT NULL, CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE TABLE IF NOT EXISTS squad_memberships (
    id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id), club_id TEXT NOT NULL REFERENCES clubs(id),
    parent_club_id TEXT REFERENCES clubs(id),
    kind TEXT NOT NULL CHECK (kind IN ('registration','loan_in','loan_out')),
    first_team INTEGER CHECK (first_team IS NULL OR first_team IN (0,1)),
    effective_from TEXT NOT NULL, effective_to TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from),
    CHECK (parent_club_id IS NULL OR parent_club_id != club_id)
);
CREATE TABLE IF NOT EXISTS manager_tenures (
    id TEXT PRIMARY KEY, manager_id TEXT NOT NULL REFERENCES managers(id), club_id TEXT NOT NULL REFERENCES clubs(id),
    role TEXT NOT NULL DEFAULT 'manager', effective_from TEXT NOT NULL, effective_to TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE TABLE IF NOT EXISTS contracts (
    id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id), club_id TEXT NOT NULL REFERENCES clubs(id),
    effective_from TEXT NOT NULL, effective_to TEXT,
    wage_amount REAL CHECK (wage_amount >= 0), currency TEXT, wage_period TEXT,
    CHECK (effective_to IS NULL OR effective_to > effective_from),
    CHECK (wage_amount IS NULL OR (currency IS NOT NULL AND wage_period IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS transfers (
    id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id),
    from_club_id TEXT REFERENCES clubs(id), to_club_id TEXT REFERENCES clubs(id),
    effective_date TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('reported','completed','cancelled')),
    move_type TEXT NOT NULL CHECK (move_type IN ('permanent','loan','loan_return','release')),
    fee_amount REAL CHECK (fee_amount >= 0), currency TEXT,
    CHECK (from_club_id IS NULL OR to_club_id IS NULL OR from_club_id != to_club_id),
    CHECK (fee_amount IS NULL OR currency IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS ratings (
    id TEXT PRIMARY KEY, subject_kind TEXT NOT NULL CHECK (subject_kind IN ('player','club','manager')),
    subject_id TEXT NOT NULL, effective_date TEXT NOT NULL, value REAL CHECK (value >= 0 AND value <= 100),
    confidence REAL CHECK (confidence >= 0 AND confidence <= 1), methodology_version TEXT NOT NULL,
    data_cutoff TEXT, components_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (subject_kind, subject_id) REFERENCES entity_keys(entity_kind, entity_id)
);
CREATE TABLE IF NOT EXISTS valuations (
    id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id), effective_date TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('published','estimated_market','expected_fee')),
    status TEXT NOT NULL CHECK (status IN ('available','unavailable')),
    low_amount REAL CHECK (low_amount >= 0), high_amount REAL CHECK (high_amount >= low_amount), currency TEXT,
    confidence REAL CHECK (confidence >= 0 AND confidence <= 1), methodology_version TEXT,
    exchange_rate_date TEXT, drivers_json TEXT NOT NULL DEFAULT '{}',
    CHECK ((status = 'unavailable' AND low_amount IS NULL AND high_amount IS NULL) OR
           (status = 'available' AND low_amount IS NOT NULL AND high_amount IS NOT NULL AND currency IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS predictions (
    id TEXT PRIMARY KEY, fixture_id TEXT NOT NULL REFERENCES fixtures(id), forecast_at TEXT NOT NULL,
    data_cutoff TEXT NOT NULL, model_version TEXT NOT NULL, feature_version TEXT NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('regular_time','qualification')),
    home_probability REAL NOT NULL CHECK (home_probability BETWEEN 0 AND 1),
    draw_probability REAL NOT NULL CHECK (draw_probability BETWEEN 0 AND 1),
    away_probability REAL NOT NULL CHECK (away_probability BETWEEN 0 AND 1),
    expected_home_goals REAL CHECK (expected_home_goals >= 0), expected_away_goals REAL CHECK (expected_away_goals >= 0),
    confidence REAL CHECK (confidence BETWEEN 0 AND 1), explanation_json TEXT NOT NULL DEFAULT '{}',
    CHECK (abs(home_probability + draw_probability + away_probability - 1) < 0.000001),
    CHECK (data_cutoff <= forecast_at)
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, fixture_id TEXT REFERENCES fixtures(id), player_id TEXT REFERENCES players(id),
    club_id TEXT REFERENCES clubs(id), event_type TEXT NOT NULL,
    occurred_at TEXT, occurred_date TEXT, timestamp_precision TEXT NOT NULL,
    match_minute REAL CHECK (match_minute >= 0), details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TRIGGER IF NOT EXISTS predictions_immutable_update
BEFORE UPDATE ON predictions BEGIN
    SELECT RAISE(ABORT, 'Original forecasts are immutable; issue a new forecast');
END;
CREATE TRIGGER IF NOT EXISTS predictions_immutable_delete
BEFORE DELETE ON predictions BEGIN
    SELECT RAISE(ABORT, 'Original forecasts cannot be deleted');
END;
CREATE TRIGGER IF NOT EXISTS forecast_events_immutable_update
BEFORE UPDATE ON events WHEN OLD.event_type LIKE 'forecast_%' BEGIN
    SELECT RAISE(ABORT, 'Forecast lifecycle events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS forecast_events_immutable_delete
BEFORE DELETE ON events WHEN OLD.event_type LIKE 'forecast_%' BEGIN
    SELECT RAISE(ABORT, 'Forecast lifecycle events cannot be deleted');
END;
CREATE TABLE IF NOT EXISTS fixture_schedule_changes (
    id TEXT PRIMARY KEY, fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    old_date TEXT, old_time TEXT, old_utc TEXT, old_timezone TEXT, old_precision TEXT,
    new_date TEXT, new_time TEXT, new_utc TEXT, new_timezone TEXT, new_precision TEXT,
    old_status TEXT NOT NULL, new_status TEXT NOT NULL, reason TEXT NOT NULL, occurred_at TEXT
);
CREATE TABLE IF NOT EXISTS aliases (
    id TEXT PRIMARY KEY, entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL, scope TEXT NOT NULL,
    name TEXT NOT NULL, normalized_name TEXT NOT NULL, effective_from TEXT, effective_to TEXT,
    FOREIGN KEY (entity_kind, entity_id) REFERENCES entity_keys(entity_kind, entity_id),
    CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from)
);
CREATE INDEX IF NOT EXISTS alias_lookup ON aliases(entity_kind, scope, normalized_name);
CREATE TABLE IF NOT EXISTS provider_mappings (
    id TEXT PRIMARY KEY, provider TEXT NOT NULL, entity_kind TEXT NOT NULL, provider_id TEXT NOT NULL,
    entity_id TEXT NOT NULL, identifier_kind TEXT NOT NULL CHECK (identifier_kind IN ('native','source_name','derived_source_key')),
    UNIQUE (provider, entity_kind, provider_id),
    FOREIGN KEY (entity_kind, entity_id) REFERENCES entity_keys(entity_kind, entity_id)
);
CREATE TABLE IF NOT EXISTS revisions (
    entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL, version INTEGER NOT NULL CHECK (version > 0),
    schema_version INTEGER NOT NULL, content_hash TEXT NOT NULL, payload_json TEXT NOT NULL,
    event_at TEXT, first_known_at TEXT, observed_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    PRIMARY KEY (entity_kind, entity_id, version),
    FOREIGN KEY (entity_kind, entity_id) REFERENCES entity_keys(entity_kind, entity_id)
);
CREATE TABLE IF NOT EXISTS observations (
    id TEXT PRIMARY KEY, entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL, version INTEGER NOT NULL,
    observed_at TEXT NOT NULL, recorded_at TEXT NOT NULL, first_known_at TEXT, provenance_json TEXT NOT NULL,
    FOREIGN KEY (entity_kind, entity_id, version) REFERENCES revisions(entity_kind, entity_id, version)
);
CREATE TRIGGER IF NOT EXISTS revisions_no_update BEFORE UPDATE ON revisions
BEGIN SELECT RAISE(ABORT, 'Revision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS recruitment_events_no_update BEFORE UPDATE ON events
WHEN OLD.event_type IN ('recruitment_recommendation','recruitment_fit')
BEGIN SELECT RAISE(ABORT, 'Recruitment snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS recruitment_events_no_delete BEFORE DELETE ON events
WHEN OLD.event_type IN ('recruitment_recommendation','recruitment_fit')
BEGIN SELECT RAISE(ABORT, 'Recruitment snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS fit_events_no_update BEFORE UPDATE ON events
WHEN OLD.event_type = 'recruitment_fit'
BEGIN SELECT RAISE(ABORT, 'Fit snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS fit_events_no_delete BEFORE DELETE ON events
WHEN OLD.event_type = 'recruitment_fit'
BEGIN SELECT RAISE(ABORT, 'Fit snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS revisions_no_delete BEFORE DELETE ON revisions
BEGIN SELECT RAISE(ABORT, 'Revision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_update BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT, 'Observation history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS observations_no_delete BEFORE DELETE ON observations
BEGIN SELECT RAISE(ABORT, 'Observation history is append-only'); END;
