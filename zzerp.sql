-- MES 开发数据库唯一破坏性重建基线。
-- 保留工程设计、统一生产计划及账号认证。
-- 配件节点和部门节点通过连线形成当前生产路线。


BEGIN;

DROP SCHEMA public CASCADE;

CREATE SCHEMA public;

GRANT ALL ON SCHEMA public TO CURRENT_USER;

GRANT ALL ON SCHEMA public TO public;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 表结构

CREATE TABLE users (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL,
    password TEXT NOT NULL,
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    role TEXT NOT NULL,
    department_code TEXT,
    permissions TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_users_username UNIQUE (username),
    CONSTRAINT ck_users_production_department CHECK ((role = 'production') = (department_code IS NOT NULL))
);

CREATE TABLE user_sessions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    csrf_token TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_sessions_token_hash UNIQUE (token_hash)
);

CREATE TABLE customer (
    id BIGSERIAL PRIMARY KEY,
    customer_name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_customer_name UNIQUE (customer_name)
);

CREATE TABLE product (
    id BIGSERIAL PRIMARY KEY,
    customer_id BIGINT NOT NULL REFERENCES customer(id),
    product_name TEXT NOT NULL,
    factory_code TEXT NOT NULL,
    customer_code TEXT NOT NULL,
    version INT NOT NULL DEFAULT 1,
    revision INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_product_factory_code UNIQUE (factory_code),
    CONSTRAINT uq_product_customer_context UNIQUE (id, customer_id),
    CONSTRAINT ck_product_version CHECK (version > 0),
    CONSTRAINT ck_product_revision CHECK (revision > 0)
);

CREATE TABLE product_version (
    product_id BIGINT NOT NULL REFERENCES product(id) ON DELETE CASCADE,
    version INT NOT NULL,
    value TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (product_id, version),
    CONSTRAINT ck_product_version_number CHECK (version > 0),
    CONSTRAINT ck_product_version_value CHECK (length(btrim(value)) BETWEEN 1 AND 100),
    CONSTRAINT uq_product_version_value UNIQUE (product_id, value)
);

CREATE TABLE product_bom (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES product(id) ON DELETE CASCADE,
    product_version INT NOT NULL,
    part_name TEXT NOT NULL,
    part_no TEXT NOT NULL,
    pcs INT NOT NULL,
    remark TEXT,
    sort_order INT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_product_bom_version
        FOREIGN KEY (product_id, product_version)
        REFERENCES product_version(product_id, version) ON DELETE CASCADE,
    CONSTRAINT uq_product_bom_product UNIQUE (id, product_id),
    CONSTRAINT uq_product_bom_id_version
        UNIQUE (id, product_id, product_version),
    CONSTRAINT uq_product_bom_part_no UNIQUE (product_id, product_version, part_no),
    CONSTRAINT uq_product_bom_sort_order
        UNIQUE (product_id, product_version, sort_order) DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT ck_product_bom_version CHECK (product_version > 0),
    CONSTRAINT ck_product_bom_pcs CHECK (pcs > 0),
    CONSTRAINT ck_product_bom_sort_order CHECK (sort_order > 0)
);

