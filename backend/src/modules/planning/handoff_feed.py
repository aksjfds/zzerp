"""One scoped page of shared handoff documents, viewed by either department."""

from database import SessionLocal
from domain.production_operations import selected_operations
from query_filters import search_term, time_ordering
from sqlalchemy import func, literal, select, tuple_, union_all

from modules.planning.current_records import select_current
from modules.planning.handoff_access import handoff_side_filter
from modules.planning.handoff_documents import serialize_pending_handoffs
from modules.planning.handoff_receipts import enrich_receipts
from modules.planning.material_search import filter_dates, matching_material_orders
from modules.planning.material_tickets import handoff_statement, serialize_tickets
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    ProductionPlan,
)
from modules.planning.sales_dispatch import (
    matching_shipment_items,
    sales_shipment_index,
    serialize_sales_tickets,
)


def ticket_index(statement, direction):
    return select(literal(direction).label('direction'), statement.c.handoff_id.label('id'), statement.c.created_at)


def list_handoff_feed(page, page_size, *, history, department_scope, department_code=None, plan_no="", product="", date_from=None, date_to=None, table_filters=None):
    incoming = handoff_statement(department_scope=department_scope, department_code=department_code,
        unreceived=not history, processed=history).subquery()
    scope = department_code or department_scope
    sources = {'incoming': incoming}
    indexes = [ticket_index(incoming, 'incoming')]
    if history and scope != 'finished':
        outgoing = handoff_statement(department_scope=department_scope, department_code=department_code,
            direction='outgoing').subquery()
        sources['outgoing'] = outgoing
        duplicate = select(incoming.c.handoff_id).where(incoming.c.handoff_id == outgoing.c.handoff_id).correlate(outgoing).exists()
        indexes.append(ticket_index(outgoing, 'outgoing').where(~duplicate))
    if not history and scope != 'finished':
        pending = select(literal('outgoing').label('direction'), DepartmentHandoffTicket.id,
            DepartmentHandoffTicket.created_at).where(DepartmentHandoffTicket.status == 'pending')
        if scope:
            pending = pending.where(DepartmentHandoffTicket.department_code.in_(selected_operations(scope)))
        indexes.append(pending.where(DepartmentHandoffTicket.kind != 'sales', handoff_side_filter(department_scope, incoming=False)))
    if scope in {None, 'warehouse'}:
        sales = select(literal('sales').label('direction'), DepartmentHandoffTicket.id, DepartmentHandoffTicket.created_at).where(
            DepartmentHandoffTicket.kind == 'sales', DepartmentHandoffTicket.status == ('received' if history else 'pending'),
            handoff_side_filter(department_scope, incoming=False))
        if plan_no.strip() or product.strip() or search_term(table_filters):
            from modules.planning.persistence import HandoffStockAllocation

            matched = tuple_(DepartmentHandoffTicket.customer_order_id, HandoffStockAllocation.product_id).in_(
                matching_shipment_items(plan_no, product, search=search_term(table_filters)))
            documents = sales_shipment_index(matching=matched).subquery()
            sales = sales.where(DepartmentHandoffTicket.id.in_(select(documents.c.id)))
        indexes.append(sales)
    entries = union_all(*indexes).subquery() if len(indexes) > 1 else indexes[0].subquery()
    if plan_no.strip() or product.strip() or search_term(table_filters):
        matching = select(DepartmentHandoffTicket.id).where(
            DepartmentHandoffTicket.work_order_id.in_(matching_material_orders(product, plan_no, search=search_term(table_filters))))
        entries = select(entries).where((entries.c.direction == 'sales') | entries.c.id.in_(matching)).subquery()
    entries = filter_dates(select(entries), entries.c.created_at, date_from, date_to, timestamp=True).subquery()
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        total = session.scalar(select_current(func.count()).select_from(entries)) or 0
        selected = session.execute(select_current(entries).order_by(*time_ordering(table_filters, {'created_at': entries.c.created_at}, (entries.c.created_at.desc(), entries.c.id.desc()))).offset((page - 1) * page_size).limit(page_size)).all()
        documents = {}
        sales_ids = {row.id for row in selected if row.direction == 'sales'}
        documents.update({row['id']: row for row in serialize_sales_tickets(session, sales_ids)})
        for direction, source in sources.items():
            ids = {row.id for row in selected if row.direction == direction}
            if ids:
                rows = session.execute(select_current(source).where(source.c.handoff_id.in_(ids))).all()
                documents.update({document['id']: document for document in serialize_tickets(session, rows)})
        if not history:
            ids = {row.id for row in selected if row.direction == 'outgoing'}
            if ids:
                rows = session.execute(select(DepartmentHandoffTicket, DepartmentWorkOrder, ProductionPlan).join(
                    DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentHandoffTicket.work_order_id).join(
                    ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
                    .where(DepartmentHandoffTicket.id.in_(ids))).all()
                documents.update({document['id']: document for document in serialize_pending_handoffs(session, rows)})
        return enrich_receipts(session, [documents[row.id] | {'direction': 'outgoing' if row.direction == 'sales' else row.direction} for row in selected]), total
