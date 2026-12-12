-- Company hiring contacts (leads): companies, their published role addresses, the
-- import runs that found them, and templated outreach batches drafted from them.
-- Additive only: existing tables and rows are untouched, so older workspaces upgrade
-- in place the next time any command opens the database.

-- One row per `leads add` run: what it was given and what happened to each record.
CREATE TABLE IF NOT EXISTS lead_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    source      TEXT,
    input_file  TEXT,
    received    INTEGER NOT NULL DEFAULT 0,
    added       INTEGER NOT NULL DEFAULT 0,
    duplicates  INTEGER NOT NULL DEFAULT 0,
    rejected    INTEGER NOT NULL DEFAULT 0
);

-- A company, keyed by its registrable domain (acme.com for careers.acme.com).
CREATE TABLE IF NOT EXISTS lead_companies (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    domain       TEXT NOT NULL UNIQUE,
    website      TEXT,
    careers_url  TEXT,
    industry     TEXT,
    size         TEXT,
    headquarters TEXT,
    hiring_roles TEXT,
    notes        TEXT,
    run_id       INTEGER REFERENCES lead_runs (id),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

-- A role address the company published (careers@, jobs@, hr@ ...), never a person's.
-- email is stored lower-case; it is unique across every run.
CREATE TABLE IF NOT EXISTS lead_contacts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL REFERENCES lead_companies (id),
    email      TEXT NOT NULL UNIQUE,
    source_url TEXT NOT NULL,
    run_id     INTEGER NOT NULL REFERENCES lead_runs (id),
    status     TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'opted_out', 'bounced')),
    status_at  TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lead_contacts_company_email ON lead_contacts (company_id, email);
CREATE INDEX IF NOT EXISTS idx_lead_contacts_run ON lead_contacts (run_id);

-- A batch of templated messages drafted in one `leads draft` run.
CREATE TABLE IF NOT EXISTS lead_batches (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    local_date TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'drafted' CHECK (status IN ('drafted', 'done')),
    template   TEXT,
    role       TEXT
);

-- One personalised message per contact. Jobwise never sends: `leads sent` records what
-- the user sent themselves.
CREATE TABLE IF NOT EXISTS lead_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id   INTEGER NOT NULL REFERENCES lead_batches (id),
    contact_id INTEGER NOT NULL REFERENCES lead_contacts (id),
    to_email   TEXT NOT NULL,
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'drafted' CHECK (status IN ('drafted', 'sent', 'skipped')),
    reason     TEXT,
    sent_at    TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lead_messages_batch ON lead_messages (batch_id);
CREATE INDEX IF NOT EXISTS idx_lead_messages_contact ON lead_messages (contact_id);
