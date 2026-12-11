-- JobPilot initial schema (architecture.md section 8).
-- All timestamps are ISO-8601 UTC text. Rows are never hard-deleted, except by delete-all.
-- Later changes go in new numbered files (002_*.sql, ...); never edit an applied migration.

CREATE TABLE IF NOT EXISTS schema_meta (
    version    INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS candidate_facts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    key        TEXT NOT NULL UNIQUE,
    value_json TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance IN
        ('user_confirmed', 'resume_extracted', 'source_verified', 'ai_inferred', 'unknown')),
    source     TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT NOT NULL DEFAULT 'manual',
    source_job_id TEXT,
    url           TEXT,
    company       TEXT,
    title         TEXT,
    location      TEXT,
    remote        INTEGER CHECK (remote IN (0, 1) OR remote IS NULL),
    exp_min       REAL,
    exp_max       REAL,
    salary_text   TEXT,
    salary_min    REAL,
    salary_max    REAL,
    currency      TEXT,
    posted_text   TEXT,
    posted_at     TEXT,
    jd_text       TEXT,
    jd_hash       TEXT,
    dedup_key     TEXT,
    status        TEXT NOT NULL DEFAULT 'new' CHECK (status IN
        ('new', 'shortlisted', 'skipped', 'applied', 'closed')),
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_dedup_key ON jobs (dedup_key);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs (status);

CREATE TABLE IF NOT EXISTS resumes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    label      TEXT,
    kind       TEXT NOT NULL DEFAULT 'original' CHECK (kind IN ('original', 'tailored')),
    path       TEXT NOT NULL,
    sha256     TEXT,
    parent_id  INTEGER REFERENCES resumes (id),
    job_id     INTEGER REFERENCES jobs (id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assessments (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id            INTEGER NOT NULL REFERENCES jobs (id),
    fit_score         REAL CHECK (fit_score IS NULL OR (fit_score >= 0 AND fit_score <= 100)),
    fit_band          REAL CHECK (fit_band IS NULL OR (fit_band >= 1 AND fit_band <= 5)),
    confidence        REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    matched_json      TEXT,
    missing_json      TEXT,
    evidence_json     TEXT,
    scam_risk         TEXT CHECK (scam_risk IN ('low', 'medium', 'high') OR scam_risk IS NULL),
    scam_reasons_json TEXT,
    assessed_by       TEXT,
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assessments_job ON assessments (job_id);

CREATE TABLE IF NOT EXISTS applications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          INTEGER REFERENCES jobs (id),
    date_applied    TEXT,
    channel         TEXT,
    status          TEXT NOT NULL DEFAULT 'to_apply' CHECK (status IN
        ('to_apply', 'applied', 'viewed', 'shortlisted', 'interview', 'offer', 'rejected', 'withdrawn')),
    resume_id       INTEGER REFERENCES resumes (id),
    follow_up_date  TEXT,
    notes           TEXT,
    override_reason TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_applications_job ON applications (job_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications (status);

CREATE TABLE IF NOT EXISTS contacts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    company     TEXT,
    role        TEXT,
    channel     TEXT,
    profile_url TEXT,
    notes       TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outreach (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER REFERENCES contacts (id),
    job_id     INTEGER REFERENCES jobs (id),
    kind       TEXT,
    message    TEXT,
    channel    TEXT,
    status     TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'sent', 'replied', 'no_reply')),
    sent_at    TEXT,
    response   TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS interviews (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER REFERENCES applications (id),
    stage          TEXT,
    scheduled_at   TEXT,
    questions_json TEXT,
    notes          TEXT,
    feedback       TEXT,
    outcome        TEXT,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER REFERENCES applications (id),
    company        TEXT,
    fixed          REAL,
    variable       REAL,
    joining_bonus  REAL,
    esops_text     TEXT,
    currency       TEXT,
    location       TEXT,
    notice_buyout  REAL,
    notes          TEXT,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    actor        TEXT NOT NULL,
    action       TEXT NOT NULL,
    target       TEXT,
    approval     TEXT NOT NULL DEFAULT 'n/a' CHECK (approval IN ('user', 'none', 'n/a')),
    result       TEXT,
    details_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_events_ts ON audit_events (ts);
