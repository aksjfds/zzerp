from sqlalchemy import select

from modules.errors import DomainError
from domain.production_operations import OPERATIONS, WORKSHOP_ASSIGNMENT_OPERATIONS

from modules.organization.persistence import ExecutionTarget, ProductionOperation, ProductionWorkshop

RECEIPT_DISABLED_CODES = frozenset({"stamp", "purchase", "qc"})


def workshop_choices(session, *, department_code=None, group_code=None, codes=None, enabled_only=False, kind=None):
    statement = select(ProductionWorkshop)
    if department_code is not None:
        statement = statement.where(ProductionWorkshop.department_code == department_code)
    if group_code is not None:
        statement = statement.where(ProductionWorkshop.group_code == group_code)
    if enabled_only:
        statement = statement.where(ProductionWorkshop.enabled.is_(True))
    if kind is not None:
        statement = statement.where(ProductionWorkshop.kind == kind)
    if codes is not None:
        statement = statement.where(ProductionWorkshop.code.in_(codes))
    return [{'code': row.code, 'name': row.name, 'department_code': row.department_code,
        'group_code': row.group_code, 'kind': row.kind} for row in session.scalars(statement.order_by(ProductionWorkshop.code))]


def execution_target_choices(session):
    return [{'code': row.code, 'department_code': row.department_code,
        'name': row.inspection_type or OPERATIONS[row.operation_code][1]}
        for row in session.scalars(select(ExecutionTarget).order_by(ExecutionTarget.code))]


def resolve_execution_targets(session, nodes):
    targets = {(row.operation_code, row.inspection_type): row.code for row in session.scalars(select(ExecutionTarget))}
    result = {}
    for node in nodes:
        if node.type != 'department':
            continue
        code = targets.get((node.department_code, node.inspection_type))
        if code is None:
            raise DomainError('execution_target_missing', '流程节点缺少有效的执行目标', path='process_flow.nodes', element_id=node.id)
        result[node.id] = code
    return result


def assignment_workshops(session, target_code, allowed_codes):
    target = session.get(ExecutionTarget, target_code)
    if target is None or target.operation_code not in WORKSHOP_ASSIGNMENT_OPERATIONS | {'qc'}:
        return []
    if target.workshop_code:
        if allowed_codes is not None and target.workshop_code not in allowed_codes:
            return []
        return workshop_choices(session, codes=(target.workshop_code,), enabled_only=True)
    return workshop_choices(session, department_code=target.department_code, group_code=target.group_code,
                            codes=allowed_codes, enabled_only=True, kind='workshop')


def allows_receipts(department_code: str) -> bool:
    return department_code not in RECEIPT_DISABLED_CODES


def allows_warehouse_receipts(department_code: str) -> bool:
    return department_code not in {'purchase', 'qc'}


def allows_unreceived_issue(department_code: str) -> bool:
    return department_code == "stamp"


def uses_assembly_tree(department_code: str) -> bool:
    return department_code in {"laser", "assembly"}


def operation_names(session, codes: set[str] | None = None) -> dict[str, str]:
    statement = select(ProductionOperation).order_by(ProductionOperation.code)
    if codes is not None:
        if not codes:
            return {}
        statement = statement.where(ProductionOperation.code.in_(codes))
    return {row.code: row.name for row in session.scalars(statement)}


def validate_operations(session, codes: set[str]) -> None:
    if set(operation_names(session, codes)) != codes:
        raise DomainError("invalid_production_department", "流程图引用的工序不存在", path="process_flow.nodes")


def requires_inspection(department_code: str) -> bool:
    return department_code == "qc"


def is_warehouse(department_code: str) -> bool:
    return department_code == 'warehouse'


def allows_manual_issue(department_code: str) -> bool:
    return department_code not in {'warehouse', 'finished'}


def allows_pick_history(department_code: str) -> bool:
    return department_code != 'stamp'
