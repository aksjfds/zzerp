-- 计划产品直接引用工程版本，确认后使用该版本的正式设计。
CREATE TABLE customer_order (
    closed_at TIMESTAMPTZ,
    closed_by BIGINT REFERENCES users(id),
    revision INT NOT NULL DEFAULT 1 CHECK (revision > 0),
    CHECK ((closed_at IS NULL) = (closed_by IS NULL)),
    id BIGSERIAL PRIMARY KEY, customer_id BIGINT NOT NULL REFERENCES customer(id),
    order_no TEXT NOT NULL UNIQUE, order_date DATE NOT NULL, delivery_date DATE NOT NULL,
    note TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (id, customer_id), CHECK (delivery_date >= order_date)
);

CREATE INDEX idx_customer_order_closed ON customer_order(closed_at, id);

CREATE TABLE customer_order_item (
    order_id BIGINT NOT NULL, product_id BIGINT NOT NULL, customer_id BIGINT NOT NULL,
    order_quantity INT NOT NULL CHECK (order_quantity > 0), product_name TEXT NOT NULL, factory_code TEXT NOT NULL,
    version INT NOT NULL, version_value TEXT NOT NULL,
    PRIMARY KEY (order_id, product_id),
    CONSTRAINT uq_customer_order_item_product_version UNIQUE (order_id, product_id, version),
    FOREIGN KEY (order_id, customer_id) REFERENCES customer_order(id, customer_id),
    FOREIGN KEY (product_id, customer_id) REFERENCES product(id, customer_id),
    FOREIGN KEY (product_id, version) REFERENCES product_version(product_id, version)
);

CREATE INDEX idx_customer_order_item_version ON customer_order_item(product_id, version);
