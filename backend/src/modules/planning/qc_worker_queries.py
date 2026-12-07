"""Read-only inspector workload from effective assignments and inspections."""

from database import SessionLocal
from domain.production_scope import execution_scope, workshop_scope
from domain.time import business_iso
from query_filters import search_term, time_ordering
from sqlalchemy import func

from modules.planning.current_records import select_current
from modules.planning.material_search import filter_dates, matching_material_orders
from modules.organization.staff_api import staff_page
from modules.planning.persistence import WorkshopAssignment, QcInspection
from modules.planning.plan_design import order_target_filter
from modules.planning.qc_workflow import require_qc
from modules.planning.quality_queries import order_labels

RESULT_FIELDS = ('good_quantity', 'scrap_quantity', 'rework_quantity', 'lost_quantity')


def worker_workload(page, page_size, name, *, department_scope):
    require_qc(department_scope, writing=False)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        targets = execution_scope(department_scope)
        rows, total = staff_page(session, 'workers', page, page_size, name, scope=department_scope,
            department='qc', location_kind='inspection', execution_targets=targets)
        query = select_current(WorkshopAssignment.worker_id, func.sum(WorkshopAssignment.quantity),
            func.sum(func.coalesce(QcInspection.good_quantity, 0) + func.coalesce(QcInspection.scrap_quantity, 0)
                     + func.coalesce(QcInspection.rework_quantity, 0) + func.coalesce(QcInspection.lost_quantity, 0)),
            *(func.sum(func.coalesce(getattr(QcInspection, field), 0)) for field in RESULT_FIELDS)
        ).select_from(WorkshopAssignment).outerjoin(QcInspection, QcInspection.assignment_id == WorkshopAssignment.id).where(
            WorkshopAssignment.worker_id.in_([row['id'] for row in rows]), order_target_filter(WorkshopAssignment.work_order_id, department_scope)).group_by(WorkshopAssignment.worker_id)
        counts = {row[0]: row[1:] for row in session.execute(query)}
        result = []
        for worker in rows:
            assigned, inspected, *quantities = counts.get(worker['id'], (0, 0, 0, 0, 0, 0))
            result.append({'worker_id': worker['id'], 'worker_name': worker['name'], 'enabled': worker['enabled'],
                'assigned_quantity': str(assigned), 'inspected_quantity': str(inspected),
                'pending_quantity': str(assigned - inspected),
                **dict(zip(RESULT_FIELDS, map(str, quantities), strict=True))})
        return result, total


def worker_assignments(worker_id, page, page_size, *, department_scope, plan_no="", product="", date_from=None, date_to=None, table_filters=None):
    require_qc(department_scope, writing=False)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        query = select_current(WorkshopAssignment, QcInspection).select_from(WorkshopAssignment).outerjoin(
            QcInspection, QcInspection.assignment_id == WorkshopAssignment.id).where(WorkshopAssignment.worker_id == worker_id,
                WorkshopAssignment.qc_receipt_id.is_not(None), order_target_filter(WorkshopAssignment.work_order_id, department_scope))
        if workshop_scope(department_scope) is not None:
            query = query.where(WorkshopAssignment.workshop_code.in_(workshop_scope(department_scope)))
        query = query.where(WorkshopAssignment.work_order_id.in_(matching_material_orders(product, plan_no, search=search_term(table_filters))))
        query = filter_dates(query, WorkshopAssignment.created_at, date_from, date_to, timestamp=True)
        total = session.scalar(select_current(func.count()).select_from(query.subquery())) or 0
        rows = session.execute(query.order_by(*time_ordering(table_filters, {'created_at': WorkshopAssignment.created_at, 'inspected_at': QcInspection.created_at}, (WorkshopAssignment.id.desc(),))).offset((page - 1) * page_size).limit(page_size)).all()
        labels = order_labels(session, {assignment.work_order_id for assignment, _ in rows})
        result = []
        for assignment, inspection in rows:
            label = labels[assignment.work_order_id]
            result.append({key: label[key] for key in ('plan_no', 'product', 'material', 'version_value')} | {'id': assignment.id,
                'worker_name': assignment.worker_name, 'quantity': str(assignment.quantity),
                'created_at': business_iso(assignment.created_at),
                'inspected_at': business_iso(inspection.created_at) if inspection else None,
                **{field: str(getattr(inspection, field)) if inspection else None for field in RESULT_FIELDS}})
        return result, total
