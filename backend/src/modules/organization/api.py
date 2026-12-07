from domain.production_operations import OPERATIONS, department_operations
from domain.production_scope import workshop_scope
from sqlalchemy import select

from database import SessionLocal
from modules.organization.persistence import ProductionDepartment
from modules.organization.read_api import (
    allows_receipts,
    is_warehouse,
    operation_names,
    requires_inspection,
    workshop_choices,
)

from modules.organization.staff_api import list_staff, save_staff

__all__ = ['list_departments', 'list_process_nodes', 'list_workshops', 'list_staff', 'save_staff']


def list_departments(department_scope: str | None = None) -> list[dict]:
    statement = select(ProductionDepartment)
    if department_scope is not None:
        statement = statement.where(ProductionDepartment.code == department_scope)
    with SessionLocal() as session:
        return [{'code': row.code, 'name': row.name, 'operation_codes': department_operations(row.code),
            'can_receive': allows_receipts(row.code), 'requires_inspection': requires_inspection(row.code),
            'is_warehouse': is_warehouse(row.code)} for row in session.scalars(statement.order_by(ProductionDepartment.code))]


def list_process_nodes() -> list[dict]:
    with SessionLocal() as session:
        names = operation_names(session)
        return [{'code': code, 'name': label, 'department_code': department}
                for code, (department, label) in OPERATIONS.items() if code in names]


def list_workshops(scope):
    with SessionLocal() as session:
        return workshop_choices(session, department_code=scope, codes=workshop_scope(scope), enabled_only=True)
