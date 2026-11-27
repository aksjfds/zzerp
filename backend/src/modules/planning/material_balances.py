"""Exact physical component balances in their original units."""

from modules.errors import DomainError


def held_components(context, order, incoming, issued, issued_components=None):
    required = context['requirements'][order.material_node_id]
    quantities = {part: -issued * units for part, units in required.items()}
    for material, quantity in incoming.items():
        for part, units in context['requirements'][material].items():
            if part not in quantities:
                raise DomainError('held_material_inconsistent', '在部物料组成与工单不一致', status_code=409)
            quantities[part] += int(quantity) * units
    for part, quantity in (issued_components or {}).items():
        quantities[part] -= quantity
    return {part: quantity for part, quantity in quantities.items() if quantity > 0}

