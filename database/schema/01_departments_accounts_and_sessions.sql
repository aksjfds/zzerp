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

CREATE TABLE production_operation (
    code TEXT PRIMARY KEY,
    department_code TEXT NOT NULL REFERENCES production_department(code),
    name TEXT NOT NULL,
    CONSTRAINT uq_production_operation_department UNIQUE (code, department_code)
);

CREATE TABLE production_group (
    code TEXT PRIMARY KEY,
    department_code TEXT NOT NULL REFERENCES production_department(code),
    name TEXT NOT NULL,
    CONSTRAINT uq_production_group_department UNIQUE (code, department_code),
    CONSTRAINT uq_production_group_name UNIQUE (department_code, name)
);

CREATE TABLE production_workshop (
    code TEXT PRIMARY KEY,
    department_code TEXT NOT NULL REFERENCES production_department(code),
    group_code TEXT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_production_workshop_department UNIQUE (code, department_code),
    CONSTRAINT uq_production_workshop_department_name UNIQUE (department_code, name),
    CONSTRAINT fk_production_workshop_group FOREIGN KEY (group_code, department_code) REFERENCES production_group(code, department_code),
    CONSTRAINT ck_production_workshop_kind CHECK (kind IN ('workshop', 'area', 'inspection') AND (group_code IS NULL OR kind = 'workshop'))
);

CREATE TABLE production_execution_target (
    code TEXT PRIMARY KEY,
    operation_code TEXT NOT NULL,
    department_code TEXT NOT NULL,
    group_code TEXT,
    workshop_code TEXT,
    inspection_type TEXT,
    CONSTRAINT uq_execution_target_department UNIQUE (code, department_code),
    CONSTRAINT uq_execution_target_operation UNIQUE (code, operation_code),
    CONSTRAINT uq_execution_target_inspection UNIQUE (operation_code, inspection_type),
    CONSTRAINT fk_execution_target_operation FOREIGN KEY (operation_code, department_code) REFERENCES production_operation(code, department_code),
    CONSTRAINT fk_execution_target_group FOREIGN KEY (group_code, department_code) REFERENCES production_group(code, department_code),
    CONSTRAINT fk_execution_target_workshop FOREIGN KEY (workshop_code, department_code) REFERENCES production_workshop(code, department_code),
    CONSTRAINT ck_execution_target_place CHECK (group_code IS NULL OR workshop_code IS NULL),
    CONSTRAINT ck_execution_target_inspection CHECK (
        (operation_code = 'qc') = (inspection_type IS NOT NULL)
        AND (inspection_type IS NULL OR (inspection_type IN ('IQC', 'IPQC', 'FQC', 'OQC', '线检') AND workshop_code IS NOT NULL))
    )
);

CREATE UNIQUE INDEX uq_execution_target_ordinary ON production_execution_target(operation_code) WHERE inspection_type IS NULL;

ALTER TABLE users ADD CONSTRAINT fk_users_department
    FOREIGN KEY (department_code) REFERENCES production_department(code);

ALTER TABLE users ADD CONSTRAINT uq_users_id_department UNIQUE (id, department_code);

CREATE TABLE user_workshop (
    user_id BIGINT NOT NULL,
    workshop_code TEXT NOT NULL,
    department_code TEXT NOT NULL,
    PRIMARY KEY (user_id, workshop_code),
    CONSTRAINT fk_user_workshop_user FOREIGN KEY (user_id, department_code)
        REFERENCES users(id, department_code) ON DELETE CASCADE,
    CONSTRAINT fk_user_workshop_workshop FOREIGN KEY (workshop_code, department_code)
        REFERENCES production_workshop(code, department_code)
);

CREATE INDEX idx_user_workshop_workshop ON user_workshop(workshop_code);

CREATE TABLE user_execution_target (
    user_id BIGINT NOT NULL,
    target_code TEXT NOT NULL,
    department_code TEXT NOT NULL,
    PRIMARY KEY (user_id, target_code),
    CONSTRAINT fk_user_execution_target_user FOREIGN KEY (user_id, department_code)
        REFERENCES users(id, department_code) ON DELETE CASCADE,
    CONSTRAINT fk_user_execution_target_target FOREIGN KEY (target_code, department_code)
        REFERENCES production_execution_target(code, department_code)
);

CREATE INDEX idx_user_execution_target_target ON user_execution_target(target_code);

CREATE INDEX idx_users_department ON users(department_code);

CREATE INDEX idx_user_sessions_idle_expires_at ON user_sessions(idle_expires_at);

CREATE INDEX idx_user_sessions_user ON user_sessions(user_id);
