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

CREATE TRIGGER trg_qc_receipt_initial BEFORE INSERT ON qc_receipt FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();

CREATE TRIGGER trg_qc_assignment_initial BEFORE INSERT ON qc_assignment FOR EACH ROW EXECUTE FUNCTION validate_operation_initial_state();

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

CREATE TRIGGER trg_handoff_stock_allocation_immutable BEFORE UPDATE ON handoff_stock_allocation
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_handoff_stock_allocation_no_truncate BEFORE TRUNCATE ON handoff_stock_allocation
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_handoff_immutable BEFORE UPDATE OR DELETE ON department_handoff_ticket
FOR EACH ROW EXECUTE FUNCTION protect_handoff_document();

CREATE TRIGGER trg_handoff_no_truncate BEFORE TRUNCATE ON department_handoff_ticket
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_qc_receipt_immutable BEFORE UPDATE OR DELETE ON qc_receipt FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_qc_receipt_no_truncate BEFORE TRUNCATE ON qc_receipt FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_qc_assignment_immutable BEFORE UPDATE OR DELETE ON qc_assignment FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_qc_assignment_no_truncate BEFORE TRUNCATE ON qc_assignment FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_receipt_link_immutable BEFORE UPDATE OR DELETE ON department_movement_receipt_link
FOR EACH ROW EXECUTE FUNCTION protect_department_movement_history();

CREATE TRIGGER trg_receipt_link_no_truncate BEFORE TRUNCATE ON department_movement_receipt_link
FOR EACH STATEMENT EXECUTE FUNCTION protect_department_movement_history();
