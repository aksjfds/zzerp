"""Ticket reads and direct work-order destination choices."""

from database import SessionLocal
from domain.warehouse import finished_source_units
from sqlalchemy import select

from modules.errors import DomainError
from modules.organization.read_api import allows_receipts, operation_names
from modules.planning.assignment_totals import load_assignment, remaining_quantity
from modules.planning.issue_limits import (
    available_components,
    available_issue_quantity,
    plan_output_remaining,
    qc_issue_quantity,
    require_component_material,
)
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    route_references,
)
from modules.planning.quality_stock import quality_stock_by_source
from modules.planning.work_order_access import load_material_order, require_workshop


def ticket_number(ticket_id):
    return f"JT-{ticket_id:08d}"


def order_context(session, order):
    context = handoff_contexts(session, {item_key(order)})[item_key(order)]
    key = (order.material_node_id, order.department_node_id)
    if key not in context["routes"].successors:
        raise DomainError("handoff_route_missing", "工单与计划执行路线不一致", status_code=409)
    return context, key


def get_handoff_options(order_id, *, department_scope, assignment_id=None, output_material_node_id=None):
    with SessionLocal() as session:
        order = load_material_order(session, order_id, department_scope)
        context, key = order_context(session, order)
        if output_material_node_id is not None:
            require_component_material(order, context, output_material_node_id)
            if assignment_id is not None:
                raise DomainError('component_assignment', '配件转仓不能关联派工单')
        plan = session.get(ProductionPlan, order.production_plan_id)
        completed = plan.status == 'completed'
        destinations = context['routes'].successors[key]
        warehouse_destinations = {key for key in destinations if context['departments'][key[1]] in {'warehouse', 'finished'}}
        frozen = session.get(ProductionPlanItem, item_key(order)).freeze_note is not None or (completed and (output_material_node_id is not None or not warehouse_destinations))
        if output_material_node_id is not None and not frozen and not completed:
            raise DomainError('component_transfer_unfrozen', '计划产品冻结后才允许配件转入半成品仓', status_code=409)
        candidates = list(session.scalars(select(DepartmentWorkOrder).where(
            DepartmentWorkOrder.production_plan_id == order.production_plan_id,
            DepartmentWorkOrder.plan_item_id == order.plan_item_id)))
        by_key = {(o.material_node_id, o.department_node_id): o for o in candidates}
        destination_keys = () if frozen else warehouse_destinations if completed else destinations
        if set(destination_keys) - by_key.keys():
            raise DomainError("handoff_target_unarranged", "路线下一步尚未安排工单，请业务部检查计划", status_code=409)
        refs = route_references(session, item_keys={item_key(order)})
        names = context['department_labels']
        department = refs[(*item_key(order), *key)].department_code
        targets = []
        for target_key in sorted(destination_keys):
            target = by_key[target_key]
            ref = refs[(*item_key(order), *target_key)]
            finished = ref.department_code == 'finished'
            factor = finished_source_units(context, order.material_node_id) if finished else 1
            occurrence = context['department_occurrences'][target_key]
            occurrence_label = f' · 第{occurrence}次' if occurrence > 1 else ''
            targets.append({"is_warehouse": ref.department_code in {"warehouse", "finished"},
                            "requires_processing_status": department == "qc" and ref.department_code == "warehouse",
                            "is_finished": finished, "source_units_per_item": factor, "id": target.id, "label": f"{names[target.department_node_id]}{occurrence_label} · {'成品' if finished else ref.part_name}",
                            "department_name": names[target.department_node_id],
                            "can_piecework": department == 'grinding' and ref.department_code == 'qc'})
        department = refs[(*item_key(order), *key)].department_code
        available = (available_components(session, order, context).get(output_material_node_id, 0) if output_material_node_id is not None
                     else available_issue_quantity(session, order, context, department))
        if assignment_id is not None:
            assignment = load_assignment(session, assignment_id, order)
            require_workshop(department_scope, assignment.workshop_code)
            remaining = remaining_quantity(session, assignment)
            available = min(remaining, available + remaining)
        if output_material_node_id is None and not frozen and not completed:
            quota = plan_output_remaining(session, order, department)
            available = quota if available is None else min(available, quota)
        sources = quality_stock_by_source(session, order.id) if department == 'qc' else {}
        source_names = operation_names(session, set(sources))
        return {"freeze_to_warehouse": frozen, "warehouse_quality_sources": [{"code": code, "name": source_names[code], "available_quantity": str(quantity)}
                    for code, quantity in sorted(sources.items())], "available_scrap_quantity": str(qc_issue_quantity(session, order.id, 'scrap')) if department == 'qc' else None, "targets": targets, "can_receive": allows_receipts(department),
                "available_issue_quantity": str(available) if available is not None else None}