CREATE TABLE product_process_flow (
    id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL REFERENCES product(id) ON DELETE CASCADE,
    product_version INT NOT NULL,
    flow_json JSONB NOT NULL DEFAULT '{"schema_version": 8, "nodes": [], "edges": []}'::jsonb,
    draft_flow_json JSONB,
    CONSTRAINT ck_process_flow_json_object
        CHECK (jsonb_typeof(flow_json) = 'object'),
    CONSTRAINT ck_process_flow_schema_version_present
        CHECK (flow_json ? 'schema_version'),
    CONSTRAINT ck_process_flow_schema_version_type
        CHECK (jsonb_typeof(flow_json->'schema_version') = 'number'),
    CONSTRAINT ck_process_flow_schema_version
        CHECK (flow_json->>'schema_version' = '8'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_process_flow_nodes_present CHECK (flow_json ? 'nodes'),
    CONSTRAINT ck_process_flow_nodes_type
        CHECK (jsonb_typeof(flow_json->'nodes') = 'array'),
    CONSTRAINT ck_process_flow_edges_present CHECK (flow_json ? 'edges'),
    CONSTRAINT ck_process_flow_edges_type
        CHECK (jsonb_typeof(flow_json->'edges') = 'array'),
    CONSTRAINT ck_process_flow_draft_object
        CHECK (draft_flow_json IS NULL OR jsonb_typeof(draft_flow_json) = 'object'),
    CONSTRAINT ck_process_flow_draft_schema_version
        CHECK (draft_flow_json IS NULL OR draft_flow_json->>'schema_version' = '8'),
    CONSTRAINT ck_process_flow_draft_nodes
        CHECK (draft_flow_json IS NULL OR jsonb_typeof(draft_flow_json->'nodes') = 'array'),
    CONSTRAINT ck_process_flow_draft_edges
        CHECK (draft_flow_json IS NULL OR jsonb_typeof(draft_flow_json->'edges') = 'array'),
    CONSTRAINT fk_product_process_flow_version
        FOREIGN KEY (product_id, product_version)
        REFERENCES product_version(product_id, version) ON DELETE CASCADE,
    CONSTRAINT uq_product_process_flow_version UNIQUE (product_id, product_version),
    CONSTRAINT ck_process_flow_version CHECK (product_version > 0)
);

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

CREATE TABLE production_plan (
    id BIGSERIAL PRIMARY KEY,
    kind TEXT NOT NULL,
    customer_order_id BIGINT,
    customer_id BIGINT REFERENCES customer(id),
    UNIQUE (id, customer_order_id),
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

CREATE FUNCTION validate_new_plan_order_open() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.customer_order_id IS NOT NULL THEN
        PERFORM id FROM customer_order WHERE id = NEW.customer_order_id FOR UPDATE;
        IF EXISTS (SELECT 1 FROM customer_order WHERE id = NEW.customer_order_id AND closed_at IS NOT NULL) THEN
            RAISE EXCEPTION '客户订单已结单，不能创建生产计划' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_new_plan_order_open BEFORE INSERT ON production_plan
FOR EACH ROW EXECUTE FUNCTION validate_new_plan_order_open();

CREATE TABLE production_plan_item (
    production_plan_id BIGINT NOT NULL,
    customer_order_id BIGINT,
    product_id BIGINT NOT NULL,
    customer_id BIGINT NOT NULL,
    plan_quantity INT NOT NULL,
    freeze_note TEXT,
    version INT NOT NULL,
    preparation_parts JSONB NOT NULL DEFAULT '[]',
    PRIMARY KEY (production_plan_id, product_id),
    FOREIGN KEY (production_plan_id, customer_order_id) REFERENCES production_plan(id, customer_order_id),
    CONSTRAINT fk_production_plan_item_order_version FOREIGN KEY (customer_order_id, product_id, version)
        REFERENCES customer_order_item(order_id, product_id, version),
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

CREATE FUNCTION validate_plan_item_source() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM production_plan plan WHERE plan.id = NEW.production_plan_id
        AND plan.customer_order_id IS NOT DISTINCT FROM NEW.customer_order_id) THEN
        RAISE EXCEPTION '计划明细来源必须与计划头一致' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_plan_item_source BEFORE INSERT OR UPDATE ON production_plan_item
FOR EACH ROW EXECUTE FUNCTION validate_plan_item_source();

CREATE TABLE production_department (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    CONSTRAINT uq_production_department_name UNIQUE (name)
);

ALTER TABLE users ADD CONSTRAINT fk_users_department
    FOREIGN KEY (department_code) REFERENCES production_department(code);
CREATE INDEX idx_users_department ON users(department_code);

-- 工程投影供当前工程图使用；生产工单引用确认时生成的执行路线。
CREATE TABLE product_department_route (
    product_id BIGINT NOT NULL REFERENCES product(id) ON DELETE CASCADE,
    material_node_id TEXT NOT NULL,
    department_node_id TEXT NOT NULL,
    department_code TEXT NOT NULL REFERENCES production_department(code),
    PRIMARY KEY (product_id, material_node_id, department_node_id)
);

CREATE INDEX idx_product_department_route_department ON product_department_route(department_code, product_id);
CREATE TABLE product_route_component (
    product_id BIGINT NOT NULL,
    material_node_id TEXT NOT NULL,
    department_node_id TEXT NOT NULL,
    product_bom_id BIGINT NOT NULL,
    PRIMARY KEY (product_id, material_node_id, department_node_id, product_bom_id),
    CONSTRAINT fk_product_route_component_route
        FOREIGN KEY (product_id, material_node_id, department_node_id)
        REFERENCES product_department_route(product_id, material_node_id, department_node_id) ON DELETE CASCADE,
    CONSTRAINT fk_product_route_component_bom
        FOREIGN KEY (product_bom_id, product_id) REFERENCES product_bom(id, product_id)
);

CREATE INDEX idx_product_route_component_bom ON product_route_component(product_bom_id);

-- 计划确认时由应用从锁定版本的正式图生成执行路线，SQL不解析流程图。
CREATE TABLE plan_product_route (
    production_plan_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    material_node_id TEXT NOT NULL,
    department_node_id TEXT NOT NULL,
    department_code TEXT NOT NULL REFERENCES production_department(code),
    part_no TEXT NOT NULL,
    part_name TEXT NOT NULL,
    unit_requirement INT NOT NULL,
    PRIMARY KEY (production_plan_id, product_id, material_node_id, department_node_id),
    CONSTRAINT fk_plan_product_route_item FOREIGN KEY (production_plan_id, product_id)
        REFERENCES production_plan_item(production_plan_id, product_id) ON DELETE CASCADE,
    CONSTRAINT ck_plan_product_route_quantity CHECK (unit_requirement > 0)
);
CREATE INDEX idx_plan_product_route_department ON plan_product_route(department_code, production_plan_id, product_id);

CREATE TABLE department_work_order (
    id BIGSERIAL PRIMARY KEY,
    production_plan_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    material_node_id TEXT NOT NULL,
    department_node_id TEXT NOT NULL,
    plan_quantity INT NOT NULL,
    scheduled_date DATE,
    schedule_revision INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_department_work_order_plan
        FOREIGN KEY (production_plan_id, product_id)
        REFERENCES production_plan_item(production_plan_id, product_id) ON DELETE CASCADE,
    CONSTRAINT fk_department_work_order_route
        FOREIGN KEY (production_plan_id, product_id, material_node_id, department_node_id)
        REFERENCES plan_product_route(production_plan_id, product_id, material_node_id, department_node_id),
    CONSTRAINT uq_department_work_order_plan_route UNIQUE (production_plan_id, product_id, material_node_id, department_node_id),
    CONSTRAINT ck_department_work_order_quantity CHECK (plan_quantity >= 0),
    CONSTRAINT ck_department_work_order_schedule_revision CHECK (schedule_revision > 0)
);

CREATE INDEX idx_department_work_order_route ON department_work_order(product_id, material_node_id, department_node_id);
CREATE INDEX idx_department_work_order_product ON department_work_order(product_id);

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

INSERT INTO grinding_worker (name) VALUES ('张三'), ('李四'), ('王五');
INSERT INTO grinding_process (name) VALUES ('清光'), ('粗光'), ('扫边');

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

CREATE TABLE department_work_order_movement (
    processing_status TEXT,
    freeze_to_warehouse BOOLEAN NOT NULL DEFAULT FALSE,
    source_department_code TEXT REFERENCES production_department(code),
    piecework_process TEXT NOT NULL DEFAULT '',
    revoked_at TIMESTAMPTZ,
    revoked_by BIGINT REFERENCES users(id),
    revoke_reason TEXT,
    worker_id BIGINT REFERENCES grinding_worker(id),
    process_id BIGINT REFERENCES grinding_process(id),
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
    CONSTRAINT fk_movement_assignment_order FOREIGN KEY (assignment_id, work_order_id) REFERENCES grinding_assignment(id, work_order_id),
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
    department_code TEXT NOT NULL REFERENCES production_department(code),
    target_department_code TEXT REFERENCES production_department(code),
    target_work_order_id BIGINT REFERENCES department_work_order(id),
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    revision INT NOT NULL DEFAULT 1,
    quantity BIGINT NOT NULL,
    source_units_per_item INT NOT NULL DEFAULT 1,
    request_id UUID NOT NULL UNIQUE,
    payload JSONB NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    issue_movement_id BIGINT REFERENCES department_work_order_movement(id),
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

CREATE TABLE qc_worker (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL CONSTRAINT uq_qc_worker_name UNIQUE CONSTRAINT ck_qc_worker_name CHECK (length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]'),
    enabled BOOLEAN NOT NULL DEFAULT TRUE
);
INSERT INTO qc_worker (name) VALUES ('Peter'), ('Meg'), ('Brian');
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
ALTER TABLE department_work_order_movement ADD CONSTRAINT fk_department_movement_warehouse_pick FOREIGN KEY (warehouse_pick_id) REFERENCES warehouse_pick(id);
ALTER TABLE qc_inspection ADD CONSTRAINT fk_qc_inspection_pick FOREIGN KEY (source_pick_id) REFERENCES warehouse_pick(id);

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
ALTER TABLE warehouse_lot ADD CONSTRAINT fk_warehouse_lot_purchase_receipt FOREIGN KEY (purchase_receipt_id) REFERENCES purchase_receipt(id);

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
    CONSTRAINT ck_outsource_process CHECK (process IN ('etching', 'plating')),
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

ALTER TABLE department_handoff_ticket ADD CONSTRAINT fk_handoff_warehouse
    FOREIGN KEY (warehouse_pick_id) REFERENCES warehouse_pick(id);
ALTER TABLE department_handoff_ticket ADD CONSTRAINT fk_handoff_rework
    FOREIGN KEY (rework_event_id) REFERENCES qc_rework_event(id);
ALTER TABLE department_handoff_ticket ADD CONSTRAINT fk_handoff_repair
    FOREIGN KEY (repair_case_id) REFERENCES qc_repair_case(id);

CREATE FUNCTION validate_operation_initial_state() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.revoked_at IS NOT NULL OR NEW.revoked_by IS NOT NULL OR NEW.revoke_reason IS NOT NULL THEN
        RAISE EXCEPTION '新登记操作不能预设撤回信息' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_department_work_order_movement_initial_state BEFORE INSERT ON department_work_order_movement
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_qc_inspection_initial_state BEFORE INSERT ON qc_inspection
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_qc_rework_event_initial_state BEFORE INSERT ON qc_rework_event
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_warehouse_pick_initial_state BEFORE INSERT ON warehouse_pick
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_outsource_dispatch_initial_state BEFORE INSERT ON outsource_dispatch
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_outsource_return_initial_state BEFORE INSERT ON outsource_return
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_purchase_order_initial_state BEFORE INSERT ON purchase_order
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_purchase_receipt_initial_state BEFORE INSERT ON purchase_receipt
FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();

CREATE FUNCTION validate_purchase_order() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = NEW.work_order_id AND route.department_code = 'purchase') THEN
        RAISE EXCEPTION '采购记录必须关联外购节点工单' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_purchase_order BEFORE INSERT ON purchase_order
FOR EACH ROW EXECUTE FUNCTION validate_purchase_order();

CREATE FUNCTION validate_purchase_receipt() RETURNS TRIGGER AS $$
DECLARE purchased BIGINT; received NUMERIC;
BEGIN
    PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        JOIN purchase_order purchase ON purchase.work_order_id = wo.id
        WHERE purchase.id = NEW.purchase_order_id FOR UPDATE OF plan;
    SELECT quantity INTO purchased FROM purchase_order WHERE id = NEW.purchase_order_id AND revoked_at IS NULL FOR UPDATE;
    SELECT COALESCE(SUM(quantity), 0) INTO received FROM purchase_receipt
        WHERE purchase_order_id = NEW.purchase_order_id AND revoked_at IS NULL;
    IF purchased IS NULL OR received + NEW.quantity > purchased THEN
        RAISE EXCEPTION '采购到料必须关联有效采购且不能超过采购数量' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_purchase_receipt BEFORE INSERT ON purchase_receipt
FOR EACH ROW EXECUTE FUNCTION validate_purchase_receipt();

CREATE FUNCTION validate_purchase_movement() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = NEW.work_order_id AND route.department_code = 'purchase') THEN
        RETURN NEW;
    END IF;
    PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        WHERE wo.id = NEW.work_order_id FOR UPDATE OF plan;
    IF NEW.direction <> 'issue' THEN
        RAISE EXCEPTION '外购到料必须通过采购记录登记' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_purchase_movement BEFORE INSERT ON department_work_order_movement
FOR EACH ROW EXECUTE FUNCTION validate_purchase_movement();

CREATE FUNCTION validate_outsource_dispatch() RETURNS TRIGGER AS $$
DECLARE received BIGINT;
BEGIN
    IF EXISTS (SELECT 1 FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        LEFT JOIN department_work_order_movement receipt ON receipt.work_order_id = wo.id
        LEFT JOIN qc_inspection inspection ON inspection.work_order_id = wo.id
        LEFT JOIN qc_repair_case repair ON repair.inspection_id = inspection.id
        LEFT JOIN qc_rework_event event ON event.ticket_id = repair.id
        WHERE plan.status = 'completed' AND (receipt.id = NEW.receipt_id OR event.id = NEW.rework_receipt_id)) THEN
        RAISE EXCEPTION '计划已完成，不能新增外发，只能转入仓库' USING ERRCODE = '23514';
    END IF;
    IF NEW.rework_receipt_id IS NOT NULL THEN
        SELECT event.quantity INTO received FROM qc_rework_event event
            JOIN qc_repair_case ticket ON ticket.id = event.ticket_id
            JOIN qc_inspection inspection ON inspection.id = ticket.inspection_id
            WHERE event.id = NEW.rework_receipt_id AND event.action = 'receive' AND event.revoked_at IS NULL
                AND inspection.revoked_at IS NULL AND inspection.repair_department_code = 'outsource'
            FOR UPDATE OF event;
        IF received IS NULL OR NEW.quantity + COALESCE((SELECT SUM(quantity) FROM outsource_dispatch
            WHERE rework_receipt_id = NEW.rework_receipt_id AND revoked_at IS NULL), 0) > received THEN
            RAISE EXCEPTION '返修退货累计不能超过已接收返修数量' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    SELECT movement.quantity INTO received FROM department_work_order_movement movement
        JOIN department_work_order wo ON wo.id = movement.work_order_id
        JOIN plan_product_route route ON
            (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE movement.id = NEW.receipt_id AND movement.revoked_at IS NULL AND movement.direction = 'receipt' AND route.department_code = 'outsource'
        FOR UPDATE OF movement;
    IF received IS NULL OR NEW.quantity + COALESCE((SELECT sum(quantity) FROM outsource_dispatch
        WHERE receipt_id = NEW.receipt_id AND revoked_at IS NULL), 0) > received THEN
        RAISE EXCEPTION '外发必须关联委外到料且累计不超过到料数量' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_outsource_dispatch BEFORE INSERT ON outsource_dispatch
FOR EACH ROW EXECUTE FUNCTION validate_outsource_dispatch();

CREATE FUNCTION validate_outsource_return() RETURNS TRIGGER AS $$
DECLARE dispatched BIGINT;
BEGIN
    SELECT quantity INTO dispatched FROM outsource_dispatch WHERE id = NEW.dispatch_id AND revoked_at IS NULL FOR UPDATE;
    IF dispatched IS NULL OR NEW.quantity + COALESCE((SELECT sum(quantity) FROM outsource_return
        WHERE dispatch_id = NEW.dispatch_id AND revoked_at IS NULL), 0) > dispatched THEN
        RAISE EXCEPTION '累计回料不能超过外发数量' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_outsource_return BEFORE INSERT ON outsource_return
FOR EACH ROW EXECUTE FUNCTION validate_outsource_return();

CREATE FUNCTION validate_warehouse_lot() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.revoked_at IS NOT NULL OR NEW.revoked_by IS NOT NULL OR NEW.revoke_reason IS NOT NULL THEN
        RAISE EXCEPTION '新增库存不可带撤回状态' USING ERRCODE = '23514';
    END IF;
    IF NEW.cleanup_handoff_id IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM department_handoff_ticket document
            JOIN department_work_order wo ON wo.id = document.work_order_id
            JOIN production_plan_item item ON item.production_plan_id = wo.production_plan_id AND item.product_id = wo.product_id
            WHERE document.id = NEW.cleanup_handoff_id AND document.kind IN ('repair', 'rework')
                AND document.target_department_code = 'warehouse' AND (document.payload->>'completion_transfer')::BOOLEAN IS TRUE AND document.status = 'confirmed'
                AND wo.id = NEW.warehouse_order_id AND wo.product_id = NEW.product_id AND item.version = NEW.version
                AND NEW.quantity <= document.quantity AND NEW.stock_location = 'transit'
                AND (NEW.quantity = document.quantity OR NEW.note ~ '[^[:space:]]')) THEN
            RAISE EXCEPTION '完成计划返修料入库来源或数量不匹配' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.frozen_issue_id IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM department_work_order_movement issue
            JOIN department_work_order wo ON wo.id = issue.work_order_id
            JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
                = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
            WHERE issue.id = NEW.frozen_issue_id AND issue.revoked_at IS NULL AND issue.freeze_to_warehouse
                AND wo.id = NEW.warehouse_order_id AND wo.product_id = NEW.product_id AND NEW.stock_location = 'transit'
                AND NEW.completed_material_node_id = COALESCE(issue.output_material_node_id, wo.material_node_id)
                AND NEW.actor_user_id IS NOT NULL AND NEW.processing_status = issue.processing_status
                AND NEW.source_department_code = COALESCE(issue.source_department_code, route.department_code)
                AND (NEW.quantity = issue.quantity OR (NEW.quantity < issue.quantity AND NEW.note ~ '[^[:space:]]'))) THEN
            RAISE EXCEPTION '冻结库存必须来自有效冻结出料' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.scrap_issue_id IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM department_work_order_movement issue
            JOIN department_work_order wo ON wo.id = issue.work_order_id
            JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
                = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
            WHERE issue.id = NEW.scrap_issue_id AND issue.revoked_at IS NULL AND issue.direction = 'issue'
                AND issue.quality_status = 'scrap' AND route.department_code = 'qc'
                AND wo.id = NEW.warehouse_order_id AND wo.product_id = NEW.product_id
                AND issue.quantity = NEW.quantity AND NEW.stock_location = 'scrap') THEN
            RAISE EXCEPTION '报废库存必须来自QC实际报废出料并进入报废仓' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.purchase_receipt_id IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM purchase_receipt receipt JOIN purchase_order purchase ON purchase.id = receipt.purchase_order_id
            JOIN department_work_order wo ON wo.id = purchase.work_order_id
            WHERE receipt.id = NEW.purchase_receipt_id AND receipt.revoked_at IS NULL
                AND purchase.revoked_at IS NULL AND wo.id = NEW.warehouse_order_id
                AND wo.product_id = NEW.product_id AND receipt.quantity = NEW.quantity AND NEW.stock_location = 'transit') THEN
            RAISE EXCEPTION '采购入库批次必须匹配采购到料' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.receipt_movement_id IS NULL THEN RETURN NEW; END IF;
    IF NOT EXISTS (
        SELECT 1 FROM department_work_order_movement movement
        JOIN department_work_order wo ON wo.id = movement.work_order_id
        JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        LEFT JOIN department_handoff_ticket ticket ON ticket.id = movement.ticket_id
        LEFT JOIN department_work_order_movement issue ON issue.id = ticket.issue_movement_id AND issue.revoked_at IS NULL
        WHERE movement.id = NEW.receipt_movement_id AND movement.revoked_at IS NULL AND movement.direction = 'receipt'
          AND movement.quantity = NEW.quantity AND movement.input_material_node_id = wo.material_node_id
          AND wo.id = NEW.warehouse_order_id AND wo.product_id = NEW.product_id AND route.department_code IN ('warehouse', 'finished')
          AND NEW.stock_location = CASE WHEN route.department_code = 'finished' THEN 'finished' ELSE 'transit' END
          AND NEW.processing_status IS NOT DISTINCT FROM issue.processing_status
          AND NEW.source_department_code IS NOT DISTINCT FROM COALESCE(issue.source_department_code,
              (SELECT source_route.department_code FROM department_work_order source_work
                  JOIN plan_product_route source_route ON
                    (source_route.production_plan_id, source_route.product_id, source_route.material_node_id, source_route.department_node_id)
                    = (source_work.production_plan_id, source_work.product_id, source_work.material_node_id, source_work.department_node_id)
                  WHERE source_work.id = issue.work_order_id), route.department_code)
          AND (route.department_code <> 'finished' OR EXISTS (SELECT 1 FROM production_plan_item item
              JOIN product_version version ON (version.product_id, version.version) = (item.product_id, item.version)
              WHERE item.production_plan_id = wo.production_plan_id AND item.product_id = wo.product_id
                  AND item.version = NEW.version AND version.value = NEW.version_value))
    ) THEN
        RAISE EXCEPTION '仓库批次必须来自对应物料的实际入库流水' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_warehouse_lot BEFORE INSERT ON warehouse_lot FOR EACH ROW EXECUTE FUNCTION validate_warehouse_lot();

CREATE FUNCTION require_scrap_issue_stock() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.quality_status = 'scrap' AND NOT EXISTS (SELECT 1 FROM warehouse_lot WHERE scrap_issue_id = NEW.id) THEN
        RAISE EXCEPTION '报废出料必须同事务进入报废仓' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER trg_scrap_issue_stock AFTER INSERT ON department_work_order_movement
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_scrap_issue_stock();

CREATE FUNCTION validate_warehouse_pick() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM department_work_order target
        JOIN department_work_order source ON source.id = NEW.route_warehouse_order_id
        JOIN production_plan plan ON plan.id = target.production_plan_id
        JOIN production_plan_item item ON item.production_plan_id = plan.id AND item.product_id = target.product_id
        WHERE target.id = NEW.target_order_id AND plan.status = 'confirmed' AND item.freeze_note IS NULL
            AND source.production_plan_id = target.production_plan_id AND source.product_id = target.product_id
            AND NEW.product_id = target.product_id) THEN
        RAISE EXCEPTION '仓库出料来源或目标计划不匹配' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_warehouse_pick BEFORE INSERT ON warehouse_pick FOR EACH ROW EXECUTE FUNCTION validate_warehouse_pick();



