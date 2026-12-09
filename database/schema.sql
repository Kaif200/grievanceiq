-- GrievanceIQ PostgreSQL schema (the API also creates these tables automatically via SQLAlchemy).
-- No official complaint data is stored here: official data stays in read-only parquet files on the utility's servers.
-- Only operational records (users, sessions, audit trail, officer-entered complaints, officer feedback) live in the database.

CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(64)  NOT NULL UNIQUE,
    password_hash VARCHAR(128) NOT NULL,                       -- bcrypt, cost 12
    role          VARCHAR(16)  NOT NULL CHECK (role IN ('admin','supervisor','officer','analyst')),
    full_name     VARCHAR(128) NOT NULL DEFAULT '',
    active        BOOLEAN      NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS sessions (                          -- server-side session list: tokens can be revoked at logout
    jti        VARCHAR(64) PRIMARY KEY,
    user_id    INTEGER     NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked    BOOLEAN     NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS audit_log (                         -- append-only: who did what, when, from where
    id       SERIAL PRIMARY KEY,
    at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    username VARCHAR(64)  NOT NULL,
    role     VARCHAR(16)  NOT NULL DEFAULT '',
    action   VARCHAR(64)  NOT NULL,
    target   VARCHAR(128) NOT NULL DEFAULT '',
    detail   JSONB        NOT NULL DEFAULT '{}',
    ip       VARCHAR(64)  NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_audit_at ON audit_log(at);
CREATE INDEX IF NOT EXISTS ix_audit_user ON audit_log(username);
CREATE INDEX IF NOT EXISTS ix_audit_action ON audit_log(action);

CREATE TABLE IF NOT EXISTS live_complaints (                   -- officer-entered / demo complaints, never mixed with official data
    id             VARCHAR(16) PRIMARY KEY,
    submitted_at   TIMESTAMP   NOT NULL,
    intake         JSONB       NOT NULL,
    prediction     JSONB       NOT NULL,
    created_by     VARCHAR(64) NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    synthetic_demo BOOLEAN     NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS feedback (                          -- human-in-the-loop corrections; retraining may use status='approved' only
    id             SERIAL PRIMARY KEY,
    complaint_id   VARCHAR(32) NOT NULL,
    kind           VARCHAR(32) NOT NULL CHECK (kind IN ('accept','correct_type','change_office','override_priority','confirm_duplicate','confirm_cluster','record_outcome')),
    payload        JSONB       NOT NULL DEFAULT '{}',
    note           TEXT        NOT NULL DEFAULT '',
    created_by     VARCHAR(64) NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    status         VARCHAR(12) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    reviewed_by    VARCHAR(64) NOT NULL DEFAULT '',
    reviewed_at    TIMESTAMPTZ,
    review_note    TEXT        NOT NULL DEFAULT '',
    model_snapshot JSONB       NOT NULL DEFAULT '{}',          -- what the AI had recommended when the officer acted
    CHECK (reviewed_by <> created_by)                          -- four-eyes rule
);
CREATE INDEX IF NOT EXISTS ix_feedback_complaint ON feedback(complaint_id);
CREATE INDEX IF NOT EXISTS ix_feedback_status ON feedback(status);
