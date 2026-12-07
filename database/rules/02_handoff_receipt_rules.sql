CREATE FUNCTION validate_handoff_ticket() RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' AND NEW.kind = 'sales' THEN
        RAISE EXCEPTION '销售出库暂未接入新版订单明细' USING ERRCODE = '23514';
    END IF;
    IF NEW.target_work_order_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM department_work_order source JOIN department_work_order target
            ON target.id = NEW.target_work_order_id
        WHERE source.id = NEW.work_order_id AND source.production_plan_id = target.production_plan_id
            AND source.plan_item_id = target.plan_item_id
    ) THEN
        RAISE EXCEPTION '交接单来源与目标必须属于同一计划明细' USING ERRCODE = '23514';
    END IF;
    IF NEW.issue_movement_id IS NULL OR NEW.target_work_order_id IS NULL THEN
        RETURN NEW;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM department_work_order_movement AS issue
        JOIN department_work_order AS source ON source.id = issue.work_order_id
        JOIN department_work_order AS target ON target.id = NEW.target_work_order_id
        WHERE issue.id = NEW.issue_movement_id AND issue.work_order_id = NEW.work_order_id AND issue.direction = 'issue' AND issue.quality_status = 'good' AND NOT issue.freeze_to_warehouse
            AND source.production_plan_id = target.production_plan_id AND source.plan_item_id = target.plan_item_id
            AND issue.quantity::numeric = NEW.quantity::numeric * NEW.source_units_per_item
            AND (NEW.source_units_per_item = 1 OR EXISTS (SELECT 1 FROM plan_product_route route
                WHERE (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
                    = (target.production_plan_id, target.plan_item_id, target.material_node_id, target.department_node_id)
                    AND route.department_code = 'finished'))
    ) THEN
        RAISE EXCEPTION '交接票必须引用同计划的出料和目标工单' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validate_handoff_ticket BEFORE INSERT OR UPDATE OF issue_movement_id, target_work_order_id, quantity, source_units_per_item ON department_handoff_ticket
FOR EACH ROW EXECUTE FUNCTION validate_handoff_ticket();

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
