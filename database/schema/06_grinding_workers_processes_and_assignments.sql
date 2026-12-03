CREATE TABLE grinding_worker (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_grinding_worker_name UNIQUE (name),
    CONSTRAINT ck_grinding_worker_name CHECK (length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]')
);

CREATE TABLE grinding_process (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_grinding_process_name UNIQUE (name),
    CONSTRAINT ck_grinding_process_name CHECK (length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]')
);

CREATE TABLE grinding_assignment (
    id BIGSERIAL PRIMARY KEY,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    worker_id BIGINT NOT NULL REFERENCES grinding_worker(id),
    process_id BIGINT NOT NULL REFERENCES grinding_process(id),
    worker_name TEXT NOT NULL,
    process_name TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    CONSTRAINT uq_grinding_assignment_request UNIQUE (request_id),
    CONSTRAINT uq_grinding_assignment_order UNIQUE (id, work_order_id),
    CONSTRAINT ck_grinding_assignment_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT ck_grinding_assignment_names CHECK (length(btrim(worker_name)) BETWEEN 1 AND 100 AND length(btrim(process_name)) BETWEEN 1 AND 100)
);

CREATE INDEX idx_grinding_assignment_order ON grinding_assignment(work_order_id, id);
