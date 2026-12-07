INSERT INTO production_department (code, name) VALUES
('stamp', '冲压部'), ('machining', '机加部'), ('surface', '表面处理部'),
('assembly', '组装部'), ('qc', '品质部'), ('outsource', '委外部'), ('warehouse', '仓库部');

INSERT INTO production_operation (code, department_code, name) VALUES
('stamp', 'stamp', '冲压部'), ('nc', 'machining', 'NC'), ('drill', 'machining', '钻床'),
('cnc', 'machining', 'CNC部'), ('grinding', 'surface', '磨房'), ('vibration', 'surface', '震机部'),
('laser', 'assembly', '激光部'), ('assembly', 'assembly', '装配部'),
('outsource', 'outsource', '委外部'), ('purchase', 'warehouse', '外购部'),
('warehouse', 'warehouse', '仓库部'), ('qc', 'qc', 'QC部'), ('finished', 'warehouse', '成品入库');

INSERT INTO production_group (code, department_code, name) VALUES
('cnc', 'machining', 'CNC组'), ('grinding', 'surface', '打磨组');

INSERT INTO production_workshop (code, department_code, group_code, name, kind) VALUES
('forging', 'stamp', NULL, '锻压区', 'workshop'),
('nc', 'machining', NULL, 'NC区', 'area'),
('drill', 'machining', NULL, '钻床区', 'area'),
('cnc_1', 'machining', 'cnc', 'CNC1车间', 'workshop'),
('cnc_2', 'machining', 'cnc', 'CNC2车间', 'workshop'),
('polishing_1', 'surface', 'grinding', '抛光1区', 'workshop'),
('polishing_2', 'surface', 'grinding', '抛光2区', 'workshop'),
('sanding', 'surface', 'grinding', '砂机车间', 'workshop'),
('automatic_surface_grinding', 'surface', 'grinding', '自动平磨车间', 'workshop'),
('surface_lapping', 'surface', 'grinding', '平面研磨车间', 'workshop'),
('finishing', 'surface', 'grinding', '清光车间', 'workshop'),
('vibration', 'surface', NULL, '振机车间', 'workshop'),
('laser', 'assembly', NULL, '激光焊接／打标车间', 'area'),
('iqc', 'qc', NULL, 'IQC', 'inspection'),
('ipqc', 'qc', NULL, 'IPQC', 'inspection'),
('fqc', 'qc', NULL, 'FQC', 'inspection'),
('oqc', 'qc', NULL, 'OQC', 'inspection'),
('line_inspection', 'qc', NULL, '线检', 'inspection');

INSERT INTO production_execution_target (code, operation_code, department_code, group_code, workshop_code, inspection_type) VALUES
('stamp', 'stamp', 'stamp', NULL, NULL, NULL),
('nc', 'nc', 'machining', NULL, 'nc', NULL),
('drill', 'drill', 'machining', NULL, 'drill', NULL),
('cnc', 'cnc', 'machining', 'cnc', NULL, NULL),
('grinding', 'grinding', 'surface', 'grinding', NULL, NULL),
('vibration', 'vibration', 'surface', NULL, 'vibration', NULL),
('laser', 'laser', 'assembly', NULL, 'laser', NULL),
('assembly', 'assembly', 'assembly', NULL, NULL, NULL),
('outsource', 'outsource', 'outsource', NULL, NULL, NULL),
('purchase', 'purchase', 'warehouse', NULL, NULL, NULL),
('warehouse', 'warehouse', 'warehouse', NULL, NULL, NULL),
('finished', 'finished', 'warehouse', NULL, NULL, NULL),
('qc_iqc', 'qc', 'qc', NULL, 'iqc', 'IQC'),
('qc_ipqc', 'qc', 'qc', NULL, 'ipqc', 'IPQC'),
('qc_fqc', 'qc', 'qc', NULL, 'fqc', 'FQC'),
('qc_oqc', 'qc', 'qc', NULL, 'oqc', 'OQC'),
('qc_line', 'qc', 'qc', NULL, 'line_inspection', '线检');
