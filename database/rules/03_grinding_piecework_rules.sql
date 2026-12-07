CREATE FUNCTION validate_workshop_assignment() RETURNS TRIGGER AS $$
BEGIN
    PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
        WHERE wo.id = NEW.work_order_id AND (plan.status = 'confirmed' OR (plan.status = 'completed' AND NEW.qc_receipt_id IS NOT NULL)) FOR UPDATE OF plan;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.plan_item_id, wo.material_node_id, wo.department_node_id)
        JOIN production_execution_target target ON target.code = route.execution_target_code
        JOIN production_workshop shop ON shop.code = NEW.workshop_code AND shop.department_code = target.department_code
        WHERE wo.id = NEW.work_order_id AND shop.enabled
          AND target.operation_code IN ('stamp', 'cnc', 'grinding', 'vibration', 'qc')
          AND ((target.operation_code = 'qc') = (NEW.qc_receipt_id IS NOT NULL))
          AND CASE WHEN target.workshop_code IS NOT NULL THEN target.workshop_code = shop.code
                   WHEN target.group_code IS NOT NULL THEN target.group_code = shop.group_code
                   ELSE shop.kind = 'workshop' END
    ) THEN
        RAISE EXCEPTION '派工必须属于工序任务的有效车间' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM workshop_worker WHERE id = NEW.worker_id AND workshop_code = NEW.workshop_code AND enabled AND name = NEW.worker_name)
       OR NOT EXISTS (SELECT 1 FROM workshop_process WHERE id = NEW.process_id AND workshop_code = NEW.workshop_code AND enabled AND name = NEW.process_name) THEN
        RAISE EXCEPTION '工人和工艺必须属于派工车间且已启用' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validate_workshop_assignment BEFORE INSERT ON workshop_assignment
FOR EACH ROW EXECUTE FUNCTION validate_workshop_assignment();

CREATE FUNCTION validate_assignment_issue() RETURNS TRIGGER AS $$
DECLARE claimed BIGINT; issued NUMERIC;
BEGIN
    IF NEW.assignment_id IS NOT NULL THEN
        PERFORM plan.id FROM production_plan plan JOIN department_work_order wo ON wo.production_plan_id = plan.id
            WHERE wo.id = NEW.work_order_id FOR UPDATE OF plan;
        SELECT quantity INTO claimed FROM workshop_assignment WHERE id = NEW.assignment_id
            AND work_order_id = NEW.work_order_id AND qc_receipt_id IS NULL AND revoked_at IS NULL FOR UPDATE;
        SELECT COALESCE(SUM(quantity), 0) INTO issued FROM department_work_order_movement
            WHERE assignment_id = NEW.assignment_id AND revoked_at IS NULL;
        IF claimed IS NULL OR NEW.quantity + issued > claimed THEN
            RAISE EXCEPTION '派工出料必须属于有效派工且不超过剩余领料' USING ERRCODE = '23514';
        END IF;
        IF NEW.document_type = 'piecework' AND NOT EXISTS (SELECT 1 FROM workshop_assignment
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

CREATE FUNCTION validate_piecework_route() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.document_type = 'piecework' AND NOT EXISTS (
        SELECT 1 FROM department_handoff_ticket ticket
        JOIN department_work_order source ON source.id = NEW.work_order_id
        JOIN department_work_order target ON target.id = ticket.target_work_order_id
        JOIN plan_product_route sr ON (sr.production_plan_id, sr.plan_item_id, sr.material_node_id, sr.department_node_id)
            = (source.production_plan_id, source.plan_item_id, source.material_node_id, source.department_node_id)
        JOIN plan_product_route tr ON (tr.production_plan_id, tr.plan_item_id, tr.material_node_id, tr.department_node_id)
            = (target.production_plan_id, target.plan_item_id, target.material_node_id, target.department_node_id)
        WHERE ticket.issue_movement_id = NEW.id AND sr.department_code = 'grinding' AND tr.department_code = 'qc'
    ) THEN RAISE EXCEPTION '计件单仅允许磨房向QC交接' USING ERRCODE = '23514';
    END IF;
    IF NEW.assignment_id IS NOT NULL AND NEW.document_type <> 'piecework' AND EXISTS (
        SELECT 1 FROM department_handoff_ticket ticket JOIN department_work_order target ON target.id = ticket.target_work_order_id
        JOIN plan_product_route route ON (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
            = (target.production_plan_id, target.plan_item_id, target.material_node_id, target.department_node_id)
        WHERE ticket.issue_movement_id = NEW.id AND route.department_code = 'qc'
          AND EXISTS (SELECT 1 FROM department_work_order source JOIN plan_product_route origin
            ON (origin.production_plan_id, origin.plan_item_id, origin.material_node_id, origin.department_node_id)
              = (source.production_plan_id, source.plan_item_id, source.material_node_id, source.department_node_id)
            WHERE source.id = NEW.work_order_id AND origin.department_code = 'grinding')
    ) THEN RAISE EXCEPTION '派工交QC必须记录派工工人计件信息' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER trg_piecework_route AFTER INSERT ON department_work_order_movement
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_piecework_route();
