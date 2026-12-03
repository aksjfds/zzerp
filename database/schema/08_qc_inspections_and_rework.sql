CREATE TABLE qc_worker (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL CONSTRAINT uq_qc_worker_name UNIQUE CONSTRAINT ck_qc_worker_name CHECK (length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]'),
    enabled BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE qc_receipt (
    id BIGSERIAL PRIMARY KEY,
    handoff_id BIGINT NOT NULL REFERENCES department_handoff_ticket(id),
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    quantity BIGINT NOT NULL CONSTRAINT ck_qc_receipt_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    request_id UUID NOT NULL CONSTRAINT uq_qc_receipt_request UNIQUE,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT
);

ALTER TABLE qc_receipt ADD CONSTRAINT uq_qc_receipt_order UNIQUE (id, work_order_id);

CREATE INDEX idx_qc_receipt_order ON qc_receipt(work_order_id, id);

CREATE INDEX idx_qc_receipt_parent ON qc_receipt(handoff_id, id);

CREATE TABLE qc_assignment (
    id BIGSERIAL PRIMARY KEY,
    receipt_id BIGINT NOT NULL,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    worker_id BIGINT NOT NULL REFERENCES qc_worker(id),
    worker_name TEXT NOT NULL,
    quantity BIGINT NOT NULL CONSTRAINT ck_qc_assignment_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    request_id UUID NOT NULL CONSTRAINT uq_qc_assignment_request UNIQUE,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT
);

ALTER TABLE qc_assignment ADD CONSTRAINT uq_qc_assignment_order UNIQUE (id, work_order_id);

ALTER TABLE qc_assignment ADD CONSTRAINT fk_qc_assignment_receipt_order FOREIGN KEY (receipt_id, work_order_id) REFERENCES qc_receipt(id, work_order_id);

CREATE INDEX idx_qc_assignment_order ON qc_assignment(work_order_id, id);

CREATE INDEX idx_qc_assignment_parent ON qc_assignment(receipt_id, id);

CREATE UNIQUE INDEX uq_qc_receipt_source ON qc_receipt(handoff_id) WHERE revoked_at IS NULL;

CREATE TABLE qc_inspection (
    assignment_id BIGINT NOT NULL,
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    repair_kind TEXT,
    repair_worker_name TEXT NOT NULL DEFAULT '',
    id BIGSERIAL PRIMARY KEY,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    source_ticket_id BIGINT REFERENCES department_handoff_ticket(id),
    source_return_id BIGINT,
    source_pick_id BIGINT,
    good_quantity BIGINT NOT NULL,
    scrap_quantity BIGINT NOT NULL,
    lost_quantity BIGINT NOT NULL DEFAULT 0,
    rework_quantity BIGINT NOT NULL,
    repair_department_code TEXT REFERENCES production_department(code),
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    note TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_qc_repair_kind CHECK ((rework_quantity = 0 AND repair_kind IS NULL AND repair_worker_name = '') OR (rework_quantity > 0 AND repair_kind IS NOT NULL AND repair_kind IN ('original', 'cross') AND (repair_kind = 'original' OR repair_worker_name = ''))),
    CONSTRAINT uq_qc_inspection_request UNIQUE (request_id),
    CONSTRAINT ck_qc_inspection_note CHECK ((scrap_quantity = 0 AND rework_quantity = 0 AND lost_quantity = 0) OR note ~ '[^[:space:]]'),
    CONSTRAINT ck_qc_inspection_source CHECK ((CASE WHEN source_ticket_id IS NULL THEN 0 ELSE 1 END + CASE WHEN source_return_id IS NULL THEN 0 ELSE 1 END + CASE WHEN source_pick_id IS NULL THEN 0 ELSE 1 END) = 1),
    CONSTRAINT ck_qc_inspection_quantities CHECK (good_quantity >= 0 AND scrap_quantity >= 0 AND rework_quantity >= 0 AND lost_quantity >= 0 AND good_quantity + scrap_quantity + rework_quantity + lost_quantity BETWEEN 1 AND 9007199254740991),
    CONSTRAINT ck_qc_repair_department CHECK (repair_department_code IS NULL OR repair_department_code <> 'qc'),
    CONSTRAINT ck_qc_inspection_repair CHECK ((rework_quantity > 0) = (repair_department_code IS NOT NULL))
);

ALTER TABLE qc_inspection ADD CONSTRAINT fk_qc_inspection_assignment_order FOREIGN KEY (assignment_id, work_order_id) REFERENCES qc_assignment(id, work_order_id);

CREATE INDEX idx_qc_inspection_source_ticket_id ON qc_inspection(source_ticket_id, id) WHERE revoked_at IS NULL AND source_ticket_id IS NOT NULL;

CREATE INDEX idx_qc_inspection_source_return_id ON qc_inspection(source_return_id, id) WHERE revoked_at IS NULL AND source_return_id IS NOT NULL;

CREATE INDEX idx_qc_inspection_source_pick_id ON qc_inspection(source_pick_id, id) WHERE revoked_at IS NULL AND source_pick_id IS NOT NULL;

CREATE INDEX idx_qc_inspection_order ON qc_inspection(work_order_id, id);

CREATE INDEX idx_qc_inspection_repair ON qc_inspection(repair_department_code, id);

CREATE UNIQUE INDEX uq_qc_inspection_assignment ON qc_inspection(assignment_id) WHERE revoked_at IS NULL;

CREATE TABLE qc_repair_case (
    id BIGSERIAL PRIMARY KEY,
    inspection_id BIGINT NOT NULL REFERENCES qc_inspection(id),
    CONSTRAINT uq_qc_rework_inspection UNIQUE (inspection_id)
);

CREATE TABLE qc_rework_event (
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    id BIGSERIAL PRIMARY KEY,
    ticket_id BIGINT NOT NULL REFERENCES qc_repair_case(id),
    action TEXT NOT NULL,
    worker_id BIGINT REFERENCES grinding_worker(id),
    worker_name TEXT NOT NULL DEFAULT '',
    quantity BIGINT NOT NULL,
    repaired_quantity BIGINT NOT NULL,
    unrepaired_quantity BIGINT NOT NULL,
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    note TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_rework_worker_ref CHECK ((worker_id IS NULL AND worker_name = '') OR (action = 'return' AND worker_id IS NOT NULL AND worker_name <> '')),
    CONSTRAINT ck_rework_worker CHECK (length(worker_name) <= 100 AND (action = 'return' OR worker_name = '')),
    CONSTRAINT uq_qc_rework_event_request UNIQUE (request_id),
    CONSTRAINT ck_qc_rework_event_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT ck_qc_rework_event_result CHECK (repaired_quantity >= 0 AND unrepaired_quantity >= 0 AND ((action = 'receive' AND repaired_quantity = 0 AND unrepaired_quantity = 0) OR (action = 'return' AND repaired_quantity + unrepaired_quantity = quantity))),
    CONSTRAINT ck_qc_rework_event_action CHECK (action IN ('receive', 'return'))
);

CREATE INDEX idx_rework_worker ON qc_rework_event(worker_id, id) WHERE action = 'return' AND worker_id IS NOT NULL AND revoked_at IS NULL;

CREATE UNIQUE INDEX uq_qc_rework_event_action ON qc_rework_event(ticket_id, action) WHERE revoked_at IS NULL;

ALTER TABLE qc_inspection ADD CONSTRAINT fk_qc_inspection_return FOREIGN KEY (source_return_id) REFERENCES qc_rework_event(id);
