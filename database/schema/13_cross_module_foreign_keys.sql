ALTER TABLE department_work_order_movement ADD CONSTRAINT fk_department_movement_warehouse_pick FOREIGN KEY (warehouse_pick_id) REFERENCES warehouse_pick(id);

ALTER TABLE qc_inspection ADD CONSTRAINT fk_qc_inspection_pick FOREIGN KEY (source_pick_id) REFERENCES warehouse_pick(id);

ALTER TABLE warehouse_lot ADD CONSTRAINT fk_warehouse_lot_purchase_receipt FOREIGN KEY (purchase_receipt_id) REFERENCES purchase_receipt(id);

ALTER TABLE department_handoff_ticket ADD CONSTRAINT fk_handoff_warehouse
    FOREIGN KEY (warehouse_pick_id) REFERENCES warehouse_pick(id);

ALTER TABLE department_handoff_ticket ADD CONSTRAINT fk_handoff_rework
    FOREIGN KEY (rework_event_id) REFERENCES qc_rework_event(id);

ALTER TABLE department_handoff_ticket ADD CONSTRAINT fk_handoff_repair
    FOREIGN KEY (repair_case_id) REFERENCES qc_repair_case(id);
