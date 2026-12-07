"""Plan-owned component preparation choices and deterministic short routes."""

from itertools import pairwise
from json import dumps
from uuid import NAMESPACE_URL, uuid5

from database import SessionLocal
from domain.process_flow import validate_process_flow
from schemas.engineering import ProcessFlowPayload

from modules.engineering.product_reference_api import read_product_design
from modules.errors import DomainError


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


def validate_preparation_parts(flow, bom, selections):
    choices = {part['part_node_id']: part for part in part_choices(flow, bom)}
    seen = set()
    for selection in selections:
        part = choices.get(selection['part_node_id'])
        if part is None or selection['part_node_id'] in seen:
            raise DomainError('preparation_part_invalid', '请选择该版本中不重复的配件')
        first = next((target for target in part['first_departments'] if target['id'] == selection['first_department_node_id']), None)
        if first is None:
            raise DomainError('preparation_first_step_invalid', f'{part["part_name"]}：请选择流程图中该配件的一个有效首步')
        seen.add(selection['part_node_id'])


def preparation_details(flow, bom, selections):
    choices = {part['part_node_id']: part for part in part_choices(flow, bom)}
    for selection in selections:
        part = choices.get(selection['part_node_id'])
        first = next((target for target in part['first_departments'] if target['id'] == selection['first_department_node_id']), None) if part else None
        yield {**selection, 'part_no': part['part_no'] if part else '—',
               'part_name': part['part_name'] if part else '配件已移除',
               'first_department_name': first['name'] if first else '首步待重选',
               'first_department_code': first['code'] if first else ''}


def preparation_flow(flow, bom, selections):
    validate_preparation_parts(flow, bom, selections)
    originals = {node['id']: node for node in flow['nodes']}
    nodes, edges = [], []
    for index, part in enumerate(selections):
        source = originals[part['part_node_id']]
        first = originals[part['first_department_node_id']]
        token = uuid5(NAMESPACE_URL, 'preparation:' + dumps([source['id'], first['id']], ensure_ascii=False)).hex
        row = [dict(source, x=0, y=index * 260),
               dict(first, id=f'prep-first-{token}', x=360, y=index * 260)]
        if first['department_code'] != 'qc':
            row.append({'id': f'prep-qc-{token}', 'type': 'department', 'department_code': 'qc', 'inspection_type': 'IPQC', 'label': 'IPQC', 'x': 720, 'y': index * 260})
        row.append({'id': f'prep-stock-{token}', 'type': 'department', 'department_code': 'warehouse', 'label': '入库', 'x': 1080, 'y': index * 260})
        nodes.extend(row)
        edges.extend({'id': f'prep-edge-{token}-{step}', 'edge_type': 'polyline', 'source_node_id': start['id'], 'target_node_id': end['id']}
                     for step, (start, end) in enumerate(pairwise(row)))
    result = {'schema_version': flow['schema_version'], 'nodes': nodes, 'edges': edges}
    validate_process_flow(ProcessFlowPayload.model_validate(result))
    return result


def preparation_options(product_id, version):
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        return part_choices(*read_product_design(session, product_id, version))
