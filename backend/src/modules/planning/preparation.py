"""Plan-owned component preparation choices and deterministic short routes."""

from dataclasses import asdict
from itertools import pairwise
from json import dumps
from uuid import NAMESPACE_URL, uuid5

from database import SessionLocal
from domain.process_flow import validate_process_flow
from schemas.engineering import ProcessFlowPayload

from modules.engineering.product_reference_api import (
    capture_product_snapshot,
    get_product_reference,
)
from modules.errors import DomainError
from modules.planning.persistence import ProductionPlanItem


def part_choices(flow, bom):
    nodes = {node['id']: node for node in flow['nodes']}
    parts = {part['id']: part for part in bom}
    result = []
    for node in flow['nodes']:
        if node['type'] != 'part':
            continue
        part = parts[node['bom_item_id']]
        targets = {edge['target_node_id'] for edge in flow['edges'] if edge['source_node_id'] == node['id']}
        departments = [nodes[key] for key in sorted(targets) if nodes[key]['type'] == 'department'
                       and nodes[key]['department_code'] not in {'warehouse', 'finished'}]
        result.append({'part_node_id': node['id'], 'part_no': part['part_no'], 'part_name': part['part_name'],
                       'first_departments': [{'id': target['id'], 'name': target['label'], 'code': target['department_code']} for target in departments]})
    return sorted(result, key=lambda part: (part['part_no'], part['part_node_id']))


def normalize_preparation_parts(flow, bom, selections):
    choices = {part['part_node_id']: part for part in part_choices(flow, bom)}
    normalized = []
    seen = set()
    for selection in selections:
        part = choices.get(selection['part_node_id'])
        if part is None or selection['part_node_id'] in seen:
            raise DomainError('preparation_part_invalid', '请选择该版本中不重复的配件')
        first = next((target for target in part['first_departments'] if target['id'] == selection['first_department_node_id']), None)
        if first is None:
            raise DomainError('preparation_first_step_invalid', f'{part["part_name"]}：请选择流程图中该配件的一个有效首步')
        seen.add(selection['part_node_id'])
        normalized.append({**selection, 'part_no': part['part_no'], 'part_name': part['part_name'],
                           'first_department_name': first['name'], 'first_department_code': first['code']})
    return normalized


def preparation_flow(flow, bom, selections):
    selections = normalize_preparation_parts(flow, bom, selections)
    originals = {node['id']: node for node in flow['nodes']}
    nodes, edges = [], []
    for index, part in enumerate(selections):
        source = originals[part['part_node_id']]
        first = originals[part['first_department_node_id']]
        token = uuid5(NAMESPACE_URL, 'preparation:' + dumps([source['id'], first['id']], ensure_ascii=False)).hex
        row = [dict(source, x=0, y=index * 260),
               dict(first, id=f'prep-first-{token}', x=360, y=index * 260)]
        if first['department_code'] != 'qc':
            row.append({'id': f'prep-qc-{token}', 'type': 'department', 'department_code': 'qc', 'label': 'QC部', 'x': 720, 'y': index * 260})
        row.append({'id': f'prep-stock-{token}', 'type': 'department', 'department_code': 'warehouse', 'label': '仓库部', 'x': 1080, 'y': index * 260})
        nodes.extend(row)
        edges.extend({'id': f'prep-edge-{token}-{step}', 'edge_type': 'polyline', 'source_node_id': start['id'], 'target_node_id': end['id']}
                     for step, (start, end) in enumerate(pairwise(row)))
    result = {'schema_version': flow['schema_version'], 'nodes': nodes, 'edges': edges}
    validate_process_flow(ProcessFlowPayload.model_validate(result))
    return result


def execution_flow(item):
    return preparation_flow(item.process_flow_snapshot, item.bom_snapshot, item.preparation_parts) if item.preparation_parts else item.process_flow_snapshot


def preparation_options(product_id, version, plan_id=None):
    with SessionLocal() as session:
        previous = session.get(ProductionPlanItem, (plan_id, product_id)) if plan_id else None
        if previous is not None and previous.version == version:
            return part_choices(previous.process_flow_snapshot, previous.bom_snapshot)
        product = get_product_reference(session, product_id)
        if product is None:
            raise DomainError('product_missing', '产品不存在', status_code=404)
        snapshot = capture_product_snapshot(session, product_id, product.customer_id, version)
        return part_choices(snapshot.process_flow_snapshot, [asdict(part) for part in snapshot.bom_snapshot])
