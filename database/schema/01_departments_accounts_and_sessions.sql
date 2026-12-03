-- 表结构

CREATE TABLE users (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL,
    display_name TEXT NOT NULL,
    password_hash TEXT,
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    role TEXT NOT NULL,
    department_code TEXT,
    position TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ,
    revision INTEGER NOT NULL DEFAULT 1,
    permissions TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT ck_users_production_department CHECK ((role = 'production') = (department_code IS NOT NULL)),
    CONSTRAINT ck_users_role CHECK (role IN ('production', 'engineer', 'business', 'planner', 'system_admin')),
    CONSTRAINT ck_users_position CHECK ((role = 'system_admin') = is_system AND ((is_system AND position = 'administrator') OR (NOT is_system AND position IN ('supervisor', 'clerk')))),
    CONSTRAINT ck_users_status CHECK ((deleted_at IS NULL OR NOT enabled) AND (NOT is_system OR enabled)),
    CONSTRAINT ck_users_operating_department CHECK (department_code IS NULL OR department_code NOT IN ('purchase', 'finished') OR NOT enabled),
    CONSTRAINT ck_users_revision CHECK (revision >= 1)
);

CREATE UNIQUE INDEX uq_users_active_supervisor ON users ((COALESCE(department_code, role)))
WHERE enabled AND position = 'supervisor';

CREATE UNIQUE INDEX uq_users_system_admin ON users(role) WHERE is_system;

CREATE TABLE user_sessions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    csrf_token TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    idle_expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_sessions_token_hash UNIQUE (token_hash),
    CONSTRAINT ck_user_sessions_idle_expiry CHECK (idle_expires_at <= expires_at)
);

CREATE TABLE production_department (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    CONSTRAINT uq_production_department_name UNIQUE (name)
);

ALTER TABLE users ADD CONSTRAINT fk_users_department
    FOREIGN KEY (department_code) REFERENCES production_department(code);

CREATE INDEX idx_users_department ON users(department_code);

CREATE INDEX idx_user_sessions_idle_expires_at ON user_sessions(idle_expires_at);

CREATE INDEX idx_user_sessions_user ON user_sessions(user_id);
