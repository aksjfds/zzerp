CREATE TABLE workshop_worker (
    id BIGSERIAL PRIMARY KEY,
    workshop_code TEXT NOT NULL REFERENCES production_workshop(code),
    name TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_workshop_worker_name UNIQUE (workshop_code, name),
    CONSTRAINT uq_workshop_worker_place UNIQUE (id, workshop_code),
    CONSTRAINT ck_workshop_worker_name CHECK (length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]')
);

CREATE TABLE workshop_process (
    id BIGSERIAL PRIMARY KEY,
    workshop_code TEXT NOT NULL REFERENCES production_workshop(code),
    name TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_workshop_process_name UNIQUE (workshop_code, name),
    CONSTRAINT uq_workshop_process_place UNIQUE (id, workshop_code),
    CONSTRAINT ck_workshop_process_name CHECK (length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]')
);

CREATE TABLE workshop_assignment (
    id BIGSERIAL PRIMARY KEY,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    workshop_code TEXT NOT NULL REFERENCES production_workshop(code),
    worker_id BIGINT NOT NULL,
    process_id BIGINT NOT NULL,
    qc_receipt_id BIGINT,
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
    CONSTRAINT uq_workshop_assignment_request UNIQUE (request_id),
    CONSTRAINT uq_workshop_assignment_order UNIQUE (id, work_order_id),
    CONSTRAINT fk_workshop_assignment_worker FOREIGN KEY (worker_id, workshop_code) REFERENCES workshop_worker(id, workshop_code),
    CONSTRAINT fk_workshop_assignment_process FOREIGN KEY (process_id, workshop_code) REFERENCES workshop_process(id, workshop_code),
    CONSTRAINT ck_workshop_assignment_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT ck_workshop_assignment_names CHECK (length(btrim(worker_name)) BETWEEN 1 AND 100 AND length(btrim(process_name)) BETWEEN 1 AND 100)
);

CREATE INDEX idx_workshop_assignment_order ON workshop_assignment(work_order_id, id);
CREATE INDEX idx_workshop_assignment_receipt ON workshop_assignment(qc_receipt_id, id) WHERE qc_receipt_id IS NOT NULL;
CREATE INDEX idx_workshop_assignment_worker ON workshop_assignment(worker_id, id);