CREATE FUNCTION validate_warehouse_allocation() RETURNS TRIGGER AS $$
DECLARE lot_quantity BIGINT; allocated NUMERIC; other_reserved NUMERIC;
BEGIN
    SELECT quantity INTO lot_quantity FROM warehouse_lot WHERE id = NEW.lot_id FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM warehouse_lot lot WHERE lot.id = NEW.lot_id AND lot.revoked_at IS NULL AND lot.stock_location = 'transit'
        AND ((num_nonnulls(lot.receipt_movement_id, lot.purchase_receipt_id, lot.scrap_issue_id, lot.frozen_issue_id) = 0)
            OR EXISTS (SELECT 1 FROM department_work_order_movement receipt WHERE receipt.id = lot.receipt_movement_id AND receipt.revoked_at IS NULL)
            OR EXISTS (SELECT 1 FROM purchase_receipt receipt WHERE receipt.id = lot.purchase_receipt_id AND receipt.revoked_at IS NULL)
            OR EXISTS (SELECT 1 FROM department_work_order_movement issue WHERE issue.id = lot.frozen_issue_id AND issue.revoked_at IS NULL))
        AND (EXISTS (SELECT 1 FROM warehouse_pick pick
                JOIN department_handoff_ticket ticket ON ticket.request_id = pick.request_id AND ticket.kind = 'warehouse'
                JOIN handoff_stock_allocation reserved ON reserved.handoff_id = ticket.id AND reserved.lot_id = lot.id
                WHERE pick.id = NEW.pick_id AND pick.revoked_at IS NULL AND reserved.quantity = NEW.quantity
                AND pick.product_id = lot.product_id AND pick.material_key = lot.material_key
                AND (pick.frozen_lot_id IS NULL OR pick.frozen_lot_id = lot.id))
            OR EXISTS (SELECT 1 FROM department_work_order_movement issue JOIN department_work_order wo ON wo.id = issue.work_order_id
                JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
                    = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
                WHERE issue.id = NEW.issue_movement_id AND issue.direction = 'issue' AND issue.quality_status = 'good' AND issue.revoked_at IS NULL
                    AND wo.product_id = lot.product_id AND route.department_code = 'purchase' AND lot.frozen_issue_id IS NULL))) THEN
        RAISE EXCEPTION '出料与有效库存批次不匹配' USING ERRCODE = '23514';
    END IF;
    SELECT COALESCE(SUM(allocation.quantity), 0) INTO allocated FROM warehouse_allocation allocation
        LEFT JOIN warehouse_pick pick ON pick.id = allocation.pick_id
        LEFT JOIN department_work_order_movement issue ON issue.id = allocation.issue_movement_id
        WHERE allocation.lot_id = NEW.lot_id AND ((pick.id IS NOT NULL AND pick.revoked_at IS NULL)
            OR (issue.id IS NOT NULL AND issue.revoked_at IS NULL));
    SELECT COALESCE(SUM(reserved.quantity), 0) INTO other_reserved
        FROM handoff_stock_allocation reserved JOIN department_handoff_ticket ticket ON ticket.id = reserved.handoff_id
        WHERE reserved.lot_id = NEW.lot_id AND ticket.kind = 'warehouse' AND ticket.status = 'pending'
            AND NOT EXISTS (SELECT 1 FROM warehouse_pick pick WHERE pick.id = NEW.pick_id AND pick.request_id = ticket.request_id);
    IF allocated + other_reserved + NEW.quantity > lot_quantity THEN
        RAISE EXCEPTION '出料数量超过库存批次余额' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_warehouse_allocation BEFORE INSERT ON warehouse_allocation FOR EACH ROW EXECUTE FUNCTION validate_warehouse_allocation();

CREATE FUNCTION validate_warehouse_pick_total() RETURNS TRIGGER AS $$
DECLARE pick_id_value BIGINT; issue_id_value BIGINT; expected BIGINT; allocated NUMERIC;
BEGIN
    IF TG_TABLE_NAME = 'warehouse_pick' THEN pick_id_value := NEW.id;
    ELSIF TG_TABLE_NAME = 'department_work_order_movement' THEN
        IF NEW.direction <> 'issue' OR NOT EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
            ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
                = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
            WHERE wo.id = NEW.work_order_id AND route.department_code = 'purchase') THEN RETURN NEW; END IF;
        issue_id_value := NEW.id;
    ELSE pick_id_value := NEW.pick_id; issue_id_value := NEW.issue_movement_id;
    END IF;
    IF issue_id_value IS NOT NULL THEN
        SELECT quantity INTO expected FROM department_work_order_movement WHERE id = issue_id_value;
        SELECT COALESCE(SUM(quantity), 0) INTO allocated FROM warehouse_allocation WHERE issue_movement_id = issue_id_value;
    ELSE
        SELECT quantity INTO expected FROM warehouse_pick WHERE id = pick_id_value;
        SELECT COALESCE(SUM(quantity), 0) INTO allocated FROM warehouse_allocation WHERE pick_id = pick_id_value;
    END IF;
    IF expected IS DISTINCT FROM allocated THEN
        RAISE EXCEPTION '出料数量必须等于全部批次扣减数量' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER trg_purchase_issue_allocation_total AFTER INSERT ON department_work_order_movement
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_warehouse_pick_total();
CREATE CONSTRAINT TRIGGER trg_warehouse_pick_total AFTER INSERT ON warehouse_pick DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION validate_warehouse_pick_total();
CREATE CONSTRAINT TRIGGER trg_warehouse_allocation_total AFTER INSERT ON warehouse_allocation DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION validate_warehouse_pick_total();

CREATE FUNCTION validate_warehouse_movement() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.warehouse_pick_id IS NOT NULL THEN
        PERFORM id FROM warehouse_pick WHERE id = NEW.warehouse_pick_id FOR UPDATE;
        IF EXISTS (SELECT 1 FROM warehouse_pick WHERE id = NEW.warehouse_pick_id
            AND NEW.quantity < handoff_quantity) AND NEW.note !~ '[^[:space:]]' THEN
            RAISE EXCEPTION '到料数量小于仓库交接票数量，必须填写备注' USING ERRCODE = '23514';
        END IF;
    END IF;
    IF NEW.direction = 'issue' AND EXISTS (
        SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
        = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = NEW.work_order_id AND route.department_code IN ('warehouse', 'finished')
    ) THEN RAISE EXCEPTION '仓库及成品入库不能直接登记部门出料' USING ERRCODE = '23514';
    END IF;
    IF NEW.warehouse_pick_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM warehouse_pick pick JOIN department_work_order source ON source.id = pick.route_warehouse_order_id
        WHERE pick.id = NEW.warehouse_pick_id AND pick.revoked_at IS NULL AND pick.target_order_id = NEW.work_order_id
          AND NEW.quantity <= pick.handoff_quantity AND NEW.direction = 'receipt'
          AND NEW.input_material_node_id = source.material_node_id
    ) THEN RAISE EXCEPTION '仓库领料到料必须匹配对应领料单' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_warehouse_movement BEFORE INSERT ON department_work_order_movement FOR EACH ROW EXECUTE FUNCTION validate_warehouse_movement();

CREATE FUNCTION validate_qc_receipt_assignment() RETURNS TRIGGER AS $$
DECLARE available BIGINT; expected_order BIGINT;
BEGIN
    PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        WHERE wo.id = NEW.work_order_id FOR UPDATE OF plan;
    IF TG_TABLE_NAME = 'qc_receipt' THEN
        SELECT quantity, target_work_order_id INTO available, expected_order FROM department_handoff_ticket
            WHERE id = NEW.handoff_id AND target_department_code = 'qc' AND status = 'confirmed' FOR UPDATE;
        IF available IS NULL OR NEW.work_order_id <> expected_order OR NEW.quantity > available
            OR (NEW.quantity < available AND NEW.note !~ '[^[:space:]]') THEN
            RAISE EXCEPTION 'QC到料必须匹配有效交接单数量，少到料须备注' USING ERRCODE = '23514';
        END IF;
    ELSE
        SELECT quantity, work_order_id INTO available, expected_order FROM qc_receipt
            WHERE id = NEW.receipt_id AND revoked_at IS NULL FOR UPDATE;
        available := available - (SELECT COALESCE(sum(quantity), 0) FROM qc_assignment WHERE receipt_id = NEW.receipt_id AND revoked_at IS NULL);
        IF available IS NULL OR NEW.work_order_id <> expected_order OR NEW.quantity > available
            OR NOT EXISTS (SELECT 1 FROM qc_worker WHERE id = NEW.worker_id AND enabled AND name = NEW.worker_name) THEN
            RAISE EXCEPTION 'QC派工超出未派数量或工人无效' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_qc_receipt_validate BEFORE INSERT ON qc_receipt FOR EACH ROW EXECUTE FUNCTION validate_qc_receipt_assignment();
CREATE TRIGGER trg_qc_assignment_validate BEFORE INSERT ON qc_assignment FOR EACH ROW EXECUTE FUNCTION validate_qc_receipt_assignment();
CREATE TRIGGER trg_qc_receipt_initial BEFORE INSERT ON qc_receipt FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();
CREATE TRIGGER trg_qc_assignment_initial BEFORE INSERT ON qc_assignment FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();

CREATE FUNCTION validate_qc_inspection() RETURNS TRIGGER AS $$
DECLARE expected_quantity BIGINT;
BEGIN
    PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        WHERE wo.id = NEW.work_order_id FOR UPDATE OF plan;
    IF NOT EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
        = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = NEW.work_order_id AND route.department_code = 'qc') THEN
        RAISE EXCEPTION '质检记录必须归属QC工单' USING ERRCODE = '23514';
    END IF;
    IF NEW.source_ticket_id IS NOT NULL THEN
        SELECT ticket.quantity INTO expected_quantity FROM department_handoff_ticket ticket
            JOIN department_work_order_movement issue ON issue.id = ticket.issue_movement_id
            WHERE ticket.id = NEW.source_ticket_id AND ticket.target_work_order_id = NEW.work_order_id AND issue.revoked_at IS NULL;
        IF EXISTS (SELECT 1 FROM department_work_order_movement WHERE ticket_id = NEW.source_ticket_id AND revoked_at IS NULL) THEN
            RAISE EXCEPTION '此来料已登记到料' USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.source_pick_id IS NOT NULL THEN
        SELECT handoff_quantity INTO expected_quantity FROM warehouse_pick WHERE id = NEW.source_pick_id AND revoked_at IS NULL AND target_order_id = NEW.work_order_id;
    ELSE
        SELECT event.quantity INTO expected_quantity FROM qc_rework_event event
            JOIN qc_repair_case ticket ON ticket.id = event.ticket_id
            JOIN qc_inspection original ON original.id = ticket.inspection_id
            WHERE event.id = NEW.source_return_id AND event.revoked_at IS NULL AND original.revoked_at IS NULL AND event.action = 'return' AND original.work_order_id = NEW.work_order_id;
    END IF;
    SELECT assignment.quantity INTO expected_quantity FROM qc_assignment assignment
        JOIN qc_receipt receipt ON receipt.id = assignment.receipt_id
        JOIN department_handoff_ticket document ON document.id = receipt.handoff_id
        WHERE assignment.id = NEW.assignment_id AND assignment.revoked_at IS NULL AND receipt.revoked_at IS NULL
            AND assignment.work_order_id = NEW.work_order_id AND document.status = 'received'
            AND ((NEW.source_ticket_id = document.id AND document.kind = 'movement')
                OR NEW.source_pick_id = document.warehouse_pick_id OR NEW.source_return_id = document.rework_event_id);
    IF expected_quantity IS NULL OR NEW.good_quantity + NEW.scrap_quantity + NEW.rework_quantity + NEW.lost_quantity <> expected_quantity THEN
        RAISE EXCEPTION '质检分类数量必须等于来料数量' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_qc_inspection BEFORE INSERT ON qc_inspection
FOR EACH ROW EXECUTE FUNCTION validate_qc_inspection();

