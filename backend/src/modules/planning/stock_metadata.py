"""Persist the version and exact completed route checkpoint of physical stock."""

from modules.planning.persistence import ProductionPlanItem
from modules.planning.snapshots import item_key


def stock_metadata(session, order, context):
    item = session.get(ProductionPlanItem, item_key(order))
    return {
        'source_version': item.source_version,
        'source_version_value': item.source_version_value,
        'completed_material_node_id': order.material_node_id,
        'completed_department_node_id': order.department_node_id,
        'completed_step': context['department_sequences'][order.department_node_id],
        'completed_department_code': context['departments'][order.department_node_id],
    }
