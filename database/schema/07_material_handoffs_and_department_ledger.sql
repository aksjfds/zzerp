CREATE TABLE department_work_order_movement (
    processing_status TEXT,
    freeze_to_warehouse BOOLEAN NOT NULL DEFAULT FALSE,
    source_department_code TEXT REFERENCES production_operation(code),
    piecework_process TEXT NOT NULL DEFAULT '',
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    worker_id BIGINT REFERENCES workshop_worker(id),
    process_id BIGINT REFERENCES workshop_process(id),
    assignment_id BIGINT,
    quality_status TEXT NOT NULL DEFAULT 'good',
    document_type TEXT NOT NULL DEFAULT 'normal',
    worker_name TEXT NOT NULL DEFAULT '',
    id BIGSERIAL PRIMARY KEY,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    direction TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    note TEXT NOT NULL,
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    receipt_source TEXT,
    ticket_id BIGINT,
    warehouse_pick_id BIGINT,
    input_material_node_id TEXT,
    output_material_node_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_movement_assignment_order FOREIGN KEY (assignment_id, work_order_id) REFERENCES workshop_assignment(id, work_order_id),
    CONSTRAINT ck_movement_processing CHECK (processing_status IS NULL OR (direction = 'issue' AND quality_status = 'good' AND length(processing_status) <= 100 AND processing_status ~ '[^[:space:]]')),
    CONSTRAINT ck_movement_component_transfer CHECK (output_material_node_id IS NULL OR (direction = 'issue' AND freeze_to_warehouse AND quality_status = 'good' AND assignment_id IS NULL)),
    CONSTRAINT ck_movement_frozen_transfer CHECK (NOT freeze_to_warehouse OR (direction = 'issue' AND document_type = 'normal' AND processing_status IS NOT NULL)),
    CONSTRAINT ck_movement_assignment_issue CHECK (assignment_id IS NULL OR (direction = 'issue' AND quality_status = 'good')),
    CONSTRAINT ck_movement_quality_status CHECK (quality_status IN ('good', 'scrap') AND (quality_status = 'good' OR direction = 'issue')),
    CONSTRAINT uq_department_movement_request UNIQUE (work_order_id, request_id),
    CONSTRAINT ck_movement_grinding_refs CHECK ((document_type = 'normal' AND worker_id IS NULL AND process_id IS NULL) OR (document_type = 'piecework' AND worker_id IS NOT NULL)),
    CONSTRAINT ck_movement_process_ref CHECK ((process_id IS NULL AND piecework_process = '') OR (process_id IS NOT NULL AND piecework_process <> '')),
    CONSTRAINT ck_movement_piecework_process CHECK ((document_type = 'normal' AND piecework_process = '') OR (document_type = 'piecework' AND length(btrim(piecework_process)) <= 100)),
    CONSTRAINT ck_movement_piecework CHECK ((document_type = 'normal' AND worker_name = '') OR (document_type = 'piecework' AND direction = 'issue' AND length(worker_name) BETWEEN 1 AND 100 AND worker_name ~ '[^[:space:]]')),
    CONSTRAINT ck_department_movement_warehouse_pick CHECK ((warehouse_pick_id IS NOT NULL) = (receipt_source IS NOT DISTINCT FROM 'warehouse')),
    CONSTRAINT ck_department_movement_direction CHECK (direction IN ('receipt', 'issue')),
    CONSTRAINT ck_department_movement_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT ck_department_movement_source CHECK (
        (direction = 'issue' AND receipt_source IS NULL AND ticket_id IS NULL AND input_material_node_id IS NULL)
        OR (direction = 'receipt' AND receipt_source IS NOT NULL AND input_material_node_id IS NOT NULL
            AND ((receipt_source = 'ticket' AND ticket_id IS NOT NULL) OR (receipt_source = 'warehouse' AND ticket_id IS NULL))))
);

CREATE INDEX idx_movement_assignment ON department_work_order_movement(assignment_id, id);

CREATE UNIQUE INDEX uq_department_movement_warehouse_pick ON department_work_order_movement(warehouse_pick_id) WHERE revoked_at IS NULL;

CREATE UNIQUE INDEX uq_department_movement_ticket ON department_work_order_movement(ticket_id) WHERE revoked_at IS NULL;

CREATE INDEX idx_department_movement_order ON department_work_order_movement(work_order_id, created_at, id);

CREATE INDEX idx_department_movement_actor ON department_work_order_movement(actor_user_id);

CREATE INDEX idx_movement_piecework_worker ON department_work_order_movement(worker_id, id) WHERE document_type = 'piecework';

CREATE INDEX idx_movement_frozen ON department_work_order_movement(id) WHERE freeze_to_warehouse AND revoked_at IS NULL;

