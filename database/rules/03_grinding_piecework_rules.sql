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
