"""Physical material identity independent of plan snapshot node IDs."""

import json
from hashlib import sha256

from domain.errors import DomainViolation

STOCK_LOCATIONS = {'transit': '半成品仓', 'finished': '成品仓', 'scrap': '报废仓'}


def material_stock_key(context, material_id: str) -> str:
    parts = context['parts']
    if material_id in parts:
        identity = ['part', parts[material_id]['part_no']]
    else:
        identity = ['assembly', sorted((parts[part]['part_no'], units)
                    for part, units in context['requirements'][material_id].items())]
    canonical = json.dumps(identity, ensure_ascii=False, separators=(',', ':'))
    return sha256(canonical.encode('utf-8')).hexdigest()


def finished_stock_key(product_id, version):
    identity = json.dumps(['finished', product_id, version], separators=(',', ':'))
    return sha256(identity.encode('utf-8')).hexdigest()


def finished_source_units(context, material_id):
    target = context['product_requirements']
    incoming = context['requirements'][material_id]
    if not target or incoming.keys() != target.keys() or any(target[part] % units for part, units in incoming.items()):
        raise DomainViolation('finished_product_incomplete', '交给成品入仓的上游必须包含完整产品组成，不能把部分配件当成成品', status_code=409)
    factors = {target[part] // units for part, units in incoming.items()}
    if len(factors) != 1:
        raise DomainViolation('finished_product_units', '上游物料不能按整件产品换算', status_code=409)
    return factors.pop()


def handoff_quantity(source_quantity, source_units_per_item):
    if source_quantity % source_units_per_item:
        raise DomainViolation('finished_quantity_not_whole', '交接数量必须能换算成整数件成品', path='quantity')
    return source_quantity // source_units_per_item