CREATE TABLE department_handoff_ticket (
    id BIGSERIAL PRIMARY KEY,
    work_order_id BIGINT REFERENCES department_work_order(id) ON DELETE CASCADE,
    customer_order_id BIGINT REFERENCES customer_order(id),
    department_code TEXT NOT NULL REFERENCES production_operation(code),
    target_department_code TEXT REFERENCES production_operation(code),
    target_work_order_id BIGINT REFERENCES department_work_order(id),
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    revision INT NOT NULL DEFAULT 1,
    quantity BIGINT NOT NULL,
    source_units_per_item INT NOT NULL DEFAULT 1,
    request_id UUID NOT NULL UNIQUE,
    payload JSONB NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    issue_movement_id BIGINT CONSTRAINT fk_handoff_issue REFERENCES department_work_order_movement(id),
    warehouse_pick_id BIGINT,
    rework_event_id BIGINT,
    repair_case_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    confirmed_at TIMESTAMPTZ,
    confirmed_by BIGINT REFERENCES users(id),
    received_at TIMESTAMPTZ,
    received_by BIGINT REFERENCES users(id),
    CONSTRAINT ck_handoff_kind CHECK (kind IN ('movement', 'warehouse', 'rework', 'repair', 'sales')),
    CONSTRAINT ck_handoff_sales CHECK ((kind = 'sales' AND work_order_id IS NULL AND customer_order_id IS NOT NULL AND department_code = 'warehouse' AND target_work_order_id IS NULL AND target_department_code IS NULL AND source_units_per_item = 1 AND status IN ('pending', 'cancelled', 'received')) OR (kind <> 'sales' AND work_order_id IS NOT NULL AND customer_order_id IS NULL)),
    CONSTRAINT ck_handoff_status CHECK (status IN ('pending', 'confirmed', 'received', 'cancelled', 'revoked')),
    CONSTRAINT ck_handoff_revision CHECK (revision > 0),
    CONSTRAINT ck_handoff_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991 AND source_units_per_item > 0),
    CONSTRAINT ck_handoff_result_kind CHECK ((issue_movement_id IS NULL OR kind = 'movement') AND (warehouse_pick_id IS NULL OR kind = 'warehouse') AND (rework_event_id IS NULL OR kind = 'rework') AND (repair_case_id IS NULL OR kind = 'repair')),
    CONSTRAINT ck_handoff_result CHECK ((status IN ('confirmed', 'received', 'revoked') AND confirmed_at IS NOT NULL AND confirmed_by IS NOT NULL AND num_nonnulls(issue_movement_id, warehouse_pick_id, rework_event_id, repair_case_id) = CASE WHEN kind = 'sales' THEN 0 ELSE 1 END) OR (status IN ('pending', 'cancelled') AND confirmed_at IS NULL AND confirmed_by IS NULL AND num_nonnulls(issue_movement_id, warehouse_pick_id, rework_event_id, repair_case_id) = 0)),
    CONSTRAINT ck_handoff_received CHECK ((status = 'received' AND received_at IS NOT NULL AND received_by IS NOT NULL) OR (status <> 'received' AND received_at IS NULL AND received_by IS NULL)),
    CONSTRAINT uq_handoff_issue UNIQUE (issue_movement_id),
    CONSTRAINT uq_handoff_warehouse UNIQUE (warehouse_pick_id),
    CONSTRAINT uq_handoff_rework UNIQUE (rework_event_id),
    CONSTRAINT uq_handoff_repair UNIQUE (repair_case_id)
);

CREATE INDEX idx_handoff_sales_order ON department_handoff_ticket(customer_order_id, status);

CREATE INDEX idx_handoff_pending_source ON department_handoff_ticket(work_order_id) WHERE status = 'pending';

CREATE INDEX idx_handoff_target ON department_handoff_ticket(target_work_order_id, id);

CREATE INDEX idx_handoff_department ON department_handoff_ticket(department_code, status, id);

CREATE INDEX idx_handoff_recipient ON department_handoff_ticket(target_department_code, status, id);

ALTER TABLE department_work_order_movement ADD FOREIGN KEY (ticket_id) REFERENCES department_handoff_ticket(id);

CREATE TABLE department_movement_receipt_link (
    issue_movement_id BIGINT NOT NULL REFERENCES department_work_order_movement(id),
    receipt_movement_id BIGINT NOT NULL REFERENCES department_work_order_movement(id),
    PRIMARY KEY (issue_movement_id, receipt_movement_id)
);

CREATE INDEX idx_movement_link_receipt ON department_movement_receipt_link(receipt_movement_id);
