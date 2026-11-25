"""Shared stock balance and material labels used by order stock views."""

from domain.warehouse import material_stock_key

from modules.planning.current_records import select_current
from modules.planning.warehouse_stock import lot_balances


def available_lot_quantities(session, ids):
    if not ids:
        return {}
    balances = lot_balances()
    return {row.lot_id: int(row.available) for row in session.execute(
        select_current(balances).where(balances.c.lot_id.in_(ids)))}


def material_stock_labels(context):
    return {material_stock_key(context, material): name for material, name in context['materials'].items()}