CREATE FUNCTION validate_qc_rework_event() RETURNS TRIGGER AS $$
DECLARE ticket_quantity BIGINT; received_quantity BIGINT; sent NUMERIC; returned NUMERIC; cleanup BOOLEAN;
BEGIN
    PERFORM plan.id FROM production_plan plan
        JOIN department_work_order wo ON wo.production_plan_id = plan.id
        JOIN qc_inspection inspection ON inspection.work_order_id = wo.id
        JOIN qc_repair_case ticket ON ticket.inspection_id = inspection.id
        WHERE ticket.id = NEW.ticket_id FOR UPDATE OF plan;
    SELECT inspection.rework_quantity INTO ticket_quantity FROM qc_repair_case ticket
        JOIN qc_inspection inspection ON inspection.id = ticket.inspection_id WHERE ticket.id = NEW.ticket_id AND inspection.revoked_at IS NULL;
    IF ticket_quantity IS NULL THEN
        RAISE EXCEPTION '原质检已撤回' USING ERRCODE = '23514';
    END IF;
    IF NEW.action = 'receive' THEN
        IF NEW.quantity > ticket_quantity THEN
            RAISE EXCEPTION '返修接收不能超过票面数量' USING ERRCODE = '23514';
        END IF;
        IF NEW.quantity < ticket_quantity AND NEW.note !~ '[^[:space:]]' THEN
            RAISE EXCEPTION '返修少收必须备注' USING ERRCODE = '23514';
        END IF;
    ELSE
        SELECT quantity INTO received_quantity FROM qc_rework_event WHERE ticket_id = NEW.ticket_id AND action = 'receive' AND revoked_at IS NULL;
        IF received_quantity IS NULL OR NEW.quantity <> received_quantity THEN
            RAISE EXCEPTION '返修回交总数必须等于实际接收数量' USING ERRCODE = '23514';
        END IF;
        IF EXISTS (SELECT 1 FROM qc_repair_case ticket JOIN qc_inspection inspection ON inspection.id = ticket.inspection_id
            WHERE ticket.id = NEW.ticket_id AND inspection.repair_department_code = 'outsource') THEN
            SELECT COALESCE(SUM(dispatch.quantity), 0) INTO sent FROM outsource_dispatch dispatch
                JOIN qc_rework_event receipt ON receipt.id = dispatch.rework_receipt_id
                WHERE receipt.ticket_id = NEW.ticket_id AND receipt.action = 'receive' AND receipt.revoked_at IS NULL AND dispatch.revoked_at IS NULL;
            SELECT COALESCE(SUM(arrival.quantity), 0) INTO returned FROM outsource_return arrival
                JOIN outsource_dispatch dispatch ON dispatch.id = arrival.dispatch_id
                JOIN qc_rework_event receipt ON receipt.id = dispatch.rework_receipt_id
                WHERE receipt.ticket_id = NEW.ticket_id AND receipt.action = 'receive' AND receipt.revoked_at IS NULL
                    AND dispatch.revoked_at IS NULL AND arrival.revoked_at IS NULL;
            SELECT plan.status = 'completed' OR item.freeze_note IS NOT NULL INTO cleanup FROM production_plan plan
                JOIN department_work_order wo ON wo.production_plan_id = plan.id
                JOIN production_plan_item item ON item.production_plan_id = wo.production_plan_id AND item.product_id = wo.product_id
                JOIN qc_inspection inspection ON inspection.work_order_id = wo.id
                JOIN qc_repair_case ticket ON ticket.inspection_id = inspection.id WHERE ticket.id = NEW.ticket_id;
            IF sent <> returned OR (NOT cleanup AND sent <> NEW.quantity) THEN
                RAISE EXCEPTION '请先登记厂商返修回料' USING ERRCODE = '23514';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_qc_rework_event BEFORE INSERT ON qc_rework_event
FOR EACH ROW EXECUTE FUNCTION validate_qc_rework_event();

CREATE FUNCTION validate_grinding_assignment() RETURNS TRIGGER AS $$
BEGIN
    PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        WHERE wo.id = NEW.work_order_id AND plan.status = 'confirmed' FOR UPDATE OF plan;
    IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = NEW.work_order_id AND route.department_code = 'grinding') THEN
        RAISE EXCEPTION '派工必须归属已确认的磨房工单' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_grinding_assignment BEFORE INSERT ON grinding_assignment
FOR EACH ROW EXECUTE FUNCTION validate_grinding_assignment();

CREATE FUNCTION validate_assignment_issue() RETURNS TRIGGER AS $$
DECLARE claimed BIGINT; issued NUMERIC;
BEGIN
    IF NEW.assignment_id IS NOT NULL THEN
        PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
            WHERE wo.id = NEW.work_order_id FOR UPDATE OF plan;
        SELECT quantity INTO claimed FROM grinding_assignment WHERE id = NEW.assignment_id
            AND work_order_id = NEW.work_order_id AND revoked_at IS NULL FOR UPDATE;
        SELECT COALESCE(SUM(quantity), 0) INTO issued FROM department_work_order_movement
            WHERE assignment_id = NEW.assignment_id AND revoked_at IS NULL;
        IF claimed IS NULL OR NEW.quantity + issued > claimed THEN
            RAISE EXCEPTION '派工出料必须属于有效派工且不超过剩余领料' USING ERRCODE = '23514';
        END IF;
        IF NEW.document_type = 'piecework' AND NOT EXISTS (SELECT 1 FROM grinding_assignment
            WHERE id = NEW.assignment_id AND (worker_id, process_id, worker_name, process_name)
                = (NEW.worker_id, NEW.process_id, NEW.worker_name, NEW.piecework_process)) THEN
            RAISE EXCEPTION '计件工人和工艺必须来自派工单' USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.document_type = 'piecework' THEN
        RAISE EXCEPTION '计件出料必须来自派工单' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_assignment_issue BEFORE INSERT ON department_work_order_movement
FOR EACH ROW EXECUTE FUNCTION validate_assignment_issue();

CREATE FUNCTION validate_qc_movement() RETURNS TRIGGER AS $$
DECLARE available NUMERIC; issued NUMERIC;
BEGIN
    IF EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
        = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = NEW.work_order_id AND route.department_code = 'qc') THEN
        PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
            WHERE wo.id = NEW.work_order_id FOR UPDATE OF plan;
        IF NEW.direction = 'receipt' THEN
            RAISE EXCEPTION 'QC来料必须登记质检' USING ERRCODE = '23514';
        END IF;
        IF NEW.quality_status = 'good' AND NEW.source_department_code IS NULL THEN
            RAISE EXCEPTION 'QC合格出料必须记录实际来料部门' USING ERRCODE = '23514';
        END IF;
        SELECT COALESCE(SUM(CASE WHEN NEW.quality_status = 'scrap' THEN scrap_quantity ELSE good_quantity END), 0)
            INTO available FROM qc_inspection WHERE work_order_id = NEW.work_order_id AND revoked_at IS NULL;
        SELECT COALESCE(SUM(quantity), 0) INTO issued FROM department_work_order_movement
            WHERE work_order_id = NEW.work_order_id AND direction = 'issue' AND revoked_at IS NULL AND quality_status = NEW.quality_status;
        IF NEW.quantity > available - issued THEN
            RAISE EXCEPTION 'QC出料不能超过对应合格/报废余量' USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.quality_status = 'scrap' THEN
        RAISE EXCEPTION '仅QC可以登记报废出料' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_qc_movement BEFORE INSERT ON department_work_order_movement
FOR EACH ROW EXECUTE FUNCTION validate_qc_movement();

CREATE FUNCTION enforce_plan_output_policy() RETURNS TRIGGER AS $$
DECLARE source_order BIGINT; plan_id BIGINT; plan_state TEXT; department TEXT; planned BIGINT;
        quantity BIGINT; target_department TEXT; cleanup BOOLEAN; used NUMERIC; pending NUMERIC;
        request UUID; document_id BIGINT;
BEGIN
    IF TG_TABLE_NAME = 'department_handoff_ticket' THEN
        IF NEW.kind = 'sales' OR NEW.status IN ('cancelled', 'revoked') THEN RETURN NEW; END IF;
        IF TG_OP = 'UPDATE' AND OLD.status <> 'pending' THEN RETURN NEW; END IF;
        source_order := NEW.work_order_id; request := NEW.request_id; document_id := NEW.id;
        quantity := NEW.quantity * NEW.source_units_per_item; target_department := NEW.target_department_code;
        cleanup := COALESCE((NEW.payload->'command'->>'freeze_to_warehouse')::BOOLEAN, FALSE)
            OR COALESCE(NEW.payload->'command'->>'quality_status', 'good') = 'scrap'
            OR NEW.payload->'command'->>'output_material_node_id' IS NOT NULL;
    ELSIF TG_TABLE_NAME = 'warehouse_pick' THEN
        source_order := NEW.route_warehouse_order_id; request := NEW.request_id; quantity := NEW.quantity; cleanup := FALSE;
    ELSE
        IF NEW.direction <> 'issue' THEN RETURN NEW; END IF;
        source_order := NEW.work_order_id; request := NEW.request_id; quantity := NEW.quantity;
        cleanup := NEW.freeze_to_warehouse OR NEW.quality_status = 'scrap' OR NEW.output_material_node_id IS NOT NULL;
        SELECT target_department_code INTO target_department FROM department_handoff_ticket WHERE request_id = request AND work_order_id = source_order;
    END IF;
    SELECT plan.id, plan.status, wo.plan_quantity, route.department_code INTO plan_id, plan_state, planned, department
        FROM department_work_order wo JOIN production_plan plan ON plan.id = wo.production_plan_id
        JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.product_id, wo.material_node_id, wo.department_node_id)
        WHERE wo.id = source_order FOR UPDATE OF plan;
    IF plan_state = 'completed' AND NOT cleanup AND COALESCE(target_department, '') NOT IN ('warehouse', 'finished') THEN
        RAISE EXCEPTION '计划完成后物料只能转入仓库' USING ERRCODE = '23514';
    END IF;
    IF cleanup OR plan_state = 'completed' THEN RETURN NEW; END IF;
    IF TG_TABLE_NAME = 'department_handoff_ticket' THEN
        IF NEW.status <> 'pending' OR NEW.kind NOT IN ('movement', 'warehouse') THEN RETURN NEW; END IF;
        IF NEW.kind = 'warehouse' AND department <> 'purchase' THEN RETURN NEW; END IF;
    ELSIF TG_TABLE_NAME = 'warehouse_pick' AND department <> 'purchase' THEN
        RETURN NEW;
    END IF;
    SELECT COALESCE(SUM(m.quantity), 0) INTO used FROM department_work_order_movement m
        WHERE m.work_order_id = source_order AND m.direction = 'issue' AND m.quality_status = 'good'
            AND NOT m.freeze_to_warehouse AND m.output_material_node_id IS NULL AND m.revoked_at IS NULL;
    IF department = 'purchase' THEN
        used := used + COALESCE((SELECT SUM(p.quantity) FROM warehouse_pick p WHERE p.route_warehouse_order_id = source_order AND p.revoked_at IS NULL), 0);
    END IF;
    SELECT COALESCE(SUM(d.quantity * d.source_units_per_item), 0) INTO pending FROM department_handoff_ticket d
        WHERE d.work_order_id = source_order AND (d.kind = 'movement' OR (department = 'purchase' AND d.kind = 'warehouse')) AND d.status = 'pending'
            AND d.request_id <> request AND (document_id IS NULL OR d.id <> document_id)
            AND NOT COALESCE((d.payload->'command'->>'freeze_to_warehouse')::BOOLEAN, FALSE)
            AND COALESCE(d.payload->'command'->>'quality_status', 'good') = 'good'
            AND d.payload->'command'->>'output_material_node_id' IS NULL;
    IF used + pending + quantity > planned THEN
        RAISE EXCEPTION '累计已出、待确认及本次数量不能超过工单计划数' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_plan_issue_limit BEFORE INSERT ON department_work_order_movement FOR EACH ROW EXECUTE FUNCTION enforce_plan_output_policy();
CREATE TRIGGER trg_plan_pick_limit BEFORE INSERT ON warehouse_pick FOR EACH ROW EXECUTE FUNCTION enforce_plan_output_policy();
CREATE TRIGGER trg_plan_handoff_limit BEFORE INSERT OR UPDATE OF status, quantity, target_department_code ON department_handoff_ticket FOR EACH ROW EXECUTE FUNCTION enforce_plan_output_policy();

CREATE FUNCTION validate_handoff_ticket() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.target_work_order_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM department_work_order source JOIN department_work_order target
            ON target.id = NEW.target_work_order_id
        WHERE source.id = NEW.work_order_id AND source.production_plan_id = target.production_plan_id
            AND source.product_id = target.product_id
    ) THEN
        RAISE EXCEPTION '交接单来源与目标必须属于同计划同产品' USING ERRCODE = '23514';
    END IF;
    IF NEW.issue_movement_id IS NULL OR NEW.target_work_order_id IS NULL THEN
        RETURN NEW;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM department_work_order_movement AS issue
        JOIN department_work_order AS source ON source.id = issue.work_order_id
        JOIN department_work_order AS target ON target.id = NEW.target_work_order_id
        WHERE issue.id = NEW.issue_movement_id AND issue.work_order_id = NEW.work_order_id AND issue.direction = 'issue' AND issue.quality_status = 'good' AND NOT issue.freeze_to_warehouse
            AND source.production_plan_id = target.production_plan_id AND source.product_id = target.product_id
            AND issue.quantity::numeric = NEW.quantity::numeric * NEW.source_units_per_item
            AND (NEW.source_units_per_item = 1 OR EXISTS (SELECT 1 FROM plan_product_route route
                WHERE (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
                    = (target.production_plan_id, target.product_id, target.material_node_id, target.department_node_id)
                    AND route.department_code = 'finished'))
    ) THEN
        RAISE EXCEPTION '交接票必须引用同计划的出料和目标工单' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_handoff_ticket BEFORE INSERT OR UPDATE OF issue_movement_id, target_work_order_id, quantity, source_units_per_item ON department_handoff_ticket
FOR EACH ROW EXECUTE FUNCTION validate_handoff_ticket();

