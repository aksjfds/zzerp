"""Confirmed-order stock assignment, preview and production demand coverage."""

from database import SessionLocal
from domain.errors import DomainViolation
from domain.time import utc_now
from domain.warehouse import finished_source_units, material_stock_key
from sqlalchemy import delete, func, select
from sqlalchemy.orm import aliased

from modules.errors import DomainError
from modules.organization.read_api import department_names
from modules.planning.current_records import select_current
from modules.planning.handoff_documents import sync_warehouse_handoffs
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    GrindingAssignment,
    PlanFinishedStockAllocation,
    PlanMaterialStockAllocation,
    ProductionPlanItem,
    PurchaseOrder,
    QcInspection,
    SalesShipment,
    SalesShipmentAllocation,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.queries import load_plan
from modules.planning.snapshots import snapshot_context
from modules.planning.warehouse_stock import (
    assignment_usage,
    lot_balances,
    material_usage,
)


def require_business(scope):
    if scope is not None:
        raise DomainError('stock_assignment_scope', '仅业务部可以划拨库存', status_code=403)


def assignment_rows(session, plan_id):
    result = []
    for model in (PlanFinishedStockAllocation, PlanMaterialStockAllocation):
        statement = select(model).where(model.production_plan_id == plan_id)
        statement = statement.order_by(model.id if model is PlanMaterialStockAllocation else model.lot_id)
        for row in session.scalars(statement):
            if row.quantity == 0:
                continue
            result.append({'product_id': row.product_id, 'lot_id': row.lot_id, 'quantity': row.quantity,
                'id': row.id if model is PlanMaterialStockAllocation else None,
                'target_work_order_id': row.target_work_order_id if model is PlanMaterialStockAllocation else None})
    return result


def used_assignments(session, plan_id):
    usage = assignment_usage()
    return dict(session.execute(select(usage.c.assignment_id, usage.c.quantity).join(
        PlanMaterialStockAllocation, PlanMaterialStockAllocation.id == usage.c.assignment_id)
        .where(PlanMaterialStockAllocation.production_plan_id == plan_id)).all())


def assignment_key(row):
    return ('material', row['id']) if row['target_work_order_id'] is not None else ('finished', row['lot_id'])


def stock_targets(lot, orders, context):
    by_key = {(order.material_node_id, order.department_node_id): order for order in orders}
    matching = {key for key in by_key if material_stock_key(context, key[0]) == lot.material_key}
    result = {}
    checkpoint = (lot.completed_material_node_id, lot.completed_department_node_id)
    for source_key in sorted(matching, key=lambda key: (key != checkpoint, context['department_sequences'][key[1]], key)):
        for target_key in context['routes'].successors[source_key]:
            target = by_key[target_key]
            if context['departments'][target.department_node_id] == 'purchase':
                continue
            if context['departments'][target.department_node_id] == 'finished':
                try:
                    finished_source_units(context, source_key[0])
                except DomainViolation:
                    continue
            result.setdefault(target.id, by_key[source_key])
    return result


def recommended_target(lot, targets, context):
    checkpoint = (lot.completed_material_node_id, lot.completed_department_node_id)
    for target_id, source in targets.items():
        if (source.material_node_id, source.department_node_id) == checkpoint:
            return target_id
    return None


def assignment_context(session, plan):
    items = {item.product_id: item for item in session.scalars(select(ProductionPlanItem).where(
        ProductionPlanItem.production_plan_id == plan.id))}
    orders = list(session.scalars(select(DepartmentWorkOrder).where(
        DepartmentWorkOrder.production_plan_id == plan.id).order_by(DepartmentWorkOrder.id)))
    contexts = {product: snapshot_context(item) for product, item in items.items()}
    return items, orders, contexts


