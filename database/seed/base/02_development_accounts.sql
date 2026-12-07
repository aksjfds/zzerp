-- 开发预置账户的初始密码为 1，存储为 scrypt 散列。
WITH account_departments(key, name, role, department_code) AS (
    VALUES ('engineering', '工程部', 'engineer', NULL::TEXT),
           ('business', '业务部', 'business', NULL::TEXT),
           ('pmc', 'PMC', 'planner', NULL::TEXT)
    UNION ALL
    SELECT code, name, 'production', code FROM production_department
), account_positions(suffix, label, position) AS (
    VALUES ('lead', '主管', 'supervisor'), ('clerk1', '文员1', 'clerk'), ('clerk2', '文员2', 'clerk')
), seed_accounts(username, display_name, is_system, role, department_code, position) AS (
    VALUES ('admin', '系统管理员', TRUE, 'system_admin', NULL::TEXT, 'administrator')
    UNION ALL
    SELECT d.key || '-' || seat.suffix, d.name || seat.label, FALSE, d.role, d.department_code, seat.position
    FROM account_departments AS d
    CROSS JOIN account_positions AS seat
)
INSERT INTO users (username, display_name, is_system, role, department_code, position, password_hash)
SELECT username, display_name, is_system, role, department_code, position,
       'scrypt$78d51a4817d02f55c49c627ed863653f$e0796acd6f1e05c3211ba1aa823dff62f13f87c7ffc7fb5c36346fe7639c5150c0a8a9b25b13fce2e572addd1997f96367e9fbb580847ce85aae93188fa62bf9'
FROM seed_accounts
ORDER BY is_system DESC, username;

INSERT INTO user_execution_target (user_id, target_code, department_code)
SELECT account.id, target.code, target.department_code
FROM users AS account JOIN production_execution_target AS target USING (department_code)
WHERE account.position = 'clerk'
AND CASE account.department_code
    WHEN 'machining' THEN (account.username = 'machining-clerk1') = (target.code IN ('nc', 'drill'))
    WHEN 'surface' THEN (account.username = 'surface-clerk1') = (target.code = 'grinding')
    WHEN 'qc' THEN (account.username = 'qc-clerk1') = (target.code IN ('qc_iqc', 'qc_ipqc'))
    WHEN 'assembly' THEN (account.username = 'assembly-clerk1') = (target.code = 'laser')
    ELSE TRUE
END;

INSERT INTO user_workshop (user_id, workshop_code, department_code)
SELECT DISTINCT grants.user_id, shop.code, shop.department_code
FROM user_execution_target AS grants
JOIN production_execution_target AS target ON target.code = grants.target_code
JOIN production_workshop AS shop ON shop.department_code = target.department_code AND
    CASE WHEN target.group_code IS NOT NULL THEN shop.group_code = target.group_code
         WHEN target.workshop_code IS NOT NULL THEN shop.code = target.workshop_code
         ELSE target.operation_code = 'stamp' END
WHERE shop.kind IN ('workshop', 'inspection');