CREATE FUNCTION validate_piecework_route() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.document_type = 'piecework' AND NOT EXISTS (
        SELECT 1 FROM department_handoff_ticket ticket
        JOIN department_work_order source ON source.id = NEW.work_order_id
        JOIN department_work_order target ON target.id = ticket.target_work_order_id
        JOIN plan_product_route sr ON (sr.production_plan_id, sr.product_id, sr.material_node_id, sr.department_node_id)
            = (source.production_plan_id, source.product_id, source.material_node_id, source.department_node_id)
        JOIN plan_product_route tr ON (tr.production_plan_id, tr.product_id, tr.material_node_id, tr.department_node_id)
            = (target.production_plan_id, target.product_id, target.material_node_id, target.department_node_id)
        WHERE ticket.issue_movement_id = NEW.id AND sr.department_code = 'grinding' AND tr.department_code = 'qc'
    ) THEN RAISE EXCEPTION '计件单仅允许磨房向QC交接' USING ERRCODE = '23514';
    END IF;
    IF NEW.assignment_id IS NOT NULL AND NEW.document_type <> 'piecework' AND EXISTS (
        SELECT 1 FROM department_handoff_ticket ticket JOIN department_work_order target ON target.id = ticket.target_work_order_id
        JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
            = (target.production_plan_id, target.product_id, target.material_node_id, target.department_node_id)
        WHERE ticket.issue_movement_id = NEW.id AND route.department_code = 'qc'
    ) THEN RAISE EXCEPTION '派工交QC必须记录派工工人计件信息' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER trg_piecework_route AFTER INSERT ON department_work_order_movement
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_piecework_route();

CREATE FUNCTION validate_movement_receipt_link() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM department_work_order_movement AS issue
        JOIN department_work_order_movement AS receipt ON receipt.work_order_id = issue.work_order_id
        WHERE issue.id = NEW.issue_movement_id AND receipt.id = NEW.receipt_movement_id
            AND issue.direction = 'issue' AND receipt.direction = 'receipt'
    ) THEN
        RAISE EXCEPTION '出料只能关联本工单到料' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_movement_receipt_link BEFORE INSERT ON department_movement_receipt_link
FOR EACH ROW EXECUTE FUNCTION validate_movement_receipt_link();

CREATE FUNCTION validate_ticket_receipt() RETURNS TRIGGER AS $$
DECLARE
    issue_quantity BIGINT;
BEGIN
    IF NEW.receipt_source = 'ticket' THEN
        SELECT ticket.quantity INTO issue_quantity
        FROM department_handoff_ticket AS ticket
        JOIN department_work_order_movement AS issue ON issue.id = ticket.issue_movement_id
        WHERE ticket.id = NEW.ticket_id AND ticket.status = 'confirmed' FOR UPDATE OF ticket;
        IF NOT FOUND THEN
            RAISE EXCEPTION '交接票不存在' USING ERRCODE = '23514';
        END IF;
        IF NEW.quantity < issue_quantity AND NEW.note !~ '[^[:space:]]' THEN
            RAISE EXCEPTION '登记到料数量小于交接票数量，必须填写备注' USING ERRCODE = '23514';
        END IF;
        IF EXISTS (SELECT 1 FROM department_work_order_movement WHERE ticket_id = NEW.ticket_id AND revoked_at IS NULL) THEN
            RAISE EXCEPTION '此交接票已登记到料，不能再次登记' USING ERRCODE = '23514';
        END IF;
        IF NEW.quantity > issue_quantity THEN
            RAISE EXCEPTION '交接到料不能超过上游出料数量' USING ERRCODE = '23514';
        END IF;
    END IF;
    IF NEW.receipt_source = 'ticket' AND NOT EXISTS (
        SELECT 1 FROM department_handoff_ticket AS ticket
        JOIN department_work_order_movement AS issue ON issue.id = ticket.issue_movement_id
        JOIN department_work_order AS source ON source.id = issue.work_order_id
        WHERE ticket.id = NEW.ticket_id AND ticket.target_work_order_id = NEW.work_order_id
            AND issue.revoked_at IS NULL AND source.material_node_id = NEW.input_material_node_id
    ) THEN
        RAISE EXCEPTION '到料必须引用发给本工单的交接票及来源物料' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_ticket_receipt BEFORE INSERT ON department_work_order_movement
FOR EACH ROW EXECUTE FUNCTION validate_ticket_receipt();

CREATE FUNCTION protect_department_movement_history() RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND TG_TABLE_NAME IN ('department_work_order_movement', 'qc_inspection',
        'qc_rework_event', 'qc_receipt', 'qc_assignment', 'warehouse_lot', 'warehouse_pick', 'outsource_dispatch', 'outsource_return', 'purchase_order', 'purchase_receipt', 'grinding_assignment') THEN
        IF (to_jsonb(OLD)->>'revoked_at') IS NULL AND (to_jsonb(NEW)->>'revoked_at') IS NOT NULL
            AND (to_jsonb(NEW)->>'revoked_by') IS NOT NULL
            AND (to_jsonb(NEW)->>'revoke_reason') ~ '[^[:space:]]'
            AND (to_jsonb(NEW) - ARRAY['revoked_at', 'revoked_by', 'revoke_reason'])
                = (to_jsonb(OLD) - ARRAY['revoked_at', 'revoked_by', 'revoke_reason']) THEN
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION '到料和出料流水不能修改或删除' USING ERRCODE = '23514';
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_grinding_assignment_immutable BEFORE UPDATE OR DELETE ON grinding_assignment
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_grinding_assignment_no_truncate BEFORE TRUNCATE ON grinding_assignment
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_purchase_order_immutable BEFORE UPDATE OR DELETE ON purchase_order
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_purchase_order_no_truncate BEFORE TRUNCATE ON purchase_order
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_purchase_receipt_immutable BEFORE UPDATE OR DELETE ON purchase_receipt
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_purchase_receipt_no_truncate BEFORE TRUNCATE ON purchase_receipt
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_outsource_dispatch_immutable BEFORE UPDATE OR DELETE ON outsource_dispatch
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_outsource_dispatch_no_truncate BEFORE TRUNCATE ON outsource_dispatch
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_outsource_return_immutable BEFORE UPDATE OR DELETE ON outsource_return
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_outsource_return_no_truncate BEFORE TRUNCATE ON outsource_return
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_qc_inspection_immutable BEFORE UPDATE OR DELETE ON qc_inspection
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_inspection_no_truncate BEFORE TRUNCATE ON qc_inspection
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_repair_case_immutable BEFORE UPDATE OR DELETE ON qc_repair_case
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_repair_case_no_truncate BEFORE TRUNCATE ON qc_repair_case
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_rework_event_immutable BEFORE UPDATE OR DELETE ON qc_rework_event
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_rework_event_no_truncate BEFORE TRUNCATE ON qc_rework_event
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_warehouse_lot_immutable BEFORE UPDATE OR DELETE ON warehouse_lot
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_warehouse_lot_no_truncate BEFORE TRUNCATE ON warehouse_lot
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_warehouse_pick_immutable BEFORE UPDATE OR DELETE ON warehouse_pick
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_warehouse_pick_no_truncate BEFORE TRUNCATE ON warehouse_pick
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_warehouse_allocation_immutable BEFORE UPDATE OR DELETE ON warehouse_allocation
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_warehouse_allocation_no_truncate BEFORE TRUNCATE ON warehouse_allocation
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_department_movement_immutable
BEFORE UPDATE OR DELETE ON department_work_order_movement
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_department_movement_no_truncate
BEFORE TRUNCATE ON department_work_order_movement
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE FUNCTION protect_handoff_document() RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status IN ('pending', 'cancelled') THEN RETURN OLD; END IF;
        RAISE EXCEPTION '已确认交接单不得删除' USING ERRCODE = '23514';
    END IF;
    IF (to_jsonb(NEW) - ARRAY['status', 'revision', 'confirmed_at', 'confirmed_by', 'received_at', 'received_by', 'issue_movement_id', 'warehouse_pick_id', 'rework_event_id']) IS DISTINCT FROM
        (to_jsonb(OLD) - ARRAY['status', 'revision', 'confirmed_at', 'confirmed_by', 'received_at', 'received_by', 'issue_movement_id', 'warehouse_pick_id', 'rework_event_id']) THEN
        RAISE EXCEPTION '交接单原始请求及派生票面不可修改，请取消后重新创建' USING ERRCODE = '23514';
    END IF;
    IF OLD.kind = 'sales' AND OLD.status <> 'pending' AND NEW IS DISTINCT FROM OLD THEN
        RAISE EXCEPTION '销售出库完成或取消后不能修改' USING ERRCODE = '23514';
    END IF;
    IF OLD.status <> 'pending' AND
        (to_jsonb(NEW) - ARRAY['status', 'revision', 'received_at', 'received_by']) IS DISTINCT FROM
        (to_jsonb(OLD) - ARRAY['status', 'revision', 'received_at', 'received_by']) THEN
        RAISE EXCEPTION '已确认交接单内容不得修改' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE FUNCTION validate_handoff_stock_allocation() RETURNS TRIGGER AS $$
DECLARE ticket department_handoff_ticket%ROWTYPE; lot warehouse_lot%ROWTYPE;
    occupied NUMERIC; order_limit INT;
BEGIN
    SELECT * INTO ticket FROM department_handoff_ticket WHERE id = NEW.handoff_id FOR UPDATE;
    IF ticket.status IS DISTINCT FROM 'pending' OR ticket.kind NOT IN ('sales', 'warehouse')
        OR NEW.customer_order_id IS DISTINCT FROM ticket.customer_order_id THEN
        RAISE EXCEPTION '仅待确认库存交接单可分配库存' USING ERRCODE = '23514';
    END IF;
    IF ticket.kind = 'sales' THEN
        PERFORM id FROM customer_order WHERE id = ticket.customer_order_id FOR UPDATE;
    END IF;
    SELECT * INTO lot FROM warehouse_lot WHERE id = NEW.lot_id AND revoked_at IS NULL FOR UPDATE;
    IF lot.id IS NULL
        OR (lot.receipt_movement_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM department_work_order_movement
            WHERE id = lot.receipt_movement_id AND revoked_at IS NULL))
        OR (lot.purchase_receipt_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM purchase_receipt
            WHERE id = lot.purchase_receipt_id AND revoked_at IS NULL))
        OR (lot.frozen_issue_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM department_work_order_movement
            WHERE id = lot.frozen_issue_id AND revoked_at IS NULL))
        OR (lot.cleanup_handoff_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM department_handoff_ticket
            WHERE id = lot.cleanup_handoff_id AND status = 'received')) THEN
        RAISE EXCEPTION '交接单必须使用有效库存' USING ERRCODE = '23514';
    END IF;
    IF ticket.kind = 'sales' THEN
        SELECT order_quantity INTO order_limit FROM customer_order_item
            WHERE order_id = ticket.customer_order_id AND product_id = lot.product_id AND version = lot.version;
        IF order_limit IS NULL OR lot.stock_location <> 'finished' THEN
            RAISE EXCEPTION '销售出库须使用订单同产品同版本成品' USING ERRCODE = '23514';
        END IF;
        SELECT COALESCE(SUM(a.quantity), 0) INTO occupied FROM handoff_stock_allocation a
            JOIN department_handoff_ticket d ON d.id = a.handoff_id
            WHERE d.customer_order_id = ticket.customer_order_id AND a.product_id = NEW.product_id
                AND d.status IN ('pending', 'received');
        IF occupied + NEW.quantity > order_limit THEN
            RAISE EXCEPTION '销售待出与已出数量不能超过订单数' USING ERRCODE = '23514';
        END IF;
    ELSIF lot.stock_location <> 'transit'
        OR lot.material_key IS DISTINCT FROM ticket.payload->'command'->>'material_key'
        OR ((ticket.payload->'command'->>'frozen_lot_id')::BIGINT IS NOT NULL
            AND lot.id <> (ticket.payload->'command'->>'frozen_lot_id')::BIGINT)
        OR NOT EXISTS (SELECT 1 FROM department_work_order source
            JOIN plan_product_route route ON (route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id)
                = (source.production_plan_id, source.product_id, source.material_node_id, source.department_node_id)
            WHERE source.id = ticket.work_order_id AND source.product_id = lot.product_id
                AND (route.department_code IN ('warehouse', 'purchase') OR route.department_code = lot.completed_department_code)) THEN
        RAISE EXCEPTION '交接单与半成品库存来源不匹配' USING ERRCODE = '23514';
    END IF;
    SELECT COALESCE(SUM(a.quantity), 0) INTO occupied FROM handoff_stock_allocation a
        JOIN department_handoff_ticket d ON d.id = a.handoff_id WHERE a.lot_id = lot.id
            AND (d.status = 'pending' OR (d.kind = 'sales' AND d.status = 'received'));
    occupied := occupied + COALESCE((SELECT SUM(a.quantity) FROM warehouse_allocation a
        LEFT JOIN warehouse_pick pick ON pick.id = a.pick_id
        LEFT JOIN department_work_order_movement issue ON issue.id = a.issue_movement_id
        WHERE a.lot_id = lot.id AND ((pick.id IS NOT NULL AND pick.revoked_at IS NULL)
            OR (issue.id IS NOT NULL AND issue.revoked_at IS NULL))), 0);
    IF occupied + NEW.quantity > lot.quantity THEN
        RAISE EXCEPTION '交接单分配数量超过库存批次余额' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_handoff_stock_allocation BEFORE INSERT ON handoff_stock_allocation