def assignment_catalog(session, plan):
    items, orders, contexts = assignment_context(session, plan)
    balances = lot_balances()
    rows = session.execute(select_current(WarehouseLot, balances.c.available).join(
        balances, balances.c.lot_id == WarehouseLot.id).where(
        WarehouseLot.product_id.in_(items), WarehouseLot.stock_location.in_({'finished', 'transit'}))
        .order_by(WarehouseLot.created_at, WarehouseLot.id)).all()
    own = {}
    for row in assignment_rows(session, plan.id):
        own[row['lot_id']] = own.get(row['lot_id'], 0) + row['quantity']
    usage = material_usage()
    used = dict(session.execute(select(usage.c.lot_id, usage.c.quantity).where(
        usage.c.production_plan_id == plan.id)).all())
    shipped = dict(session.execute(select(SalesShipmentAllocation.lot_id,
        func.sum(SalesShipmentAllocation.reserved_quantity)).join(SalesShipment,
        SalesShipment.id == SalesShipmentAllocation.shipment_id).where(
        SalesShipment.production_plan_id == plan.id).group_by(SalesShipmentAllocation.lot_id)).all())
    names = department_names(session)
    choices = []
    own_orders = {order.id for order in orders}
    for lot, free in rows:
        if lot.stock_location == 'finished' and lot.warehouse_order_id in own_orders:
            continue
        item, context = items[lot.product_id], contexts[lot.product_id]
        if item.freeze_note is not None:
            continue
        available = int(free) + max(own.get(lot.id, 0) - int(used.get(lot.id, 0)), 0)
        if lot.stock_location == 'finished':
            available = int(free) + max(own.get(lot.id, 0) - int(shipped.get(lot.id, 0)), 0)
            targets = {}
        else:
            targets = stock_targets(lot, [order for order in orders if order.product_id == lot.product_id], context)
            if not targets:
                continue
        if available <= 0 and lot.id not in own:
            continue
        choices.append({'lot_id': lot.id, 'product_id': lot.product_id,
            'product': f'{item.factory_code} · {item.product_name}', 'version': lot.source_version_value,
            'same_version': lot.source_version == item.source_version, 'location': lot.stock_location,
            'material': '成品' if lot.stock_location == 'finished' else lot.material_label or
                next((context['materials'][source.material_node_id] for source in targets.values()), '物料'),
            'processing_status': lot.processing_status or '', 'source_department': names.get(lot.source_department_code, '—'),
            'completed_step': lot.completed_step, 'available_quantity': available,
            'used_quantity': int(used.get(lot.id, 0)) if lot.stock_location != 'finished' else int(shipped.get(lot.id, 0)),
            'recommended_target_id': recommended_target(lot, targets, context) if lot.source_version == item.source_version else None,
            'targets': [{'id': target_id, 'label': f"{context['department_sequences'][order.department_node_id]} · {names[context['departments'][order.department_node_id]]}",
                         'source_id': targets[target_id].id}
                        for order in orders if (target_id := order.id) in targets]})
    return choices


def base_quantity(item, order, context):
    if context['departments'][order.department_node_id] == 'finished':
        return item.production_quantity
    return item.production_quantity * (
        context['product_requirements'][order.material_node_id]
        if order.material_node_id in context['parts'] else 1)


