"""Match warehouse stock to confirmed plans at its source or direct next process."""
from domain.stock_routes import route_prefixes, stock_route_pairs
from domain.warehouse import finished_source_units
from sqlalchemy import select

from database import SessionLocal
from modules.engineering.product_reference_api import read_product_route_values
from modules.errors import DomainError
from modules.organization.read_api import department_names, is_warehouse
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
    QcReworkEvent,
    WarehouseLot,
)
from modules.planning.plan_design import (
    material_context,
    plan_items,
    plan_material_context,
)
from modules.planning.warehouse_stock import lot_balances


def dispatch_lot(session, lot_id, scope):
    if not is_warehouse(scope):
        raise DomainError('warehouse_dispatch_scope', '仅仓库可选择出料目标', status_code=403)
    lot = session.scalar(select_current(WarehouseLot).where(WarehouseLot.id == lot_id))
    if lot is None or lot.stock_location != 'transit':
        raise DomainError('warehouse_stock_missing', '有效半成品库存不存在', status_code=404)
    return lot


class StockRouteMatcher:
    def __init__(self, session, plan_id, *, prepared=None):
        self.session, self.plan_id = session, plan_id
        if prepared is None:
            self.plan = session.get(ProductionPlan, plan_id)
            self.items = {item.product_id: item for item in session.scalars(select(ProductionPlanItem).where(
                ProductionPlanItem.production_plan_id == plan_id))}
            orders = session.scalars(select(DepartmentWorkOrder).where(
                DepartmentWorkOrder.production_plan_id == plan_id).order_by(DepartmentWorkOrder.id))
            self.names = department_names(session)
        else:
            self.plan, self.items, orders, self.names = prepared
        self.orders = {}
        for order in orders:
            self.orders.setdefault(order.product_id, {})[(order.material_node_id, order.department_node_id)] = order
        self.contexts, self.source_contexts, self.source_orders = {}, {}, {}
        self.prefix_cache, self.source_prefix_cache = {}, {}

    def prefixes(self, context, *, source=False):
        cache = self.source_prefix_cache if source else self.prefix_cache
        if id(context) not in cache:
            cache[id(context)] = route_prefixes(context)
        return cache[id(context)]

    def prime_sources(self, lots):
        ids = {lot.warehouse_order_id for lot in lots if lot.warehouse_order_id is not None}
        if not ids:
            return
        self.source_orders.update({order.id: order for order in self.session.scalars(select(DepartmentWorkOrder).where(
            DepartmentWorkOrder.id.in_(ids)))})
        keys = {(order.production_plan_id, order.product_id) for order in self.source_orders.values()}
        for (plan_id, product_id), item in plan_items(self.session, keys, with_design=True).items():
            self.source_contexts[('plan', plan_id, product_id)] = plan_material_context(item)

    def source_context(self, lot):
        source = None
        if lot.warehouse_order_id is not None:
            source = self.source_orders.get(lot.warehouse_order_id)
            if source is None:
                source = self.session.get(DepartmentWorkOrder, lot.warehouse_order_id)
                if source is not None:
                    self.source_orders[source.id] = source
            if source is None:
                return None
        key = ('plan', source.production_plan_id, lot.product_id) if source else ('version', lot.product_id, lot.version)
        if key not in self.source_contexts:
            if source:
                item = self.session.get(ProductionPlanItem, (source.production_plan_id, lot.product_id))
                context = plan_material_context(item) if item is not None else None
            else:
                values = read_product_route_values(self.session, lot.product_id, lot.version)
                context = material_context(*values) if values is not None else None
            self.source_contexts[key] = context
        return self.source_contexts[key]

    def targets(self, lot, *, available=None):
        item = self.items.get(lot.product_id)
        if (lot.stock_location != 'transit' or lot.revoked_at is not None or self.plan is None
            or self.plan.status != 'confirmed' or item is None or item.freeze_note is not None):
            return []
        if lot.cleanup_handoff_id is not None:
            document = self.session.get(DepartmentHandoffTicket, lot.cleanup_handoff_id)
            event = self.session.get(QcReworkEvent, document.rework_event_id) if document.kind == 'rework' else None
            if event is None or event.unrepaired_quantity > 0:
                return []
        context = self.contexts.get(lot.product_id)
        if context is None:
            context = self.contexts[lot.product_id] = plan_material_context(item)
        source_context = self.source_context(lot)
        checkpoint = (lot.completed_material_node_id, lot.completed_department_node_id)
        if source_context is None or source_context['departments'].get(checkpoint[1]) != lot.completed_department_code:
            return []
        receipt_order = self.source_orders.get(lot.warehouse_order_id)
        if (lot.receipt_movement_id is not None and receipt_order is not None
                and receipt_order.department_node_id in source_context['required_warehouse_nodes']):
            checkpoint = (receipt_order.material_node_id, receipt_order.department_node_id)
        pairs = stock_route_pairs(source_context, context, checkpoint, lot.material_key,
            source_prefixes=self.prefixes(source_context, source=True), target_prefixes=self.prefixes(context))
        if not pairs:
            return []
        if available is None:
            balances = lot_balances(lot_ids={lot.id})
            available = int(self.session.scalar(select_current(balances.c.available)) or 0)
        result, by_key = [], self.orders.get(lot.product_id, {})
        for source_key, target_key in pairs:
            source, target = by_key.get(source_key), by_key.get(target_key)
            if source is None or target is None:
                continue
            code = context['departments'][target.department_node_id]
            factor = finished_source_units(context, source.material_node_id) if code == 'finished' else 1
            result.append({'target_order_id': target.id, 'warehouse_order_id': source.id,
                'department': f"{self.names[code]} · 第{context['department_occurrences'][target_key]}次（来源{self.names[context['departments'][source.department_node_id]]}）",
                'source_department': self.names['warehouse'], 'material': context['materials'][source.material_node_id],
                'is_finished': code == 'finished', 'source_units_per_item': factor, 'available_quantity': str(max(available, 0) // factor)})
        return result


def route_targets(session, lot, plan_id):
    return StockRouteMatcher(session, plan_id).targets(lot)


def dispatch_plans(lot_id, keyword, *, department_scope):
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        lot = dispatch_lot(session, lot_id, department_scope)
        plans = list(session.scalars(select(ProductionPlan).join(ProductionPlanItem,
            ProductionPlanItem.production_plan_id == ProductionPlan.id).where(ProductionPlan.status == 'confirmed',
                ProductionPlanItem.product_id == lot.product_id,
                ProductionPlanItem.freeze_note.is_(None), ProductionPlan.plan_no.icontains((keyword or '').strip(), autoescape=True)
                ).order_by(ProductionPlan.id.desc()).limit(50)))
        if not plans:
            return []
        items = plan_items(session, {(plan.id, lot.product_id) for plan in plans}, with_design=True)
        orders = {}
        for order in session.scalars(select(DepartmentWorkOrder).where(
            DepartmentWorkOrder.production_plan_id.in_({plan.id for plan in plans}),
            DepartmentWorkOrder.product_id == lot.product_id).order_by(DepartmentWorkOrder.id)):
            orders.setdefault(order.production_plan_id, []).append(order)
        names = department_names(session)
        result = []
        source_orders, source_contexts, source_prefixes = {}, {}, {}
        for plan in plans:
            item = items.get((plan.id, lot.product_id))
            if item is None:
                continue
            matcher = StockRouteMatcher(session, plan.id, prepared=(
                plan, {lot.product_id: item}, orders.get(plan.id, ()), names))
            matcher.source_orders, matcher.source_contexts = source_orders, source_contexts
            matcher.source_prefix_cache = source_prefixes
            if matcher.targets(lot, available=0):
                result.append({'id': plan.id, 'plan_no': plan.plan_no})
        return result


def dispatch_targets(lot_id, plan_id, *, department_scope):
    with SessionLocal() as session:
        return route_targets(session, dispatch_lot(session, lot_id, department_scope), plan_id)