FOR EACH ROW EXECUTE FUNCTION validate_handoff_stock_allocation();

CREATE FUNCTION validate_handoff_stock_total() RETURNS TRIGGER AS $$
DECLARE document_id BIGINT; expected NUMERIC; allocated NUMERIC;
BEGIN
    IF TG_TABLE_NAME = 'department_handoff_ticket' THEN document_id := NEW.id;
    ELSIF TG_OP = 'DELETE' THEN document_id := OLD.handoff_id;
    ELSE document_id := NEW.handoff_id;
    END IF;
    SELECT quantity::numeric * source_units_per_item INTO expected FROM department_handoff_ticket
        WHERE id = document_id AND kind IN ('warehouse', 'sales');
    IF expected IS NULL THEN RETURN NULL; END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION '交接单库存分配明细不能删除' USING ERRCODE = '23514';
    END IF;
    SELECT COALESCE(SUM(quantity), 0) INTO allocated FROM handoff_stock_allocation WHERE handoff_id = document_id;
    IF allocated <> expected THEN
        RAISE EXCEPTION '交接数量必须等于全部库存分配明细之和' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER trg_handoff_stock_total AFTER INSERT ON department_handoff_ticket
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_handoff_stock_total();
CREATE CONSTRAINT TRIGGER trg_handoff_stock_allocation_total AFTER INSERT OR DELETE ON handoff_stock_allocation
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_handoff_stock_total();
CREATE TRIGGER trg_handoff_stock_allocation_immutable BEFORE UPDATE ON handoff_stock_allocation
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_handoff_stock_allocation_no_truncate BEFORE TRUNCATE ON handoff_stock_allocation
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_handoff_immutable BEFORE UPDATE OR DELETE ON department_handoff_ticket
FOR EACH ROW EXECUTE FUNCTION protect_handoff_document();
CREATE TRIGGER trg_handoff_no_truncate BEFORE TRUNCATE ON department_handoff_ticket
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE FUNCTION require_operation_handoff() RETURNS TRIGGER AS $$
BEGIN
    IF TG_TABLE_NAME = 'department_work_order_movement' THEN
        IF NEW.direction <> 'issue' THEN RETURN NEW; END IF;
        IF EXISTS (SELECT 1 FROM department_handoff_ticket d WHERE d.issue_movement_id = NEW.id
            AND d.work_order_id = NEW.work_order_id AND NEW.quantity::numeric = d.quantity::numeric * d.source_units_per_item
            AND d.status IN ('confirmed', 'received')) THEN RETURN NEW; END IF;
    ELSIF TG_TABLE_NAME = 'warehouse_pick' THEN
        IF EXISTS (SELECT 1 FROM department_handoff_ticket d WHERE d.warehouse_pick_id = NEW.id
            AND d.target_work_order_id = NEW.target_order_id AND d.work_order_id = NEW.route_warehouse_order_id
            AND d.quantity = NEW.handoff_quantity AND d.source_units_per_item = NEW.source_units_per_item
            AND d.status IN ('confirmed', 'received')) THEN RETURN NEW; END IF;
    ELSIF TG_TABLE_NAME = 'qc_rework_event' THEN
        IF NEW.action <> 'return' THEN RETURN NEW; END IF;
        IF EXISTS (SELECT 1 FROM department_handoff_ticket d WHERE d.rework_event_id = NEW.id
            AND d.quantity = NEW.quantity AND d.status IN ('confirmed', 'received')) THEN RETURN NEW; END IF;
    ELSIF TG_TABLE_NAME = 'qc_repair_case' THEN
        IF EXISTS (SELECT 1 FROM department_handoff_ticket d JOIN qc_inspection i ON i.id = NEW.inspection_id
            WHERE d.repair_case_id = NEW.id AND d.work_order_id = i.work_order_id AND d.quantity = i.rework_quantity
            AND (d.target_department_code = i.repair_department_code OR d.target_department_code = 'warehouse') AND d.status IN ('confirmed', 'received')) THEN RETURN NEW; END IF;
    END IF;
    RAISE EXCEPTION '物料交出事实必须关联同一张已确认交接单' USING ERRCODE = '23514';
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER trg_issue_handoff AFTER INSERT ON department_work_order_movement
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_operation_handoff();
CREATE CONSTRAINT TRIGGER trg_pick_handoff AFTER INSERT ON warehouse_pick
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_operation_handoff();
CREATE CONSTRAINT TRIGGER trg_rework_handoff AFTER INSERT ON qc_rework_event
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_operation_handoff();
CREATE CONSTRAINT TRIGGER trg_repair_handoff AFTER INSERT ON qc_repair_case
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_operation_handoff();
CREATE TRIGGER trg_qc_receipt_immutable BEFORE UPDATE OR DELETE ON qc_receipt FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_receipt_no_truncate BEFORE TRUNCATE ON qc_receipt FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_assignment_immutable BEFORE UPDATE OR DELETE ON qc_assignment FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_qc_assignment_no_truncate BEFORE TRUNCATE ON qc_assignment FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_receipt_link_immutable BEFORE UPDATE OR DELETE ON department_movement_receipt_link
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();
CREATE TRIGGER trg_receipt_link_no_truncate BEFORE TRUNCATE ON department_movement_receipt_link
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE FUNCTION protect_recorded_department_work_order() RETURNS TRIGGER AS $$
BEGIN
    IF ROW(NEW.production_plan_id, NEW.product_id, NEW.material_node_id, NEW.department_node_id)
        IS DISTINCT FROM ROW(OLD.production_plan_id, OLD.product_id, OLD.material_node_id, OLD.department_node_id)
        AND (EXISTS (SELECT 1 FROM department_work_order_movement WHERE work_order_id = OLD.id)
             OR EXISTS (SELECT 1 FROM qc_inspection WHERE work_order_id = OLD.id)
             OR EXISTS (SELECT 1 FROM purchase_order WHERE work_order_id = OLD.id)
             OR EXISTS (SELECT 1 FROM grinding_assignment WHERE work_order_id = OLD.id)) THEN
        RAISE EXCEPTION '已有流水或质检记录，不能修改工单来源' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_recorded_department_work_order
BEFORE UPDATE ON department_work_order
FOR EACH ROW EXECUTE FUNCTION protect_recorded_department_work_order();

-- 表约束补充

ALTER TABLE product
ADD CONSTRAINT fk_product_current_version
FOREIGN KEY (id, version)
REFERENCES product_version(product_id, version)
DEFERRABLE INITIALLY DEFERRED;

-- 通用更新时间函数

CREATE FUNCTION set_updated_at() RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = clock_timestamp();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 更新时间触发器

CREATE TRIGGER trg_product_updated_at
BEFORE UPDATE ON product
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_customer_updated_at
BEFORE UPDATE ON customer
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_product_bom_updated_at
BEFORE UPDATE ON product_bom
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_product_process_flow_updated_at
BEFORE UPDATE ON product_process_flow
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_production_plan_updated_at
BEFORE UPDATE ON production_plan
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- 查询索引

CREATE INDEX idx_customer_name_trgm
    ON customer USING GIN (customer_name gin_trgm_ops);

CREATE INDEX idx_product_customer ON product(customer_id);

CREATE INDEX idx_product_product_name_trgm
    ON product USING GIN (product_name gin_trgm_ops);

CREATE INDEX idx_product_factory_code_trgm
    ON product USING GIN (factory_code gin_trgm_ops);

CREATE INDEX idx_product_customer_code_trgm
    ON product USING GIN (customer_code gin_trgm_ops);

CREATE INDEX idx_product_bom_part_name_trgm
    ON product_bom USING GIN (part_name gin_trgm_ops);

CREATE INDEX idx_product_bom_part_no_trgm
    ON product_bom USING GIN (part_no gin_trgm_ops);

CREATE INDEX idx_product_updated ON product(updated_at DESC, id DESC);

CREATE INDEX idx_product_bom_product ON product_bom(product_id, sort_order);

CREATE INDEX idx_production_plan_status ON production_plan(status, id);

CREATE INDEX idx_production_plan_customer ON production_plan(customer_id);

CREATE INDEX idx_production_plan_updated ON production_plan(updated_at DESC, id DESC);

CREATE INDEX idx_user_sessions_expires_at ON user_sessions(expires_at);

CREATE INDEX idx_user_sessions_user ON user_sessions(user_id);

-- 初始化数据：基础资料及可删除的开发示例

INSERT INTO production_department (code, name) VALUES
('stamp', '冲压部'), ('cnc', 'CNC部'), ('grinding', '磨房'),
('outsource', '委外部'), ('vibration', '震机部'), ('laser', '激光部'), ('assembly', '装配部'),
('purchase', '外购部'), ('finished', '成品入库'), ('qc', 'QC部'), ('warehouse', '仓库部');

INSERT INTO users (
    username, password, is_system, role, permissions
) VALUES
(
    'engineering', '1', FALSE, 'engineer',
    'engineering:product:view,engineering:product:add,engineering:product:edit'
),
(
    'business', '1', FALSE, 'business', 'order:view,order:add,sales:view,sales:add'
),
(
    'pmc', '1', FALSE, 'planner',
    'plan:view,plan:add,plan:edit,plan:confirm,plan:cancel'
);

INSERT INTO users (username, password, is_system, role, department_code, permissions)
SELECT code, '1', FALSE, 'production', code, 'department:work-order:view,department:work-order:operate'
FROM production_department;

INSERT INTO customer (customer_name) VALUES ('Celine');

-- 工程示例包含 Z8737、Z8738 和下方的 Z8739。
INSERT INTO product (customer_id, product_name, factory_code, customer_code, version)
SELECT customer.id, 'L24.4 椭圆搭扣', 'Z8737', 'FIG6850', 1
FROM customer
WHERE customer.customer_name = 'Celine';

INSERT INTO product_version (product_id, version, value)
SELECT id, 1, 'V1' FROM product WHERE factory_code = 'Z8737';

INSERT INTO product_bom (product_id, product_version, part_name, part_no, pcs, remark, sort_order)
SELECT product.id, 1, component.part_name, component.part_no, 1, NULL, component.sort_order
FROM product
CROSS JOIN (VALUES
    ('主体', 'Z8737-01', 1),
    ('过桥', 'Z8737-02', 2),
    ('冬菇头', 'Z8737-03', 3)
) AS component(part_name, part_no, sort_order)
WHERE product.factory_code = 'Z8737';

