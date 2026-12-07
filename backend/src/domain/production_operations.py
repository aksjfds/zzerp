DEPARTMENT_NAMES = {
    'stamp': '冲压部', 'machining': '机加部', 'surface': '表面处理部',
    'assembly': '组装部', 'qc': '品质部', 'outsource': '委外部', 'warehouse': '仓库部',
}

WORKSHOP_ASSIGNMENT_OPERATIONS = frozenset({'stamp', 'cnc', 'grinding', 'vibration'})

# Operation codes are persisted in routes and material documents.
OPERATIONS = {
    'stamp': ('stamp', '冲压'), 'nc': ('machining', 'NC'), 'drill': ('machining', '钻床'),
    'cnc': ('machining', 'CNC'), 'grinding': ('surface', '打磨'), 'vibration': ('surface', '振机'),
    'laser': ('assembly', '焊接'), 'assembly': ('assembly', '装配'),
    'outsource': ('outsource', '外发'), 'purchase': ('warehouse', '外购'),
    'warehouse': ('warehouse', '入库'), 'qc': ('qc', 'QC'), 'finished': ('warehouse', '成品入库'),
}


def flow_operation_name(node):
    if node.department_code == 'qc':
        return node.inspection_type or 'QC'
    if node.department_code == 'outsource':
        return node.label
    return OPERATIONS[node.department_code][1]


def operating_department(operation_code):
    operation = OPERATIONS.get(operation_code)
    return operation[0] if operation else None


def department_operations(department_code):
    return tuple(code for code, (owner, _) in OPERATIONS.items() if owner == department_code)


def selected_operations(code):
    return department_operations(code) or ((code,) if code in OPERATIONS else ())


def allows_department_filter(scope, code):
    return scope is None or code is None or code == scope or operating_department(code) == scope
