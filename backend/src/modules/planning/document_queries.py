"""Permission-scoped read-only references to shared handoff documents."""
from domain.time import business_iso
from query_filters import search_term, time_ordering
from sqlalchemy import func, literal, select, tuple_, union_all

from database import SessionLocal
from modules.customer_orders.order_api import matching_shipment_items
from modules.errors import DomainError
from modules.organization.read_api import department_names, operating_department
from modules.planning.handoff_documents import serialize_pending_handoffs
from modules.planning.handoff_receipts import enrich_receipts
from modules.planning.material_tickets import handoff_statement, serialize_tickets
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    HandoffStockAllocation,
    ProductionPlan,
)
from modules.planning.plan_design import material_labels
from modules.planning.sales_dispatch import (
    sales_quantities,
    sales_shipment_index,
    serialize_sales_shipments,
)


def sales_summary(order_ids):
    with SessionLocal() as session:
        return [{'order_id': order, 'product_id': product, 'quantity': int(quantity)} for order, product, quantity in session.execute(
            sales_quantities(order_ids, ('received',)))]


def sales_dispatch_records(page, table_filters=None):
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        document = DepartmentHandoffTicket
        term = search_term(table_filters)
        matching = tuple_(document.customer_order_id, HandoffStockAllocation.product_id).in_(
            matching_shipment_items('', '', search=term)) if term else None
        groups = sales_shipment_index(matching=matching).add_columns(document.confirmed_at.label('issued_at')).subquery()
        total = session.scalar(select(func.count()).select_from(groups)) or 0
        ids = list(session.scalars(select(groups.c.id).order_by(*time_ordering(table_filters,
            {'created_at': groups.c.created_at, 'issued_at': groups.c.issued_at}, (groups.c.id.desc(),)))
            .offset((page - 1) * 50).limit(50)))
        records = serialize_sales_shipments(session, ids)
        return {'data': [records[document_id] for document_id in ids], 'total': total}


def sales_documents(order_id, product_id, page, table_filters=None):
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        document = DepartmentHandoffTicket
        groups = sales_shipment_index(received_only=True, matching=(document.customer_order_id == order_id)
            & (HandoffStockAllocation.product_id == product_id)).subquery()
        total = session.scalar(select(func.count()).select_from(groups)) or 0
        ids = list(session.scalars(select(groups.c.id).order_by(*time_ordering(table_filters, {'issued_at': groups.c.created_at},
            (groups.c.id.desc(),))).offset((page - 1) * 50).limit(50)))
        result = []
        for record in serialize_sales_shipments(session, ids).values():
            line = next(line for line in record['sales_lines'] if line['product_id'] == product_id and line['status'] == 'received')
            result.append(record | {key: line[key] for key in ('factory_code', 'product_name', 'version_value', 'quantity')})
        return {'data': result, 'total': total}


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
            return serialize_sales_shipments(session, [document.id])[document.id]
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


def issued_documents(page, *, department_scope, department_code=None, sales_only=False, table_filters=None):
    scope = department_scope or department_code
    include_sales = scope in {None, 'warehouse'}
    if sales_only and not include_sales:
        return {'data': [], 'total': 0}
    indexes = []
    ordinary = None
    if not sales_only:
        ordinary = handoff_statement(department_scope=department_scope, department_code=department_code, direction='outgoing').subquery()
        indexes.append(select(ordinary.c.handoff_id.label('id'), ordinary.c.created_at, literal(False).label('sales')))
    if include_sales:
        sales = sales_shipment_index(received_only=True).subquery()
        indexes.append(select(sales.c.id, sales.c.created_at, literal(True).label('sales')))
    index = union_all(*indexes).subquery()
    with SessionLocal() as session:
        if include_sales:
            session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        total = session.scalar(select(func.count()).select_from(index)) or 0
        selected = session.execute(select(index).order_by(*time_ordering(table_filters, {'created_at': index.c.created_at}, (index.c.created_at.desc(), index.c.id.desc()))).offset((page - 1) * 50).limit(50)).all()
        ordinary_ids = {row.id for row in selected if not row.sales}
        sales_ids = {row.id for row in selected if row.sales}
        by_id = {}
        if ordinary is not None and ordinary_ids:
            documents = serialize_tickets(session, session.execute(select(ordinary).where(ordinary.c.handoff_id.in_(ordinary_ids))).all())
            by_id.update((row['id'], row) for row in documents)
        if sales_ids:
            sales_records = serialize_sales_shipments(session, sales_ids)
            by_id.update((record['id'], record | {'quantity': record['shipped_quantity'], 'created_at': record['issued_at']})
                         for record in sales_records.values())
        return {'data': [by_id[row.id] for row in selected], 'total': total}