-- 三配件先经过独立仓库与QC，再在激光汇合；装配体经过QC、共享仓库及委外后复检。
INSERT INTO product_process_flow (product_id, product_version, flow_json)
SELECT product.id, 1, jsonb_build_object(
    'schema_version', 8,
    'nodes', jsonb_build_array(
        jsonb_build_object('id', 'part-body', 'type', 'part', 'x', 0, 'y', 0,
            'label', body.part_no || ' · ' || body.part_name, 'bom_item_id', body.id),
        jsonb_build_object('id', 'stamp-body', 'type', 'department', 'x', 500, 'y', 0,
            'label', '冲压部', 'department_code', 'stamp'),
        jsonb_build_object('id', 'warehouse-body', 'type', 'department', 'x', 1000, 'y', 0,
            'label', '仓库部', 'department_code', 'warehouse'),
        jsonb_build_object('id', 'cnc-body', 'type', 'department', 'x', 1500, 'y', 0,
            'label', 'CNC部', 'department_code', 'cnc'),
        jsonb_build_object('id', 'grinding-body-before', 'type', 'department', 'x', 2000, 'y', 0,
            'label', '磨房', 'department_code', 'grinding'),
        jsonb_build_object('id', 'qc-body', 'type', 'department', 'x', 2500, 'y', 0,
            'label', 'QC部', 'department_code', 'qc'),
        jsonb_build_object('id', 'part-bridge', 'type', 'part', 'x', 0, 'y', 500,
            'label', bridge.part_no || ' · ' || bridge.part_name, 'bom_item_id', bridge.id),
        jsonb_build_object('id', 'stamp-bridge', 'type', 'department', 'x', 500, 'y', 500,
            'label', '冲压部', 'department_code', 'stamp'),
        jsonb_build_object('id', 'warehouse-bridge', 'type', 'department', 'x', 1000, 'y', 500,
            'label', '仓库部', 'department_code', 'warehouse'),
        jsonb_build_object('id', 'cnc-bridge', 'type', 'department', 'x', 1500, 'y', 500,
            'label', 'CNC部', 'department_code', 'cnc'),
        jsonb_build_object('id', 'grinding-bridge', 'type', 'department', 'x', 2000, 'y', 500,
            'label', '磨房', 'department_code', 'grinding'),
        jsonb_build_object('id', 'qc-bridge', 'type', 'department', 'x', 2500, 'y', 500,
            'label', 'QC部', 'department_code', 'qc'),
        jsonb_build_object('id', 'part-head', 'type', 'part', 'x', 0, 'y', 1000,
            'label', head.part_no || ' · ' || head.part_name, 'bom_item_id', head.id),
        jsonb_build_object('id', 'purchase-head', 'type', 'department', 'x', 500, 'y', 1000,
            'label', '外购部', 'department_code', 'purchase'),
        jsonb_build_object('id', 'warehouse-head', 'type', 'department', 'x', 1000, 'y', 1000,
            'label', '仓库部', 'department_code', 'warehouse'),
        jsonb_build_object('id', 'grinding-head', 'type', 'department', 'x', 1500, 'y', 1000,
            'label', '磨房', 'department_code', 'grinding'),
        jsonb_build_object('id', 'qc-head', 'type', 'department', 'x', 2500, 'y', 1000,
            'label', 'QC部', 'department_code', 'qc'),
        jsonb_build_object('id', 'laser-merge', 'type', 'department', 'x', 3000, 'y', 500,
            'label', '激光部', 'department_code', 'laser'),
        jsonb_build_object('id', 'grinding-assembly', 'type', 'department', 'x', 3500, 'y', 500,
            'label', '磨房', 'department_code', 'grinding'),
        jsonb_build_object('id', 'vibration-next', 'type', 'department', 'x', 4000, 'y', 500,
            'label', '震机部', 'department_code', 'vibration'),
        jsonb_build_object('id', 'qc-assembly-before-warehouse', 'type', 'department', 'x', 4500, 'y', 500,
            'label', 'QC部', 'department_code', 'qc'),
        jsonb_build_object('id', 'warehouse-assembly', 'type', 'department', 'x', 5000, 'y', 500,
            'label', '仓库部', 'department_code', 'warehouse'),
        jsonb_build_object('id', 'outsource-next', 'type', 'department', 'x', 5500, 'y', 500,
            'label', '委外部', 'department_code', 'outsource'),
        jsonb_build_object('id', 'qc-assembly-after-outsource', 'type', 'department', 'x', 6000, 'y', 500,
            'label', 'QC部', 'department_code', 'qc'),
        jsonb_build_object('id', 'finished-end', 'type', 'department', 'x', 6500, 'y', 500,
            'label', '成品入库', 'department_code', 'finished')
    ),
    'edges', jsonb_build_array(
        jsonb_build_object('id', 'line-1', 'edge_type', 'polyline',
            'source_node_id', 'part-body', 'target_node_id', 'stamp-body'),
        jsonb_build_object('id', 'line-2', 'edge_type', 'polyline',
            'source_node_id', 'stamp-body', 'target_node_id', 'warehouse-body'),
        jsonb_build_object('id', 'line-3', 'edge_type', 'polyline',
            'source_node_id', 'warehouse-body', 'target_node_id', 'cnc-body'),
        jsonb_build_object('id', 'line-4', 'edge_type', 'polyline',
            'source_node_id', 'cnc-body', 'target_node_id', 'grinding-body-before'),
        jsonb_build_object('id', 'line-5', 'edge_type', 'polyline',
            'source_node_id', 'grinding-body-before', 'target_node_id', 'qc-body'),
        jsonb_build_object('id', 'line-6', 'edge_type', 'polyline',
            'source_node_id', 'qc-body', 'target_node_id', 'laser-merge'),
        jsonb_build_object('id', 'line-7', 'edge_type', 'polyline',
            'source_node_id', 'part-bridge', 'target_node_id', 'stamp-bridge'),
        jsonb_build_object('id', 'line-8', 'edge_type', 'polyline',
            'source_node_id', 'stamp-bridge', 'target_node_id', 'warehouse-bridge'),
        jsonb_build_object('id', 'line-9', 'edge_type', 'polyline',
            'source_node_id', 'warehouse-bridge', 'target_node_id', 'cnc-bridge'),
        jsonb_build_object('id', 'line-10', 'edge_type', 'polyline',
            'source_node_id', 'cnc-bridge', 'target_node_id', 'grinding-bridge'),
        jsonb_build_object('id', 'line-11', 'edge_type', 'polyline',
            'source_node_id', 'grinding-bridge', 'target_node_id', 'qc-bridge'),
        jsonb_build_object('id', 'line-12', 'edge_type', 'polyline',
            'source_node_id', 'qc-bridge', 'target_node_id', 'laser-merge'),
        jsonb_build_object('id', 'line-13', 'edge_type', 'polyline',
            'source_node_id', 'part-head', 'target_node_id', 'purchase-head'),
        jsonb_build_object('id', 'line-14', 'edge_type', 'polyline',
            'source_node_id', 'purchase-head', 'target_node_id', 'warehouse-head'),
        jsonb_build_object('id', 'line-15', 'edge_type', 'polyline',
            'source_node_id', 'warehouse-head', 'target_node_id', 'grinding-head'),
        jsonb_build_object('id', 'line-16', 'edge_type', 'polyline',
            'source_node_id', 'grinding-head', 'target_node_id', 'qc-head'),
        jsonb_build_object('id', 'line-17', 'edge_type', 'polyline',
            'source_node_id', 'qc-head', 'target_node_id', 'laser-merge'),
        jsonb_build_object('id', 'line-18', 'edge_type', 'polyline',
            'source_node_id', 'laser-merge', 'target_node_id', 'grinding-assembly'),
        jsonb_build_object('id', 'line-19', 'edge_type', 'polyline',
            'source_node_id', 'grinding-assembly', 'target_node_id', 'vibration-next'),
        jsonb_build_object('id', 'line-20', 'edge_type', 'polyline',
            'source_node_id', 'vibration-next', 'target_node_id', 'qc-assembly-before-warehouse'),
        jsonb_build_object('id', 'line-21', 'edge_type', 'polyline',
            'source_node_id', 'qc-assembly-before-warehouse', 'target_node_id', 'warehouse-assembly'),
        jsonb_build_object('id', 'line-22', 'edge_type', 'polyline',
            'source_node_id', 'warehouse-assembly', 'target_node_id', 'outsource-next'),
        jsonb_build_object('id', 'line-23', 'edge_type', 'polyline',
            'source_node_id', 'outsource-next', 'target_node_id', 'qc-assembly-after-outsource'),
        jsonb_build_object('id', 'line-24', 'edge_type', 'polyline',
            'source_node_id', 'qc-assembly-after-outsource', 'target_node_id', 'finished-end')
    )
)
FROM product
JOIN product_bom AS body ON body.product_id = product.id
    AND body.product_version = 1 AND body.part_no = 'Z8737-01'
JOIN product_bom AS bridge ON bridge.product_id = product.id
    AND bridge.product_version = 1 AND bridge.part_no = 'Z8737-02'
JOIN product_bom AS head ON head.product_id = product.id
    AND head.product_version = 1 AND head.part_no = 'Z8737-03'
WHERE product.factory_code = 'Z8737';

-- 当前路线投影：汇合前14项配件安排，激光起8项装配体安排。
INSERT INTO product_department_route (product_id, material_node_id, department_node_id, department_code)
SELECT product.id, route.material_node_id, route.department_node_id, route.department_code
FROM product
CROSS JOIN (VALUES
    ('part-body', 'stamp-body', 'stamp'),
    ('part-body', 'warehouse-body', 'warehouse'),
    ('part-body', 'cnc-body', 'cnc'),
    ('part-body', 'grinding-body-before', 'grinding'),
    ('part-body', 'qc-body', 'qc'),
    ('part-bridge', 'stamp-bridge', 'stamp'),
    ('part-bridge', 'warehouse-bridge', 'warehouse'),
    ('part-bridge', 'cnc-bridge', 'cnc'),
    ('part-bridge', 'grinding-bridge', 'grinding'),
    ('part-bridge', 'qc-bridge', 'qc'),
    ('part-head', 'purchase-head', 'purchase'),
    ('part-head', 'warehouse-head', 'warehouse'),
    ('part-head', 'grinding-head', 'grinding'),
    ('part-head', 'qc-head', 'qc'),
    ('laser-merge', 'laser-merge', 'laser'),
    ('laser-merge', 'grinding-assembly', 'grinding'),
    ('laser-merge', 'vibration-next', 'vibration'),
    ('laser-merge', 'qc-assembly-before-warehouse', 'qc'),
    ('laser-merge', 'warehouse-assembly', 'warehouse'),
    ('laser-merge', 'outsource-next', 'outsource'),
    ('laser-merge', 'qc-assembly-after-outsource', 'qc'),
    ('laser-merge', 'finished-end', 'finished')
) AS route(material_node_id, department_node_id, department_code)
WHERE product.factory_code = 'Z8737';

INSERT INTO product_route_component (product_id, material_node_id, department_node_id, product_bom_id)
SELECT route.product_id, route.material_node_id, route.department_node_id, part.id
FROM product_department_route AS route
JOIN product_bom AS part ON part.product_id = route.product_id AND part.product_version = 1
WHERE (route.material_node_id = 'part-body' AND part.part_no = 'Z8737-01')
    OR (route.material_node_id = 'part-bridge' AND part.part_no = 'Z8737-02')
    OR (route.material_node_id = 'part-head' AND part.part_no = 'Z8737-03')
    OR route.material_node_id = 'laser-merge';

-- Z8738：面盖、底座先激光汇合，再与连接环在装配部二次汇合。
INSERT INTO product (customer_id, product_name, factory_code, customer_code, version)
SELECT id, '双段装配搭扣', 'Z8738', 'DEMO-Z8738', 1
FROM customer WHERE customer_name = 'Celine';

INSERT INTO product_version (product_id, version, value)
SELECT id, 1, 'V1' FROM product WHERE factory_code = 'Z8738';

INSERT INTO product_bom (product_id, product_version, part_name, part_no, pcs, remark, sort_order)
SELECT product.id, 1, component.part_name, component.part_no, 1, NULL, component.sort_order
FROM product
CROSS JOIN (VALUES
    ('面盖', 'Z8738-01', 1),
    ('底座', 'Z8738-02', 2),
    ('连接环', 'Z8738-03', 3)
) AS component(part_name, part_no, sort_order)
WHERE product.factory_code = 'Z8738';

INSERT INTO product_process_flow (product_id, product_version, flow_json)
SELECT product.id, 1, jsonb_build_object(
    'schema_version', 8,
    'nodes', jsonb_build_array(
        jsonb_build_object('id', 'part-cover', 'type', 'part', 'x', 0, 'y', 0,
            'label', cover.part_no || ' · ' || cover.part_name, 'bom_item_id', cover.id),
        jsonb_build_object('id', 'part-base', 'type', 'part', 'x', 0, 'y', 500,
            'label', base.part_no || ' · ' || base.part_name, 'bom_item_id', base.id),
        jsonb_build_object('id', 'part-ring', 'type', 'part', 'x', 0, 'y', 1000,
            'label', ring.part_no || ' · ' || ring.part_name, 'bom_item_id', ring.id),
        jsonb_build_object('id', 'stamp-cover', 'type', 'department', 'x', 500, 'y', 0,
            'label', '冲压部', 'department_code', 'stamp'),
        jsonb_build_object('id', 'stamp-base', 'type', 'department', 'x', 500, 'y', 500,
            'label', '冲压部', 'department_code', 'stamp'),
        jsonb_build_object('id', 'purchase-ring', 'type', 'department', 'x', 500, 'y', 1000,
            'label', '外购部', 'department_code', 'purchase'),
        jsonb_build_object('id', 'laser-primary', 'type', 'department', 'x', 1000, 'y', 250,
            'label', '激光部', 'department_code', 'laser'),
        jsonb_build_object('id', 'assembly-final', 'type', 'department', 'x', 1500, 'y', 500,
            'label', '装配部', 'department_code', 'assembly'),
        jsonb_build_object('id', 'finished-final', 'type', 'department', 'x', 2000, 'y', 500,
            'label', '成品入库', 'department_code', 'finished')
    ),
    'edges', jsonb_build_array(
        jsonb_build_object('id', 'line-1', 'edge_type', 'polyline',
            'source_node_id', 'part-cover', 'target_node_id', 'stamp-cover'),
        jsonb_build_object('id', 'line-2', 'edge_type', 'polyline',
            'source_node_id', 'stamp-cover', 'target_node_id', 'laser-primary'),
        jsonb_build_object('id', 'line-3', 'edge_type', 'polyline',
            'source_node_id', 'part-base', 'target_node_id', 'stamp-base'),
        jsonb_build_object('id', 'line-4', 'edge_type', 'polyline',
            'source_node_id', 'stamp-base', 'target_node_id', 'laser-primary'),
        jsonb_build_object('id', 'line-5', 'edge_type', 'polyline',
            'source_node_id', 'part-ring', 'target_node_id', 'purchase-ring'),
        jsonb_build_object('id', 'line-6', 'edge_type', 'polyline',
            'source_node_id', 'purchase-ring', 'target_node_id', 'assembly-final'),
        jsonb_build_object('id', 'line-7', 'edge_type', 'polyline',
            'source_node_id', 'laser-primary', 'target_node_id', 'assembly-final'),
        jsonb_build_object('id', 'line-8', 'edge_type', 'polyline',
            'source_node_id', 'assembly-final', 'target_node_id', 'finished-final')
    )
)
FROM product
JOIN product_bom AS cover ON cover.product_id = product.id
    AND cover.product_version = 1 AND cover.part_no = 'Z8738-01'
