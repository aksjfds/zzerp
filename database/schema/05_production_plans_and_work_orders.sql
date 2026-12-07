CREATE TABLE production_plan (
    id BIGSERIAL PRIMARY KEY,
    kind TEXT NOT NULL,
    customer_order_id BIGINT,
    customer_id BIGINT REFERENCES customer(id),
    CONSTRAINT uq_plan_order_source UNIQUE (id, customer_order_id),
    FOREIGN KEY (customer_order_id, customer_id) REFERENCES customer_order(id, customer_id),
    CONSTRAINT ck_plan_source CHECK ((kind = 'order' AND customer_order_id IS NOT NULL AND customer_id IS NOT NULL)
        OR (kind = 'stock' AND customer_order_id IS NULL AND customer_id IS NULL)),
    plan_no TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    revision INT NOT NULL DEFAULT 1,
    confirmed_at TIMESTAMPTZ,
    confirmed_by TEXT,
    completed_at TIMESTAMPTZ,
    completed_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_production_plan_no UNIQUE (plan_no),
    CONSTRAINT uq_production_plan_customer UNIQUE (id, customer_id),
    CONSTRAINT ck_production_plan_revision CHECK (revision > 0),
    CONSTRAINT ck_production_plan_status
        CHECK (status IN ('draft', 'confirmed', 'cancelled', 'completed')),
    CONSTRAINT ck_production_plan_confirmation CHECK (
        (status IN ('confirmed', 'completed') AND confirmed_at IS NOT NULL AND confirmed_by IS NOT NULL)
        OR status IN ('draft', 'cancelled')
    ),
    CONSTRAINT ck_production_plan_completion CHECK (
        (status = 'completed' AND completed_at IS NOT NULL AND completed_by IS NOT NULL)
        OR (status <> 'completed' AND completed_at IS NULL AND completed_by IS NULL)
    )
);

CREATE INDEX idx_production_plan_source ON production_plan(customer_order_id, id);

CREATE TABLE production_plan_item (
    production_plan_id BIGINT NOT NULL,
    plan_item_id BIGSERIAL NOT NULL,
    customer_order_id BIGINT,
    customer_order_item_id BIGINT,
    product_id BIGINT NOT NULL,
    customer_id BIGINT NOT NULL,
    plan_quantity INT NOT NULL,
    freeze_note TEXT,
    version INT NOT NULL,
    preparation_parts JSONB NOT NULL DEFAULT '[]',
    PRIMARY KEY (production_plan_id, plan_item_id),
    CONSTRAINT uq_plan_item_product UNIQUE (production_plan_id, plan_item_id, product_id),
    CONSTRAINT uq_plan_item_product_version UNIQUE (production_plan_id, product_id, version),
    FOREIGN KEY (production_plan_id, customer_order_id) REFERENCES production_plan(id, customer_order_id),
    CONSTRAINT fk_plan_item_order_customer FOREIGN KEY (customer_order_id, customer_id) REFERENCES customer_order(id, customer_id),
    CONSTRAINT fk_production_plan_item_order_line FOREIGN KEY (customer_order_id, customer_order_item_id)
        REFERENCES customer_order_item(order_id, id),
    CONSTRAINT ck_plan_item_order_line CHECK ((customer_order_id IS NULL) = (customer_order_item_id IS NULL)),
    CONSTRAINT fk_production_plan_item_plan FOREIGN KEY (production_plan_id) REFERENCES production_plan(id) ON DELETE CASCADE,
    CONSTRAINT fk_production_plan_item_product FOREIGN KEY (product_id, customer_id) REFERENCES product(id, customer_id),
    CONSTRAINT fk_production_plan_item_version FOREIGN KEY (product_id, version) REFERENCES product_version(product_id, version),
    CONSTRAINT ck_plan_item_version CHECK (version > 0),
    CONSTRAINT ck_plan_item_preparation_parts CHECK (jsonb_typeof(preparation_parts) = 'array'),
    CONSTRAINT ck_plan_item_order_without_preparation CHECK (customer_order_id IS NULL OR preparation_parts = '[]'::jsonb),
    CONSTRAINT ck_plan_item_freeze_note CHECK (freeze_note IS NULL OR (length(freeze_note) <= 1000 AND freeze_note ~ '[^[:space:]]')),
    CONSTRAINT ck_production_plan_item_plan_quantity CHECK (plan_quantity > 0)
);

CREATE INDEX idx_production_plan_item_product_version ON production_plan_item(product_id, version);

-- 计划确认时由应用从锁定版本的正式图生成执行路线，SQL不解析流程图。
CREATE TABLE plan_product_route (
    production_plan_id BIGINT NOT NULL,
    plan_item_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    material_node_id TEXT NOT NULL,
    department_node_id TEXT NOT NULL,
    department_code TEXT NOT NULL REFERENCES production_operation(code),
    execution_target_code TEXT NOT NULL,
    part_no TEXT NOT NULL,
    part_name TEXT NOT NULL,
    unit_requirement INT NOT NULL,
    PRIMARY KEY (production_plan_id, plan_item_id, material_node_id, department_node_id),
    CONSTRAINT fk_plan_product_route_item FOREIGN KEY (production_plan_id, plan_item_id, product_id)
        REFERENCES production_plan_item(production_plan_id, plan_item_id, product_id) ON DELETE CASCADE,
    CONSTRAINT fk_plan_product_route_target FOREIGN KEY (execution_target_code, department_code)
        REFERENCES production_execution_target(code, operation_code),
    CONSTRAINT ck_plan_product_route_quantity CHECK (unit_requirement > 0)
);

CREATE INDEX idx_plan_product_route_department ON plan_product_route(department_code, production_plan_id, product_id);
CREATE INDEX idx_plan_product_route_target ON plan_product_route(execution_target_code, production_plan_id, product_id);

CREATE TABLE department_work_order (
    id BIGSERIAL PRIMARY KEY,
    production_plan_id BIGINT NOT NULL,
    plan_item_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    material_node_id TEXT NOT NULL,
    department_node_id TEXT NOT NULL,
    plan_quantity INT NOT NULL,
    scheduled_date DATE,
    schedule_revision INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_department_work_order_plan
        FOREIGN KEY (production_plan_id, plan_item_id, product_id)
        REFERENCES production_plan_item(production_plan_id, plan_item_id, product_id) ON DELETE CASCADE,
    CONSTRAINT fk_department_work_order_route
        FOREIGN KEY (production_plan_id, plan_item_id, material_node_id, department_node_id)
        REFERENCES plan_product_route(production_plan_id, plan_item_id, material_node_id, department_node_id),
    CONSTRAINT uq_department_work_order_plan_route UNIQUE (production_plan_id, plan_item_id, material_node_id, department_node_id),
    CONSTRAINT ck_department_work_order_quantity CHECK (plan_quantity >= 0),
    CONSTRAINT ck_department_work_order_schedule_revision CHECK (schedule_revision > 0)
);

CREATE INDEX idx_department_work_order_route ON department_work_order(product_id, material_node_id, department_node_id);

CREATE INDEX idx_department_work_order_product ON department_work_order(product_id);

CREATE INDEX idx_production_plan_status ON production_plan(status, id);

CREATE INDEX idx_production_plan_customer ON production_plan(customer_id);

CREATE INDEX idx_production_plan_updated ON production_plan(updated_at DESC, id DESC);