def covered_demands(items, orders, contexts, rows, lots):
    covered = {order.id: 0 for order in orders}
    by_id = {order.id: order for order in orders}
    finished = {}
    for row in rows:
        item, context = items[row['product_id']], contexts[row['product_id']]
        product_orders = [order for order in orders if order.product_id == item.product_id]
        if lots[row['lot_id']].stock_location == 'finished':
            finished[item.product_id] = finished.get(item.product_id, 0) + row['quantity']
            if finished[item.product_id] > item.order_quantity:
                raise DomainError('stock_assignment_finished_excess', '成品划拨不能超过订单数量')
            for order in product_orders:
                unit = context['product_requirements'].get(order.material_node_id, 1)
                covered[order.id] += row['quantity'] * unit
            continue
        target = by_id[row['target_work_order_id']]
        targets = stock_targets(lots[row['lot_id']], product_orders, context)
        source = targets[target.id]
        if lots[row['lot_id']].warehouse_order_id in by_id:
            continue
        vector = context['requirements'][source.material_node_id]
        predecessors = {}
        for key, successors in context['routes'].successors.items():
            for following in successors:
                predecessors.setdefault(following, set()).add(key)
        pending = [(source.material_node_id, source.department_node_id)]
        visited = {(target.material_node_id, target.department_node_id)}
        by_key = {(order.material_node_id, order.department_node_id): order for order in product_orders}
        while pending:
            key = pending.pop()
            if key in visited:
                continue
            visited.add(key)
            requirement = context['requirements'][key[0]]
            if requirement.keys() <= vector.keys():
                units = min(vector[part] // count for part, count in requirement.items())
                covered[by_key[key].id] += row['quantity'] * units
            pending.extend(predecessors.get(key, ()))
    result = {}
    for order in orders:
        base = base_quantity(items[order.product_id], order, contexts[order.product_id])
        if covered[order.id] > base:
            raise DomainError('stock_assignment_exceeds_demand', '库存划拨重复覆盖或超过生产需求，请减少成品或配件数量', status_code=409)
        result[order.id] = base - covered[order.id]
    return result


def assignment_preview(plan_id, *, department_scope):
    require_business(department_scope)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        plan = load_plan(session, plan_id)
        if plan.status != 'confirmed':
            raise DomainError('stock_assignment_plan_closed', '请先确认订单，再划拨库存', status_code=409)
        return {'revision': plan.revision, 'choices': assignment_catalog(session, plan),
                'used_by_assignment': used_assignments(session, plan.id),
                'rows': assignment_rows(session, plan.id)}


def auto_assignments(plan_id, *, department_scope):
    require_business(department_scope)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        plan = load_plan(session, plan_id)
        if plan.status != 'confirmed':
            raise DomainError('stock_assignment_plan_closed', '请先确认订单', status_code=409)
        items, orders, contexts = assignment_context(session, plan)
        choices = assignment_catalog(session, plan)
        rows = assignment_rows(session, plan.id)
        existing = {row['lot_id'] for row in rows}
        lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
            WarehouseLot.id.in_({choice['lot_id'] for choice in choices} | existing)))}
        states = execution_states(session, orders)
        floors = {order.id: execution_floor(order, contexts[order.product_id], states[order.id]) for order in orders}
        used = used_assignments(session, plan.id)
        choices.sort(key=lambda choice: (choice['location'] != 'finished', -(choice['completed_step'] or 0)))
        for choice in choices:
            if not choice['same_version'] or (choice['location'] == 'finished' and choice['lot_id'] in existing):
                continue
            target = choice['recommended_target_id']
            if choice['location'] != 'finished' and target is None:
                continue
            row = {'product_id': choice['product_id'], 'lot_id': choice['lot_id'],
                   'id': None,
                   'target_work_order_id': target, 'quantity': 0}
            factor = 1
            if target is not None:
                target_order = next(order for order in orders if order.id == target)
                context = contexts[choice['product_id']]
                if context['departments'][target_order.department_node_id] == 'finished':
                    source = stock_targets(lots[choice['lot_id']], [order for order in orders if order.product_id == choice['product_id']], context)[target]
                    factor = finished_source_units(context, source.material_node_id)
            booked = sum(row['quantity'] for row in rows if row['lot_id'] == choice['lot_id'])
            available = max(choice['available_quantity'] - booked + choice['used_quantity'], 0)
            low, high = 0, available // factor
            while low < high:
                units = (low + high + 1) // 2
                quantity = units * factor
                try:
                    demands = covered_demands(items, orders, contexts, [*rows, row | {'quantity': quantity}], lots)
                    validate_delivery_demands([*rows, row | {'quantity': quantity}], lots, orders, contexts, demands, states, used)
                    if any(demands[order.id] != order.task_quantity and demands[order.id] < floors[order.id] for order in orders):
                        high = units - 1
                    else:
                        low = units
                except DomainError:
                    high = units - 1
            if low:
                rows.append(row | {'quantity': low * factor})
        return {'revision': plan.revision, 'rows': rows, 'choices': choices, 'used_by_assignment': used}


