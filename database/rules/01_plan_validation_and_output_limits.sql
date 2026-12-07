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
        JOIN plan_product_route route ON (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.plan_item_id, wo.material_node_id, wo.department_node_id)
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
    SELECT COALESCE(SUM(m.quantity), 0)
        + CASE WHEN department = 'purchase' THEN COALESCE((SELECT SUM(p.quantity) FROM warehouse_pick p
              WHERE p.route_warehouse_order_id = source_order AND p.revoked_at IS NULL), 0) ELSE 0 END
        INTO used FROM department_work_order_movement m
        WHERE m.work_order_id = source_order AND m.direction = 'issue' AND m.quality_status = 'good'
            AND NOT m.freeze_to_warehouse AND m.output_material_node_id IS NULL AND m.revoked_at IS NULL;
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

CREATE FUNCTION protect_recorded_department_work_order() RETURNS TRIGGER AS $$
BEGIN
    IF ROW(NEW.production_plan_id, NEW.plan_item_id, NEW.material_node_id, NEW.department_node_id)
        IS DISTINCT FROM ROW(OLD.production_plan_id, OLD.plan_item_id, OLD.material_node_id, OLD.department_node_id)
        AND (EXISTS (SELECT 1 FROM department_work_order_movement WHERE work_order_id = OLD.id)
             OR EXISTS (SELECT 1 FROM qc_inspection WHERE work_order_id = OLD.id)
             OR EXISTS (SELECT 1 FROM purchase_order WHERE work_order_id = OLD.id)
             OR EXISTS (SELECT 1 FROM workshop_assignment WHERE work_order_id = OLD.id)) THEN
        RAISE EXCEPTION '已有流水或质检记录，不能修改工单来源' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_recorded_department_work_order
BEFORE UPDATE ON department_work_order
FOR EACH ROW EXECUTE FUNCTION protect_recorded_department_work_order();
