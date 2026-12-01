"""Persist the version and exact source route checkpoint of physical stock."""

from modules.planning.persistence import ProductionPlanItem
from modules.planning.plan_design import item_key


def stock_source_labels(session, lots, names):
    lots = list(lots)
    return {lot.id: (f'{names.get(lot.source_department_code, "—")}QC'
                    if lot.completed_department_code == 'qc' and lot.source_department_code != 'qc'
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
