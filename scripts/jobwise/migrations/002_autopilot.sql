-- Autopilot mode: batches of jobs the user approved in one go, and the items in them.
-- Additive only: existing tables and rows are untouched, so older workspaces upgrade
-- in place the next time any command opens the database.

CREATE TABLE IF NOT EXISTS autopilot_batches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    status      TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN
        ('proposed', 'approved', 'done', 'cancelled')),
    created_at  TEXT NOT NULL,
    approved_at TEXT,
    expires_at  TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_autopilot_batches_status ON autopilot_batches (status);

CREATE TABLE IF NOT EXISTS autopilot_items (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id       INTEGER NOT NULL REFERENCES autopilot_batches (id),
    job_id         INTEGER NOT NULL REFERENCES jobs (id),
    resume_id      INTEGER REFERENCES resumes (id),
    apply_url      TEXT NOT NULL,
    apply_host     TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'queued' CHECK (status IN
        ('queued', 'in_progress', 'submitted', 'parked', 'skipped', 'failed')),
    reason         TEXT,
    application_id INTEGER REFERENCES applications (id),
    started_at     TEXT,
    finished_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_autopilot_items_batch ON autopilot_items (batch_id);
