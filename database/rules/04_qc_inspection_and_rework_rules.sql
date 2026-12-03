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
    IF NEW.source_ticket_id IS NOT NULL AND EXISTS (
        SELECT 1 FROM department_work_order_movement WHERE ticket_id = NEW.source_ticket_id AND revoked_at IS NULL
    ) THEN
        RAISE EXCEPTION '此来料已登记到料' USING ERRCODE = '23514';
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
