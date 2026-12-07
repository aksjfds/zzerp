"""Dispatch purchased stock within its source plan through existing handoff tickets."""

from uuid import uuid5

from database import SessionLocal
from domain.warehouse import material_stock_key
from schemas.warehouse import WarehouseDispatchCreate
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.handoff_documents import create_warehouse_handoff_in_session
from modules.planning.handoffs import order_context
from modules.planning.issue_limits import plan_output_remaining
from modules.planning.persistence import DepartmentHandoffTicket, WarehouseLot
from modules.planning.purchasing import require_purchase_scope
from modules.planning.queries import load_plan
from modules.planning.warehouse_dispatch_queries import StockRouteMatcher
from modules.planning.warehouse_stock import lock_available_lots, lot_balances
from modules.planning.work_order_access import load_scoped_order


def purchase_targets(session, source, lots):
    if not lots:
        return []
    matcher = StockRouteMatcher(session, source.production_plan_id)
    remaining = plan_output_remaining(session, source, 'purchase')
    result = []
    for target in matcher.targets(lots[0][0], available=0):
        factor = target['source_units_per_item']
        available = sum(quantity // factor for _, quantity in lots)
        if target['warehouse_order_id'] == source.id:
            available = min(available, remaining // factor)
        result.append(target | {'available_quantity': str(available)})
    return result


def list_purchase_dispatch_targets(order_id, *, department_scope):
    require_purchase_scope(department_scope, writing=True)
    with SessionLocal() as session:
        source = load_scoped_order(session, order_id, 'purchase')
        balances = lot_balances()
        rows = session.execute(select_current(WarehouseLot, balances.c.available).join(
            balances, balances.c.lot_id == WarehouseLot.id).where(WarehouseLot.warehouse_order_id == source.id,
            WarehouseLot.purchase_receipt_id.is_not(None), balances.c.stock_location == 'transit',
            balances.c.available > 0).order_by(WarehouseLot.id))
        return purchase_targets(session, source, [(lot, int(quantity)) for lot, quantity in rows])


def purchase_dispatch_lines(lots, quantity, factor):
    remaining = quantity
    lines = []
    for lot, available in lots:
        take = min(remaining, available // factor)
        if take:
            lines.append((lot.id, take * factor))
            remaining -= take
        if not remaining:
            return lines
    raise DomainError('purchase_dispatch_quantity', '外购可出数量不足，请刷新后重试', status_code=409)


def create_purchase_dispatch(order_id, payload, *, department_scope, actor_user_id):
    require_purchase_scope(department_scope, writing=True)
    signature = {'order_id': order_id, 'command': payload.model_dump(mode='json')}
    try:
        with SessionLocal.begin() as session:
            source = load_scoped_order(session, order_id, 'purchase')
            plan = load_plan(session, source.production_plan_id, for_update=True)
            source = load_scoped_order(session, order_id, 'purchase')
            previous = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.request_id == payload.request_id))
            if previous is not None:
                saved = previous.payload.get('purchase_dispatch')
                if (previous.kind != 'warehouse' or previous.actor_user_id != actor_user_id or saved is None
                    or any(saved.get(key) != value for key, value in signature.items())):
                    raise DomainError('purchase_dispatch_conflict', '提交标识已用于其他出料', status_code=409)
                return {'ticket_count': saved['ticket_count']}
            if plan.status != 'confirmed':
                raise DomainError('purchase_dispatch_plan_closed', '仅已确认计划可以办理外购出料', status_code=409)
            context, _ = order_context(session, source)
            key = material_stock_key(context, source.material_node_id)
            lots = lock_available_lots(session, source.product_id, key, purchase_work_order_id=source.id)
            if not lots:
                raise DomainError('purchase_dispatch_quantity', '外购库存已无可用数量，请刷新后重试', status_code=409)
            target = next((target for target in purchase_targets(session, source, lots)
                if (target['warehouse_order_id'], target['target_order_id']) == (payload.warehouse_order_id, payload.target_work_order_id)), None)
            if target is None:
                raise DomainError('purchase_dispatch_target', '接收工单与当前计划的外购路线不匹配，或产品已冻结', status_code=409)
            available = int(target['available_quantity'])
            if payload.quantity > available:
                raise DomainError('purchase_dispatch_quantity', f'本次最多可出料 {available}，请刷新后重试', status_code=409)
            lines = purchase_dispatch_lines(lots, payload.quantity, target['source_units_per_item'])
            for index, (lot_id, quantity) in enumerate(lines):
                command = WarehouseDispatchCreate(product_id=source.product_id, material_key=key,
                    frozen_lot_id=lot_id, warehouse_order_id=payload.warehouse_order_id, quantity=quantity,
                    note=payload.note, request_id=payload.request_id if not index else uuid5(payload.request_id, f'purchase-dispatch:{lot_id}'))
                create_warehouse_handoff_in_session(session, payload.target_work_order_id, command,
                    actor_user_id=actor_user_id, purchase_issue=True, purchase_dispatch=None if index else signature | {'ticket_count': len(lines)})
            return {'ticket_count': len(lines)}
    except IntegrityError as exc:
        raise DomainError('purchase_dispatch_conflict', '外购出料提交冲突，请刷新后重试', status_code=409) from exc