def input_requirement(quantity_by_material, target, requirements):
    quantities = {part: 0 for part in target}
    for material, quantity in quantity_by_material.items():
        for part, units in requirements[material].items():
            quantities[part] += quantity * units
    return max(((quantities[part] + units - 1) // units for part, units in target.items()), default=0)


def execution_states(session, orders):
    ids = {order.id for order in orders}
    states = {order_id: {'incoming': {}, 'issued': 0, 'initial': 0, 'claimed': 0} for order_id in ids}
    movement = DepartmentWorkOrderMovement
    for order_id, direction, material, quantity in session.execute(select_current(movement.work_order_id,
        movement.direction, movement.input_material_node_id, func.sum(movement.quantity))
        .where(movement.work_order_id.in_(ids))
        .group_by(movement.work_order_id, movement.direction, movement.input_material_node_id)):
        if direction == 'issue':
            states[order_id]['issued'] += int(quantity)
        else:
            states[order_id]['incoming'][material] = int(quantity)
    for order_id, quantity in session.execute(select_current(QcInspection.work_order_id, func.sum(
        QcInspection.good_quantity + QcInspection.scrap_quantity + QcInspection.rework_quantity + QcInspection.lost_quantity))
        .where(QcInspection.work_order_id.in_(ids), QcInspection.source_return_id.is_(None))
        .group_by(QcInspection.work_order_id)):
        states[order_id]['initial'] = int(quantity)
    source = aliased(DepartmentWorkOrder)
    received = select_current(movement.id).where(movement.warehouse_pick_id == WarehousePick.id).exists()
    inspected = select_current(QcInspection.id).where(QcInspection.source_pick_id == WarehousePick.id).exists()
    committed = list(session.execute(select_current(WarehousePick.target_order_id, source.material_node_id,
        WarehousePick.handoff_quantity).select_from(WarehousePick)
        .join(source, source.id == WarehousePick.route_warehouse_order_id)
        .where(WarehousePick.target_order_id.in_(ids), ~received, ~inspected)).all())
    ticket = DepartmentHandoffTicket
    received = select_current(movement.id).where(movement.ticket_id == ticket.id).correlate(ticket).exists()
    inspected = select_current(QcInspection.id).where(QcInspection.source_ticket_id == ticket.id).correlate(ticket).exists()
    committed.extend(session.execute(select_current(ticket.target_work_order_id, source.material_node_id,
        ticket.quantity).select_from(ticket).join(movement, movement.id == ticket.issue_movement_id)
        .join(source, source.id == movement.work_order_id)
        .where(ticket.target_work_order_id.in_(ids), ~received, ~inspected)).all())
    for order_id, material, quantity in committed:
        incoming = states[order_id]['incoming']
        incoming[material] = incoming.get(material, 0) + int(quantity)
    for model in (GrindingAssignment, PurchaseOrder):
        for order_id, quantity in session.execute(select_current(model.work_order_id, func.sum(model.quantity))
            .where(model.work_order_id.in_(ids)).group_by(model.work_order_id)):
            states[order_id]['claimed'] = max(states[order_id]['claimed'], int(quantity))
    return states


def execution_floor(order, context, state, additional=None):
    incoming = dict(state['incoming'])
    for material, quantity in (additional or {}).items():
        incoming[material] = incoming.get(material, 0) + quantity
    if context['departments'][order.department_node_id] == 'finished':
        quantity = sum(incoming.values())
    else:
        quantity = input_requirement(incoming, context['requirements'][order.material_node_id], context['requirements'])
    if context['departments'][order.department_node_id] == 'qc':
        quantity += state['initial']
    return max(quantity, state['issued'], state['initial'], state['claimed'])


def validate_delivery_demands(rows, lots, orders, contexts, demands, states, used):
    by_id = {order.id: order for order in orders}
    incoming = {}
    for row in rows:
        if row['target_work_order_id'] is None:
            continue
        target = by_id[row['target_work_order_id']]
        context = contexts[target.product_id]
        remaining = row['quantity'] - int(used.get(row.get('id'), 0))
        if remaining <= 0:
            continue
        source = stock_targets(lots[row['lot_id']], [order for order in orders if order.product_id == target.product_id], context)[target.id]
        if context['departments'][target.department_node_id] == 'finished':
            factor = finished_source_units(context, source.material_node_id)
            if remaining % factor:
                raise DomainError('stock_assignment_whole_finished', '划拨到成品入仓的数量必须能折算为整数件成品')
            remaining //= factor
        materials = incoming.setdefault(target.id, {})
        materials[source.material_node_id] = materials.get(source.material_node_id, 0) + remaining
    for target_id, materials in incoming.items():
        target = by_id[target_id]
        if execution_floor(target, contexts[target.product_id], states[target.id], materials) > demands[target.id]:
            raise DomainError('stock_assignment_target_excess', '目标工序已有到料、待收或划拨，新增划拨超过剩余需求', status_code=409)


def normalize_assignment_rows(inputs):
    rows, finished = [], {}
    for item in inputs:
        row = item.model_dump()
        if row['target_work_order_id'] is not None:
            rows.append(row)
            continue
        if row['id'] is not None:
            raise DomainError('stock_assignment_identity', '成品划拨不填写配件划拨编号')
        key = (row['product_id'], row['lot_id'])
        if key in finished:
            finished[key]['quantity'] += row['quantity']
        else:
            finished[key] = row
    return [*rows, *finished.values()]


def assignment_totals(rows):
    totals = {}
    for row in rows:
        totals[row['lot_id']] = totals.get(row['lot_id'], 0) + row['quantity']
    return totals


def save_assignments(plan_id, payload, *, department_scope, actor_user_id):
    require_business(department_scope)
    with SessionLocal.begin() as session:
        plan = load_plan(session, plan_id, for_update=True)
        if plan.status != 'confirmed' or plan.revision != payload.expected_revision:
            raise DomainError('stock_assignment_plan_changed', '订单状态或修订号已变化，请刷新后重试', status_code=409)
        previous = assignment_rows(session, plan.id)
        rows = normalize_assignment_rows(payload.rows)
        ids = {row['lot_id'] for row in previous + rows}
        lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
            WarehouseLot.id.in_(ids)).order_by(WarehouseLot.id).with_for_update())}
        if lots.keys() != ids:
            raise DomainError('stock_assignment_unavailable', '所选库存已失效，请刷新后重新划拨', status_code=409)
        choices = {row['lot_id']: row for row in assignment_catalog(session, plan)}
        items, orders, contexts = assignment_context(session, plan)
        old = {assignment_key(row): row for row in previous}
        persisted = [row for row in rows if row['id'] is not None]
        if len({row['id'] for row in persisted}) != len(persisted):
            raise DomainError('stock_assignment_duplicate_id', '同一划拨明细不能重复提交')
        for row in persisted:
            original = old.get(assignment_key(row))
            if original is None or (original['product_id'], original['lot_id']) != (row['product_id'], row['lot_id']):
                raise DomainError('stock_assignment_identity', '划拨明细不属于此订单或批次', status_code=409)
        new = {assignment_key(row): row for row in rows if row['id'] is not None or row['target_work_order_id'] is None}
        consumed = used_assignments(session, plan.id)
        shipped = dict(session.execute(select(SalesShipmentAllocation.lot_id,
            func.sum(SalesShipmentAllocation.reserved_quantity)).join(SalesShipment,
            SalesShipment.id == SalesShipmentAllocation.shipment_id).where(SalesShipment.production_plan_id == plan.id)
            .group_by(SalesShipmentAllocation.lot_id)).all())
        for key, original in old.items():
            used = int(consumed.get(original['id'], 0)) if original['id'] is not None else int(shipped.get(original['lot_id'], 0))
            changed = new.get(key)
            if used and (changed is None or changed['quantity'] < used or changed['target_work_order_id'] != original['target_work_order_id']):
                raise DomainError('stock_assignment_already_issued', '此划拨已生成出料交接票，请先撤回交接后再释放或修改目标', status_code=409)
            if items[original['product_id']].freeze_note is not None and original != changed:
                raise DomainError('stock_assignment_frozen', '冻结产品的划拨请先解冻再调整', status_code=409)
        for row in rows:
            if row == old.get(assignment_key(row)):
                continue
            choice = choices.get(row['lot_id'])
            if choice is None or choice['product_id'] != row['product_id']:
                raise DomainError('stock_assignment_unavailable', '库存不可划拨，请刷新', status_code=409)
            if choice['location'] == 'finished':
                if row['target_work_order_id'] is not None:
                    raise DomainError('stock_assignment_finished_target', '成品划拨不选择生产部门')
            elif row['target_work_order_id'] not in {target['id'] for target in choice['targets']}:
                raise DomainError('stock_assignment_target', '目标工序不能接收此物料')
        totals = assignment_totals(rows)
        for lot_id, quantity in totals.items():
            choice = choices.get(lot_id)
            if choice is not None and quantity > choice['available_quantity'] + choice['used_quantity']:
                raise DomainError('stock_assignment_unavailable', '同批库存的多条划拨合计超过可用数量，请减少数量', status_code=409)
        demands = covered_demands(items, orders, contexts, rows, lots)
        states = execution_states(session, orders)
        validate_delivery_demands(rows, lots, orders, contexts, demands, states, consumed)
        for order in orders:
            if demands[order.id] != order.task_quantity and demands[order.id] < execution_floor(order, contexts[order.product_id], states[order.id]):
                raise DomainError('stock_assignment_active_demand', '调整后的需求小于已执行或待收数量，请减少划拨或先撤回后续操作', status_code=409)
        records = {row.id: row for row in session.scalars(select(PlanMaterialStockAllocation).where(
            PlanMaterialStockAllocation.production_plan_id == plan.id))}
        retained = {row['id'] for row in persisted}
        for record in records.values():
            if record.id not in retained:
                record.quantity = 0
            else:
                record.quantity = min(record.quantity, new[('material', record.id)]['quantity'])
        session.execute(delete(PlanFinishedStockAllocation).where(PlanFinishedStockAllocation.production_plan_id == plan.id))
        # Release editable portions before applying increases on the same lot.
        session.flush()
        for row in rows:
            lot = lots[row['lot_id']]
            values = {'production_plan_id': plan.id, 'product_id': row['product_id'],
                      'lot_id': lot.id, 'quantity': row['quantity']}
            if lot.stock_location == 'finished':
                session.add(PlanFinishedStockAllocation(**values))
            else:
                target = next(order for order in orders if order.id == row['target_work_order_id'])
                sources = stock_targets(lot, [order for order in orders if order.product_id == target.product_id], contexts[target.product_id])
                values.update(target_work_order_id=target.id, source_work_order_id=sources[target.id].id)
                if row['id'] is None:
                    session.add(PlanMaterialStockAllocation(**values))
                else:
                    for field, value in values.items():
                        setattr(records[row['id']], field, value)
        for item in items.values():
            item.finished_stock_quantity = sum(row['quantity'] for row in rows if
                row['product_id'] == item.product_id and lots[row['lot_id']].stock_location == 'finished')
        for order in orders:
            order.task_quantity = demands[order.id]
        plan.revision += 1
        plan.updated_at = utc_now()
        session.flush()
        sync_warehouse_handoffs(session, plan.id, actor_user_id=actor_user_id)
        return {'revision': plan.revision}


