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

CREATE FUNCTION prevent_warehouse_allocation_overflow() RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM (SELECT DISTINCT pick_id FROM new_warehouse_allocations WHERE pick_id IS NOT NULL) affected
        JOIN warehouse_pick pick ON pick.id = affected.pick_id
        JOIN warehouse_allocation allocation ON allocation.pick_id = pick.id
        GROUP BY pick.id, pick.quantity
        HAVING SUM(allocation.quantity) > pick.quantity
        UNION ALL
        SELECT 1
        FROM (SELECT DISTINCT issue_movement_id FROM new_warehouse_allocations WHERE issue_movement_id IS NOT NULL) affected
        JOIN department_work_order_movement issue ON issue.id = affected.issue_movement_id
        JOIN warehouse_allocation allocation ON allocation.issue_movement_id = issue.id
        GROUP BY issue.id, issue.quantity
        HAVING SUM(allocation.quantity) > issue.quantity
    ) THEN
        RAISE EXCEPTION '出料数量必须等于全部批次扣减数量' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_warehouse_allocation_limit AFTER INSERT ON warehouse_allocation
REFERENCING NEW TABLE AS new_warehouse_allocations FOR EACH STATEMENT
EXECUTE FUNCTION prevent_warehouse_allocation_overflow();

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

CREATE FUNCTION prevent_handoff_stock_overallocation() RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM (SELECT DISTINCT handoff_id FROM new_stock_allocations) affected
        JOIN department_handoff_ticket document ON document.id = affected.handoff_id
        JOIN handoff_stock_allocation allocation ON allocation.handoff_id = document.id
        GROUP BY document.id, document.quantity, document.source_units_per_item
        HAVING SUM(allocation.quantity) > document.quantity::numeric * document.source_units_per_item
    ) THEN
        RAISE EXCEPTION '交接数量必须等于全部库存分配明细之和' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

-- New documents still check exact equality at commit; positive, immutable allocations can only increase the sum.
CREATE TRIGGER trg_handoff_stock_allocation_limit AFTER INSERT ON handoff_stock_allocation
REFERENCING NEW TABLE AS new_stock_allocations FOR EACH STATEMENT
EXECUTE FUNCTION prevent_handoff_stock_overallocation();

CREATE CONSTRAINT TRIGGER trg_handoff_stock_allocation_total AFTER DELETE ON handoff_stock_allocation
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_handoff_stock_total();
