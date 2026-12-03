CREATE TABLE outsource_dispatch (
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    id BIGSERIAL PRIMARY KEY,
    receipt_id BIGINT REFERENCES department_work_order_movement(id),
    rework_receipt_id BIGINT,
    CONSTRAINT fk_outsource_dispatch_rework FOREIGN KEY (rework_receipt_id) REFERENCES qc_rework_event(id),
    process TEXT NOT NULL,
    vendor TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_outsource_dispatch_source CHECK ((receipt_id IS NULL) <> (rework_receipt_id IS NULL)),
    CONSTRAINT ck_outsource_process CHECK (process IN ('etching', 'oil_filling', 'plating', 'polishing', 'cnc', 'resin_dropping', 'rubber_coating')),
    CONSTRAINT ck_outsource_vendor CHECK (length(btrim(vendor)) BETWEEN 1 AND 100 AND vendor ~ '[^[:space:]]'),
    CONSTRAINT ck_outsource_dispatch_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT uq_outsource_dispatch_request UNIQUE (request_id)
);

CREATE INDEX idx_outsource_dispatch_receipt ON outsource_dispatch(receipt_id, id);

CREATE INDEX idx_outsource_dispatch_rework ON outsource_dispatch(rework_receipt_id, id);

CREATE TABLE outsource_return (
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    id BIGSERIAL PRIMARY KEY,
    dispatch_id BIGINT NOT NULL REFERENCES outsource_dispatch(id),
    quantity BIGINT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_outsource_return_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT uq_outsource_return_request UNIQUE (request_id)
);

CREATE INDEX idx_outsource_return_dispatch ON outsource_return(dispatch_id, id);
