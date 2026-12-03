CREATE TABLE warehouse_lot (
    cleanup_handoff_id BIGINT REFERENCES department_handoff_ticket(id),
    id BIGSERIAL PRIMARY KEY,
    version INT NOT NULL,
    version_value TEXT NOT NULL,
    completed_material_node_id TEXT,
    completed_department_node_id TEXT,
    completed_department_code TEXT REFERENCES production_department(code),
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    request_id UUID UNIQUE,
    actor_user_id BIGINT REFERENCES users(id),
    note TEXT NOT NULL DEFAULT '',
    product_label TEXT NOT NULL DEFAULT '',
    material_label TEXT NOT NULL DEFAULT '',
    source_department_code TEXT REFERENCES production_department(code),
    processing_status TEXT,
    stock_location TEXT NOT NULL DEFAULT 'transit',
    scrap_issue_id BIGINT REFERENCES department_work_order_movement(id),
    frozen_issue_id BIGINT REFERENCES department_work_order_movement(id),
    warehouse_order_id BIGINT REFERENCES department_work_order(id),
    purchase_receipt_id BIGINT,
    receipt_movement_id BIGINT REFERENCES department_work_order_movement(id),
    product_id BIGINT NOT NULL REFERENCES product(id),
    material_key TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_warehouse_lot_origin CHECK ((cleanup_handoff_id IS NULL AND ((num_nonnulls(receipt_movement_id, purchase_receipt_id, scrap_issue_id, frozen_issue_id) = 1 AND warehouse_order_id IS NOT NULL AND (request_id IS NOT NULL) = (frozen_issue_id IS NOT NULL)) OR (num_nonnulls(receipt_movement_id, purchase_receipt_id, scrap_issue_id, frozen_issue_id) = 0 AND warehouse_order_id IS NULL AND request_id IS NOT NULL AND actor_user_id IS NOT NULL AND note ~ '[^[:space:]]' AND product_label <> '' AND material_label <> ''))) OR (cleanup_handoff_id IS NOT NULL AND warehouse_order_id IS NOT NULL AND num_nonnulls(receipt_movement_id, purchase_receipt_id, scrap_issue_id, frozen_issue_id) = 0 AND request_id IS NOT NULL AND actor_user_id IS NOT NULL AND source_department_code IS NOT NULL AND processing_status ~ '[^[:space:]]')),
    CONSTRAINT ck_warehouse_lot_manual_processing CHECK (request_id IS NULL OR (stock_location = 'finished' AND source_department_code IS NULL AND processing_status IS NULL) OR (stock_location <> 'finished' AND source_department_code IS NOT NULL AND processing_status IS NOT NULL AND processing_status ~ '[^[:space:]]')),
    CONSTRAINT ck_warehouse_lot_version_label CHECK (version > 0 AND length(btrim(version_value)) BETWEEN 1 AND 100),
    CONSTRAINT ck_warehouse_lot_location CHECK (stock_location IN ('transit', 'finished', 'scrap')),
    CONSTRAINT uq_warehouse_lot_scrap_issue UNIQUE (scrap_issue_id),
    CONSTRAINT uq_warehouse_lot_purchase_receipt UNIQUE (purchase_receipt_id),
    CONSTRAINT uq_warehouse_lot_receipt UNIQUE (receipt_movement_id),
    CONSTRAINT ck_warehouse_lot_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991)
);

ALTER TABLE warehouse_lot ADD CONSTRAINT uq_warehouse_lot_product UNIQUE (id, product_id);

ALTER TABLE warehouse_lot ADD CONSTRAINT fk_warehouse_lot_version FOREIGN KEY (product_id, version)
    REFERENCES product_version(product_id, version);

ALTER TABLE warehouse_lot ADD CONSTRAINT ck_warehouse_lot_checkpoint CHECK (
    (stock_location <> 'transit') OR (completed_material_node_id IS NOT NULL
        AND completed_department_node_id IS NOT NULL));

CREATE UNIQUE INDEX uq_warehouse_cleanup ON warehouse_lot(cleanup_handoff_id) WHERE revoked_at IS NULL AND cleanup_handoff_id IS NOT NULL;

CREATE INDEX idx_warehouse_lot_pool ON warehouse_lot(product_id, material_key, stock_location, id);

CREATE UNIQUE INDEX uq_warehouse_lot_frozen_issue ON warehouse_lot(frozen_issue_id) WHERE revoked_at IS NULL AND frozen_issue_id IS NOT NULL;

CREATE INDEX idx_warehouse_lot_finished ON warehouse_lot(product_id, version, material_key, id) WHERE stock_location = 'finished';

CREATE TABLE warehouse_pick (
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    id BIGSERIAL PRIMARY KEY,
    target_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    frozen_lot_id BIGINT REFERENCES warehouse_lot(id),
    route_warehouse_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    product_id BIGINT NOT NULL REFERENCES product(id),
    material_key TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    handoff_quantity BIGINT NOT NULL,
    source_units_per_item INT NOT NULL,
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    note TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_warehouse_pick_handoff CHECK (handoff_quantity > 0 AND source_units_per_item > 0 AND quantity::numeric = handoff_quantity::numeric * source_units_per_item),
    CONSTRAINT uq_warehouse_pick_request UNIQUE (request_id),
    CONSTRAINT ck_warehouse_pick_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991)
);

CREATE INDEX idx_warehouse_pick_target ON warehouse_pick(target_order_id, id);

CREATE TABLE warehouse_allocation (
    id BIGSERIAL PRIMARY KEY,
    pick_id BIGINT REFERENCES warehouse_pick(id),
    issue_movement_id BIGINT REFERENCES department_work_order_movement(id),
    lot_id BIGINT NOT NULL REFERENCES warehouse_lot(id),
    quantity BIGINT NOT NULL,
    CONSTRAINT ck_allocation_source CHECK ((pick_id IS NULL) <> (issue_movement_id IS NULL)),
    CONSTRAINT uq_allocation_pick_lot UNIQUE (pick_id, lot_id),
    CONSTRAINT uq_allocation_issue_lot UNIQUE (issue_movement_id, lot_id),
    CONSTRAINT ck_warehouse_allocation_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991)
);

CREATE INDEX idx_warehouse_allocation_lot ON warehouse_allocation(lot_id);

CREATE TABLE handoff_stock_allocation (
    handoff_id BIGINT NOT NULL REFERENCES department_handoff_ticket(id) ON DELETE CASCADE,
    lot_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    customer_order_id BIGINT,
    quantity BIGINT NOT NULL CONSTRAINT ck_handoff_allocation_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    PRIMARY KEY (handoff_id, lot_id),
    CONSTRAINT fk_handoff_allocation_lot FOREIGN KEY (lot_id, product_id) REFERENCES warehouse_lot(id, product_id),
    CONSTRAINT fk_handoff_allocation_item FOREIGN KEY (customer_order_id, product_id) REFERENCES customer_order_item(order_id, product_id)
);

CREATE INDEX idx_handoff_allocation_lot ON handoff_stock_allocation(lot_id);
