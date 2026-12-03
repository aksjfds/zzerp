CREATE TABLE purchase_order (
    id BIGSERIAL PRIMARY KEY,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id),
    vendor TEXT NOT NULL,
    purchase_no TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    CONSTRAINT ck_purchase_order_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT ck_purchase_order_vendor CHECK (length(vendor) BETWEEN 1 AND 100 AND vendor ~ '[^[:space:]]'),
    CONSTRAINT ck_purchase_order_number CHECK (length(purchase_no) BETWEEN 1 AND 100 AND purchase_no ~ '[^[:space:]]'),
    CONSTRAINT uq_purchase_order_request UNIQUE (request_id)
);

CREATE INDEX idx_purchase_order_work_order ON purchase_order(work_order_id, id);

CREATE TABLE purchase_receipt (
    id BIGSERIAL PRIMARY KEY,
    purchase_order_id BIGINT NOT NULL REFERENCES purchase_order(id),
    quantity BIGINT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    CONSTRAINT ck_purchase_receipt_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT uq_purchase_receipt_request UNIQUE (request_id)
);

CREATE INDEX idx_purchase_receipt_active_order ON purchase_receipt(purchase_order_id) WHERE revoked_at IS NULL;
