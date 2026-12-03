-- 开发预置账户的初始密码为 1，存储为 scrypt 散列。
WITH account_departments(key, name, role, department_code) AS (
    VALUES ('engineering', '工程部', 'engineer', NULL::TEXT),
           ('business', '业务部', 'business', NULL::TEXT),
           ('pmc', 'PMC', 'planner', NULL::TEXT)
    UNION ALL
    SELECT code, name, 'production', code FROM production_department WHERE code NOT IN ('purchase', 'finished')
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