def require_reopen_stock(session, plan):
    rows = assignment_rows(session, plan.id)
    ids = {row['lot_id'] for row in rows}
    lots = list(session.scalars(select_current(WarehouseLot).where(
        WarehouseLot.id.in_(ids)).order_by(WarehouseLot.id).with_for_update()))
    balances = lot_balances()
    free = dict(session.execute(select(balances.c.lot_id, balances.c.available).where(
        balances.c.lot_id.in_({lot.id for lot in lots}))).all())
    usage = material_usage()
    consumed = dict(session.execute(select(usage.c.lot_id, usage.c.quantity).where(usage.c.production_plan_id == plan.id)).all())
    for lot, quantity in session.execute(select(SalesShipmentAllocation.lot_id, func.sum(SalesShipmentAllocation.reserved_quantity))
        .join(SalesShipment, SalesShipment.id == SalesShipmentAllocation.shipment_id)
        .where(SalesShipment.production_plan_id == plan.id).group_by(SalesShipmentAllocation.lot_id)):
        consumed[lot] = int(quantity)
    if any(quantity - int(consumed.get(lot_id, 0)) > free.get(lot_id, -1)
           for lot_id, quantity in assignment_totals(rows).items()):
        raise DomainError('stock_assignment_reopen_shortage', '原划拨库存已被其他订单使用，当前无法恢复订单', status_code=409)
