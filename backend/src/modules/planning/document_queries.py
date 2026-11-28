"""Permission-scoped read-only references to shared handoff documents."""
from database import SessionLocal
from domain.time import business_iso
from query_filters import time_ordering
from sqlalchemy import func, literal, select, union_all

from modules.errors import DomainError
from modules.organization.read_api import department_names, operating_department
from modules.planning.handoff_documents import serialize_pending_handoffs
from modules.planning.handoff_receipts import enrich_receipts
from modules.planning.material_tickets import handoff_statement, serialize_tickets
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    ProductionPlan,
)
from modules.planning.sales_dispatch import serialize_sales_tickets
from modules.planning.snapshots import material_labels


def sales_summary(order_ids):
    with SessionLocal() as session:
        return [{'order_id': order, 'product_id': product, 'quantity': int(quantity)} for order, product, quantity in session.execute(
            select(DepartmentHandoffTicket.customer_order_id, DepartmentHandoffTicket.sales_product_id, func.sum(DepartmentHandoffTicket.quantity))
            .where(DepartmentHandoffTicket.kind == 'sales', DepartmentHandoffTicket.status == 'received',
                DepartmentHandoffTicket.customer_order_id.in_(order_ids)).group_by(
                DepartmentHandoffTicket.customer_order_id, DepartmentHandoffTicket.sales_product_id))]


def sales_dispatch_records(page):
    with SessionLocal() as session:
        statement = select(DepartmentHandoffTicket.id).where(DepartmentHandoffTicket.kind == 'sales')
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        ids = list(session.scalars(statement.order_by(DepartmentHandoffTicket.id.desc())
            .offset((page - 1) * 50).limit(50)))
        records = {row['id']: row for row in enrich_receipts(session, serialize_sales_tickets(session, ids))}
        return {'data': [records[document_id] for document_id in ids], 'total': total}


def sales_documents(order_id, product_id, page, table_filters=None):
    with SessionLocal() as session:
        statement = select(DepartmentHandoffTicket.id).where(DepartmentHandoffTicket.kind == 'sales',
            DepartmentHandoffTicket.status == 'received', DepartmentHandoffTicket.customer_order_id == order_id,
            DepartmentHandoffTicket.sales_product_id == product_id)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        ids = list(session.scalars(statement.order_by(*time_ordering(table_filters, {'issued_at': DepartmentHandoffTicket.confirmed_at}, (DepartmentHandoffTicket.id.desc(),))).offset((page - 1) * 50).limit(50)))
        return {'data': enrich_receipts(session, serialize_sales_tickets(session, ids)), 'total': total}


def trace_document(number, *, department_scope, sales_only=False):
    if int(number.removeprefix('JT-')) > 9223372036854775807:
        raise DomainError('document_number_invalid', '单号无效', status_code=422)
    with SessionLocal() as session:
        document = session.get(DepartmentHandoffTicket, int(number.removeprefix('JT-')))
        if document is None or (sales_only and document.kind != 'sales'):
            raise DomainError('document_missing', '无权查看或单据不存在', status_code=404)
        if department_scope and department_scope not in {operating_department(document.department_code), operating_department(document.target_department_code)}:
            raise DomainError('document_scope', '只能查看本部门关联单据', status_code=403)
        if document.kind == 'sales':
            rows = serialize_sales_tickets(session, [document.id])
        elif document.status in {'cancelled', 'revoked'}:
            labels = material_labels(session, {document.work_order_id})[document.work_order_id]
            order = session.get(DepartmentWorkOrder, document.work_order_id)
            plan = session.get(ProductionPlan, order.production_plan_id)
            names = department_names(session)
            rows = [labels | {'id': document.id, 'ticket_no': number, 'status': document.status, 'kind': document.kind,
                'order_no': None, 'plan_no': plan.plan_no, 'quantity': document.quantity,
                'source_department': names[document.department_code],
                'target_department': names.get(document.target_department_code, '终端出料'),
                'created_at': business_iso(document.created_at), 'note': document.payload.get('command', {}).get('note', '')}]
        elif document.status == 'pending':
            records = session.execute(select(DepartmentHandoffTicket, DepartmentWorkOrder, ProductionPlan).join(
                DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentHandoffTicket.work_order_id).join(
                ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(DepartmentHandoffTicket.id == document.id)).all()
            rows = serialize_pending_handoffs(session, records)
        else:
            statement = handoff_statement(department_scope=None).subquery()
            rows = serialize_tickets(session, session.execute(select(statement).where(statement.c.handoff_id == document.id)).all())
        if not rows:
            raise DomainError('document_unavailable', '单据已撤回或来源记录不可用', status_code=409)
        return enrich_receipts(session, rows)[0]


def issued_documents(page, *, department_scope, department_code=None, table_filters=None):
    scope = department_scope or department_code
    ordinary = handoff_statement(department_scope=department_scope, department_code=department_code, direction='outgoing').subquery()
    indexes = [select(ordinary.c.handoff_id.label('id'), ordinary.c.created_at, literal(False).label('sales'))]
    if scope in {None, 'warehouse'}:
        indexes.append(select(DepartmentHandoffTicket.id, DepartmentHandoffTicket.created_at, literal(True).label('sales')).where(
            DepartmentHandoffTicket.kind == 'sales', DepartmentHandoffTicket.status == 'received'))
    index = union_all(*indexes).subquery()
    with SessionLocal() as session:
        total = session.scalar(select(func.count()).select_from(index)) or 0
        selected = session.execute(select(index).order_by(*time_ordering(table_filters, {'created_at': index.c.created_at}, (index.c.created_at.desc(), index.c.id.desc()))).offset((page - 1) * 50).limit(50)).all()
        ordinary_ids = {row.id for row in selected if not row.sales}
        documents = serialize_tickets(session, session.execute(select(ordinary).where(ordinary.c.handoff_id.in_(ordinary_ids))).all())
        documents.extend(serialize_sales_tickets(session, {row.id for row in selected if row.sales}))
        by_id = {row['id']: row for row in documents}
        return {'data': [by_id[row.id] for row in selected], 'total': total}
