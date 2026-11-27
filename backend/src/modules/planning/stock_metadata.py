"""Persist the version and exact completed route checkpoint of physical stock."""

from sqlalchemy import select

from modules.planning.persistence import DepartmentWorkOrder, ProductionPlanItem
from modules.planning.snapshots import item_key, order_department_filter


def stock_source_labels(session, lots, names):
    lots = list(lots)
    frozen_orders = {lot.warehouse_order_id for lot in lots if lot.frozen_issue_id is not None}
    qc_orders = set(session.scalars(select(DepartmentWorkOrder.id).where(
        DepartmentWorkOrder.id.in_(frozen_orders), order_department_filter('qc')))) if frozen_orders else set()
    return {lot.id: (f'{names.get(lot.source_department_code, "—")}QC'
                    if (lot.frozen_issue_id is not None and lot.warehouse_order_id in qc_orders) or (lot.cleanup_handoff_id is not None and lot.completed_department_code == 'qc')
                    else names.get(lot.source_department_code)) for lot in lots}


def stock_metadata(session, order, context, *, material_node_id=None):
    item = session.get(ProductionPlanItem, item_key(order))
    return {
        'version': item.version,
        'version_value': item.version_value,
        'completed_material_node_id': material_node_id or order.material_node_id,
        'completed_department_node_id': order.department_node_id,
        'completed_department_code': context['departments'][order.department_node_id],
    }
