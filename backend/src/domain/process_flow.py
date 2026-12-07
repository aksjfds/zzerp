"""Graph integrity and department reachability from explicit part origins."""

from dataclasses import dataclass

from domain.errors import DomainViolation
from domain.production_operations import OPERATIONS


def validate_process_flow(flow):
    node_ids = set()
    part_ids = set()
    for node in flow.nodes:
        if node.id in node_ids:
            raise DomainViolation("duplicate_flow_node", "节点 ID 不能重复", "process_flow.nodes", node.id)
        node_ids.add(node.id)
        if node.type == "part":
            if node.bom_item_id in part_ids:
                raise DomainViolation("duplicate_part_node", "同一配件只能有一个起点节点", "process_flow.nodes", node.id)
            part_ids.add(node.bom_item_id)
        elif node.department_code not in OPERATIONS:
            raise DomainViolation('invalid_production_operation', '流程图引用的工序不存在', 'process_flow.nodes', node.id)
        elif node.requires_warehouse_receipt and node.department_code != 'warehouse':
            raise DomainViolation('invalid_warehouse_receipt', '仅仓库节点可以要求入库', 'process_flow.nodes', node.id)
        elif node.inspection_type is not None and node.department_code != 'qc':
            raise DomainViolation('invalid_inspection_type', '只有 QC 节点可以设置检验类型', 'process_flow.nodes', node.id)
    nodes = {node.id: node for node in flow.nodes}
    edge_ids = set()
    for edge in flow.edges:
        if edge.id in edge_ids or edge.id in node_ids:
            raise DomainViolation("duplicate_flow_edge", "连线 ID 不能重复", "process_flow.edges", edge.id)
        edge_ids.add(edge.id)
        if edge.source_node_id not in nodes or edge.target_node_id not in nodes:
            raise DomainViolation("flow_endpoint_missing", "连线必须引用存在的节点", "process_flow.edges", edge.id)
        if nodes[edge.target_node_id].type == "part":
            raise DomainViolation("part_node_is_origin", "配件节点是路线起点，不能连接输入线", "process_flow.edges", edge.id)
    validate_node_operations(nodes, flow.edges)
    return flow


def require_inspection_types(flow):
    for node in flow.nodes:
        if node.type == 'department' and node.department_code == 'qc' and node.inspection_type is None:
            raise DomainViolation('inspection_type_required', '请选择 QC 节点的检验类型', 'process_flow.nodes', node.id)


def validate_node_operations(nodes, edges):
    groups = {}
    for step in nodes.values():
        if step.type != 'department' or step.operation_owner_id is None:
            continue
        owner_id = step.operation_owner_id
        owner = nodes.get(owner_id)
        if (owner is None or owner.type != 'department' or owner.operation_owner_id is not None
                or owner.department_code in {'finished', step.department_code} or step.department_code not in {'qc', 'warehouse'}):
            raise invalid_node_operations(owner_id)
        groups.setdefault(owner_id, {})[step.id] = step.department_code
    if not groups:
        return

    step_ids = {node_id for steps in groups.values() for node_id in steps}
    incoming_counts = dict.fromkeys(step_ids, 0)
    outgoing = {node_id: [] for node_id in groups.keys() | step_ids}
    for edge in edges:
        if edge.target_node_id in step_ids:
            incoming_counts[edge.target_node_id] += 1
        if edge.source_node_id in outgoing:
            outgoing[edge.source_node_id].append(edge.target_node_id)

    for owner_id, steps in groups.items():
        if len(steps) != len(set(steps.values())) or any(incoming_counts[step] != 1 for step in steps):
            raise invalid_node_operations(owner_id)
        remaining = set(steps)
        current = owner_id
        while remaining:
            next_ids = outgoing[current]
            if len(next_ids) != 1 or next_ids[0] not in remaining:
                raise invalid_node_operations(owner_id)
            current = next_ids[0]
            remaining.remove(current)


def invalid_node_operations(owner_id):
    return DomainViolation('invalid_node_operations', 'QC和入库必须按顺序接在所属部门之后，再连接下游', 'process_flow.nodes', owner_id)


def reachable_department_pairs(flow) -> list[tuple[str, str]]:
    validate_process_flow(flow)
    nodes = {node.id: node for node in flow.nodes}
    outgoing = {}
    for edge in flow.edges:
        outgoing.setdefault(edge.source_node_id, []).append(edge.target_node_id)
    pairs = set()
    for part in flow.nodes:
        if part.type != "part":
            continue
        pending = list(outgoing.get(part.id, []))
        visited = set()
        while pending:
            node_id = pending.pop()
            if node_id in visited:
                continue
            visited.add(node_id)
            if nodes[node_id].type == "department":
                pairs.add((part.id, node_id))
            pending.extend(outgoing.get(node_id, []))
    return sorted(pairs)


@dataclass(frozen=True)
class MaterialRoute:
    material_node_id: str
    department_node_id: str
    part_node_ids: tuple[str, ...]


def material_routes(flow) -> list[MaterialRoute]:
    pairs = reachable_department_pairs(flow)
    nodes = {node.id: node for node in flow.nodes}
    incoming = {key: set() for key in nodes}
    outgoing = {key: set() for key in nodes}
    for edge in flow.edges:
        incoming[edge.target_node_id].add(edge.source_node_id)
        outgoing[edge.source_node_id].add(edge.target_node_id)
    indegrees = {key: len(value) for key, value in incoming.items()}
    pending = sorted(key for key, degree in indegrees.items() if not degree)
    ordered = []
    while pending:
        key = pending.pop()
        ordered.append(key)
        for target in sorted(outgoing[key]):
            indegrees[target] -= 1
            if not indegrees[target]:
                pending.append(target)
    if len(ordered) != len(nodes):
        merge_nodes = {node.id for node in flow.nodes if node.type == 'department'
                       and node.department_code in {'laser', 'assembly'}}
        if any(sum(department == key for part, department in pairs) > 1 for key in merge_nodes):
            raise DomainViolation('assembly_cycle', '包含多配件汇合的流程不能有循环，请明确装配先后顺序', 'process_flow.edges')
        return [MaterialRoute(part, department, (part,)) for part, department in pairs]
    outputs = {}
    routes = []
    for key in ordered:
        node = nodes[key]
        if node.type == 'part':
            outputs[key] = {key: (key,)}
            continue
        materials = {}
        for source in sorted(incoming[key]):
            materials.update(outputs[source])
        if node.department_code in {'laser', 'assembly'} and len(materials) > 1:
            parts = [part for members in materials.values() for part in members]
            if len(parts) != len(set(parts)):
                raise DomainViolation('assembly_overlapping_inputs', '汇合物料重复包含同一配件，请调整路线', 'process_flow.nodes', key)
            materials = {key: tuple(sorted(parts))}
        outputs[key] = materials
        routes.extend(MaterialRoute(origin, key, members) for origin, members in sorted(materials.items()))
    return routes