JOIN product_bom AS base ON base.product_id = product.id
    AND base.product_version = 1 AND base.part_no = 'Z8738-02'
JOIN product_bom AS ring ON ring.product_id = product.id
    AND ring.product_version = 1 AND ring.part_no = 'Z8738-03'
WHERE product.factory_code = 'Z8738';

INSERT INTO product_department_route (product_id, material_node_id, department_node_id, department_code)
SELECT product.id, route.material_node_id, route.department_node_id, route.department_code
FROM product
CROSS JOIN (VALUES
    ('part-cover', 'stamp-cover', 'stamp'),
    ('part-base', 'stamp-base', 'stamp'),
    ('part-ring', 'purchase-ring', 'purchase'),
    ('laser-primary', 'laser-primary', 'laser'),
    ('assembly-final', 'assembly-final', 'assembly'),
    ('assembly-final', 'finished-final', 'finished')
) AS route(material_node_id, department_node_id, department_code)
WHERE product.factory_code = 'Z8738';

INSERT INTO product_route_component (product_id, material_node_id, department_node_id, product_bom_id)
SELECT route.product_id, route.material_node_id, route.department_node_id, part.id
FROM product_department_route AS route
JOIN product AS product ON product.id = route.product_id
JOIN product_bom AS part ON part.product_id = route.product_id AND part.product_version = 1
WHERE product.factory_code = 'Z8738' AND (
    (route.material_node_id = 'part-cover' AND part.part_no = 'Z8738-01')
    OR (route.material_node_id = 'part-base' AND part.part_no = 'Z8738-02')
    OR (route.material_node_id = 'part-ring' AND part.part_no = 'Z8738-03')
    OR (route.material_node_id = 'laser-primary' AND part.part_no IN ('Z8738-01', 'Z8738-02'))
    OR route.material_node_id = 'assembly-final'
);

-- Z8737 客户订单示例。
INSERT INTO customer_order (customer_id, order_no, order_date, delivery_date)
SELECT customer.id, seed.order_no, DATE '2026-11-18', DATE '2026-12-18' FROM customer
CROSS JOIN (VALUES ('ORDER-Z8737-0001'), ('ORDER-Z8737-0002')) AS seed(order_no)
WHERE customer.customer_name = 'Celine';

INSERT INTO customer_order_item (order_id, product_id, customer_id, order_quantity, product_name, factory_code, version, version_value)
SELECT co.id, p.id, p.customer_id, 1000, p.product_name, p.factory_code, version.version, version.value
FROM customer_order co JOIN product p ON p.customer_id = co.customer_id
JOIN product_version version ON version.product_id = p.id AND version.version = p.version
ON CONFLICT (order_id, product_id) DO NOTHING;

-- Z8739：工程产品示例，三路物料在装配部汇合。
INSERT INTO product (customer_id, product_name, factory_code, customer_code, version)
SELECT id, '三配件装配搭扣', 'Z8739', 'DEMO-Z8739', 1 FROM customer WHERE customer_name = 'Celine';

INSERT INTO product_version (product_id, version, value)
SELECT id, 1, 'V1' FROM product WHERE factory_code = 'Z8739';

INSERT INTO product_bom (product_id, product_version, part_name, part_no, pcs, sort_order)
SELECT product.id, 1, component.name, component.number, 1, component.position
FROM product CROSS JOIN (VALUES
    ('主体', 'Z8739-01', 1), ('过桥', 'Z8739-02', 2), ('冬菇头', 'Z8739-03', 3)
) AS component(name, number, position) WHERE product.factory_code = 'Z8739';

WITH nodes AS (
    SELECT product.id AS product_id, jsonb_build_object('id', part.node_id, 'type', 'part',
        'x', 0, 'y', part.y, 'label', bom.part_no || ' · ' || bom.part_name, 'bom_item_id', bom.id) AS node
    FROM product JOIN product_bom bom ON bom.product_id = product.id AND bom.product_version = 1
    JOIN (VALUES ('part-body', 'Z8739-01', 0), ('part-bridge', 'Z8739-02', 400),
        ('part-head', 'Z8739-03', 800)) AS part(node_id, part_no, y) ON part.part_no = bom.part_no
    WHERE product.factory_code = 'Z8739'
    UNION ALL
    SELECT product.id, jsonb_build_object('id', department.node_id, 'type', 'department',
        'x', department.x, 'y', department.y, 'label', department.label, 'department_code', department.code)
    FROM product CROSS JOIN (VALUES
        ('purchase-body', 'purchase', '外购部', 400, 0),
        ('qc-body', 'qc', 'QC部', 800, 0),
        ('warehouse-body', 'warehouse', '仓库部', 1200, 0),
        ('stamp-bridge', 'stamp', '冲压部', 400, 400),
        ('grinding-bridge', 'grinding', '磨房', 800, 400),
        ('qc-bridge', 'qc', 'QC部', 1200, 400),
        ('stamp-head', 'stamp', '冲压部', 400, 800),
        ('plating-head', 'outsource', '外发电镀', 800, 800),
        ('qc-head', 'qc', 'QC部', 1200, 800),
        ('assembly-final', 'assembly', '装配部', 1600, 400),
        ('finished-final', 'finished', '成品入库', 2000, 400)
    ) AS department(node_id, code, label, x, y) WHERE product.factory_code = 'Z8739'
), edges AS (
    SELECT jsonb_agg(jsonb_build_object('id', 'edge-' || source || '-' || target,
        'edge_type', 'polyline', 'source_node_id', source, 'target_node_id', target)
        ORDER BY source, target) AS data
    FROM (VALUES
        ('part-body', 'purchase-body'), ('purchase-body', 'qc-body'), ('qc-body', 'warehouse-body'),
        ('warehouse-body', 'assembly-final'), ('part-bridge', 'stamp-bridge'),
        ('stamp-bridge', 'grinding-bridge'), ('grinding-bridge', 'qc-bridge'),
        ('qc-bridge', 'assembly-final'), ('part-head', 'stamp-head'),
        ('stamp-head', 'plating-head'), ('plating-head', 'qc-head'),
        ('qc-head', 'assembly-final'), ('assembly-final', 'finished-final')
    ) AS edge(source, target)
)
INSERT INTO product_process_flow (product_id, product_version, flow_json)
SELECT nodes.product_id, 1, jsonb_build_object('schema_version', 8,
    'nodes', jsonb_agg(nodes.node ORDER BY nodes.node->>'id'), 'edges', edges.data)
FROM nodes CROSS JOIN edges GROUP BY nodes.product_id, edges.data;

INSERT INTO product_department_route (product_id, material_node_id, department_node_id, department_code)
SELECT product.id, route.material, route.node, route.code FROM product CROSS JOIN (VALUES
    ('part-body', 'purchase-body', 'purchase'), ('part-body', 'qc-body', 'qc'),
    ('part-body', 'warehouse-body', 'warehouse'), ('part-bridge', 'stamp-bridge', 'stamp'),
    ('part-bridge', 'grinding-bridge', 'grinding'), ('part-bridge', 'qc-bridge', 'qc'),
    ('part-head', 'stamp-head', 'stamp'), ('part-head', 'plating-head', 'outsource'),
    ('part-head', 'qc-head', 'qc'), ('assembly-final', 'assembly-final', 'assembly'),
    ('assembly-final', 'finished-final', 'finished')
) AS route(material, node, code) WHERE product.factory_code = 'Z8739';

INSERT INTO product_route_component (product_id, material_node_id, department_node_id, product_bom_id)
SELECT route.product_id, route.material_node_id, route.department_node_id, bom.id
FROM product_department_route route JOIN product ON product.id = route.product_id
JOIN product_bom bom ON bom.product_id = product.id AND bom.product_version = 1
WHERE product.factory_code = 'Z8739' AND (
    (route.material_node_id = 'part-body' AND bom.part_no = 'Z8739-01')
    OR (route.material_node_id = 'part-bridge' AND bom.part_no = 'Z8739-02')
    OR (route.material_node_id = 'part-head' AND bom.part_no = 'Z8739-03')
    OR route.material_node_id = 'assembly-final'
);

INSERT INTO customer_order (customer_id, order_no, order_date, delivery_date)
SELECT id, 'ORDER-Z8739-0001', DATE '2026-11-20', DATE '2026-12-20' FROM customer WHERE customer_name = 'Celine';

INSERT INTO customer_order_item (order_id, product_id, customer_id, order_quantity, product_name, factory_code, version, version_value)
SELECT co.id, p.id, p.customer_id, 1000, p.product_name, p.factory_code, version.version, version.value
FROM customer_order co JOIN product p ON p.customer_id = co.customer_id
JOIN product_version version ON version.product_id = p.id AND version.version = p.version
ON CONFLICT (order_id, product_id) DO NOTHING;

-- Celine 的 Z8739 订单生产计划，预置已确认的版本引用和部门工单。
DO $$
DECLARE
    source_order RECORD;
    seed_plan_id BIGINT;
BEGIN
    SELECT co.id AS order_id, co.customer_id, item.product_id, item.version
    INTO STRICT source_order
    FROM customer_order co
    JOIN customer ON customer.id = co.customer_id
    JOIN customer_order_item item ON item.order_id = co.id
    WHERE co.order_no = 'ORDER-Z8739-0001' AND customer.customer_name = 'Celine'
        AND item.factory_code = 'Z8739';

    INSERT INTO production_plan (kind, customer_order_id, customer_id, plan_no, status, confirmed_at, confirmed_by)
    VALUES ('order', source_order.order_id, source_order.customer_id, 'PL-Z8739-0001', 'confirmed', CURRENT_TIMESTAMP, 'pmc')
    RETURNING id INTO seed_plan_id;

    INSERT INTO production_plan_item (production_plan_id, customer_order_id, product_id, customer_id,
        plan_quantity, version)
    VALUES (seed_plan_id, source_order.order_id, source_order.product_id, source_order.customer_id,
        1000, source_order.version);

    INSERT INTO plan_product_route (production_plan_id, product_id, material_node_id, department_node_id,
        department_code, part_no, part_name, unit_requirement)
    SELECT seed_plan_id, route.product_id, route.material_node_id, route.department_node_id, route.department_code,
        string_agg(bom.part_no, ' + ' ORDER BY bom.part_no),
        CASE WHEN count(*) > 1 THEN '（' || string_agg(bom.part_name, '+' ORDER BY bom.part_no) || '）装配体'
            ELSE min(bom.part_name) END,
        CASE WHEN count(*) > 1 THEN 1 ELSE min(bom.pcs) END
    FROM product_department_route route
    JOIN product_route_component component USING (product_id, material_node_id, department_node_id)
    JOIN product_bom bom ON bom.id = component.product_bom_id AND bom.product_version = source_order.version
    WHERE route.product_id = source_order.product_id
    GROUP BY route.product_id, route.material_node_id, route.department_node_id, route.department_code;

    INSERT INTO department_work_order (production_plan_id, product_id, material_node_id, department_node_id, plan_quantity)
    SELECT route.production_plan_id, route.product_id, route.material_node_id, route.department_node_id,
        CASE WHEN route.department_code = 'finished' THEN item.plan_quantity ELSE item.plan_quantity * route.unit_requirement END
    FROM plan_product_route route
    JOIN production_plan_item item USING (production_plan_id, product_id)
    WHERE route.production_plan_id = seed_plan_id;
END;
$$;

CREATE TABLE material_request (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    work_order_id BIGINT NOT NULL REFERENCES department_work_order(id) ON DELETE CASCADE,
    warehouse_order_id BIGINT NOT NULL REFERENCES department_work_order(id) ON DELETE CASCADE,
    stock_group JSONB NOT NULL,
    quantity BIGINT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    revision INTEGER NOT NULL DEFAULT 1,
    request_id UUID NOT NULL,
    actor_user_id BIGINT NOT NULL REFERENCES users(id),
    department_code TEXT NOT NULL REFERENCES production_department(code),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    handled_at TIMESTAMPTZ,
    handled_by BIGINT REFERENCES users(id),
    handling_note TEXT NOT NULL DEFAULT '',
    handoff_id BIGINT REFERENCES department_handoff_ticket(id),
    CONSTRAINT ck_material_request_status CHECK (status IN ('pending', 'ticketed', 'rejected', 'cancelled')),
    CONSTRAINT ck_material_request_quantity CHECK (quantity > 0 AND quantity <= 9007199254740991),
    CONSTRAINT ck_material_request_revision CHECK (revision > 0),
    CONSTRAINT ck_material_request_stock_group CHECK (jsonb_typeof(stock_group) = 'object' AND stock_group ? 'key'),
    CONSTRAINT ck_material_request_handoff CHECK ((status = 'ticketed') = (handoff_id IS NOT NULL)),
    CONSTRAINT ck_material_request_handled CHECK ((status = 'pending' AND handled_at IS NULL AND handled_by IS NULL) OR (status <> 'pending' AND handled_at IS NOT NULL AND handled_by IS NOT NULL)),
    CONSTRAINT uq_material_request_uuid UNIQUE (request_id),
    CONSTRAINT uq_material_request_handoff UNIQUE (handoff_id)
);
CREATE INDEX idx_material_request_status ON material_request(status, id);
CREATE INDEX idx_material_request_order ON material_request(work_order_id, status);

COMMIT;

