-- 开发示例，实际工人和工艺由各车间补录。
INSERT INTO workshop_worker (workshop_code, name) VALUES
('finishing', '张三'), ('polishing_1', '李四'), ('polishing_2', '王五'),
('forging', '示例冲压工人'), ('cnc_1', '示例CNC1工人'), ('cnc_2', '示例CNC2工人'),
('vibration', '示例振机工人'),
('iqc', 'Peter'), ('ipqc', 'Meg'), ('fqc', 'Brian'),
('oqc', '示例OQC工人'), ('line_inspection', '示例线检工人');

INSERT INTO workshop_process (workshop_code, name) VALUES
('finishing', '清光'), ('polishing_1', '粗光'), ('polishing_2', '扫边'),
('forging', '示例锻压'), ('cnc_1', '示例CNC加工'), ('cnc_2', '示例CNC加工'),
('vibration', '示例振机加工'),
('iqc', '示例进料检验'), ('ipqc', '示例制程检验'), ('fqc', '示例成品检验'),
('oqc', '示例出货检验'), ('line_inspection', '示例线检');
