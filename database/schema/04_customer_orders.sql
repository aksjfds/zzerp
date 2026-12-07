-- 订单明细保存客户要求，由生产计划选择工程产品。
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
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES customer_order(id),
    order_quantity INT NOT NULL CHECK (order_quantity > 0),
    product_name TEXT NOT NULL,
    factory_code TEXT NOT NULL DEFAULT '',
    customer_code TEXT NOT NULL DEFAULT '',
    appearance TEXT NOT NULL DEFAULT '',
    CONSTRAINT uq_customer_order_item_order UNIQUE (order_id, id),
    CONSTRAINT ck_customer_order_item_name CHECK (length(btrim(product_name)) BETWEEN 1 AND 200)
);
