CREATE FUNCTION validate_purchase_order() RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM department_work_order wo JOIN plan_product_route route
        ON (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.plan_item_id, wo.material_node_id, wo.department_node_id)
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
        ON (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.plan_item_id, wo.material_node_id, wo.department_node_id)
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
            (route.production_plan_id, route.plan_item_id, route.material_node_id, route.department_node_id)
            = (wo.production_plan_id, wo.plan_item_id, wo.material_node_id, wo.department_node_id)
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
