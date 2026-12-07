"""Direct transfer destinations derived from an immutable graph value."""

from collections import defaultdict
from dataclasses import dataclass

from domain.process_flow import material_routes


@dataclass(frozen=True)
class HandoffRoutes:
    successors: dict[tuple[str, str], frozenset[tuple[str, str]]]


def department_occurrences(routes: HandoffRoutes, departments: dict[str, str | tuple[str, str | None]], ranks: dict[str, int]):
    predecessors = {key: set() for key in routes.successors}
    for source, targets in routes.successors.items():
        for target in targets:
            # Back edges retain the existing first-traversal interpretation of cycles.
            if ranks[source[1]] < ranks[target[1]]:
                predecessors[target].add(source)
    counts, occurrences = {}, {}
    for key in sorted(predecessors, key=lambda item: (ranks[item[1]], item[0])):
        inherited = {}
        for source in predecessors[key]:
            for code, count in counts[source].items():
                inherited[code] = max(inherited.get(code, 0), count)
        code = departments[key[1]]
        inherited[code] = inherited.get(code, 0) + 1
        counts[key], occurrences[key] = inherited, inherited[code]
    return occurrences


def resolve_handoff_routes(flow) -> HandoffRoutes:
    routes = material_routes(flow)
    nodes = {node.id: node for node in flow.nodes}
    by_department = defaultdict(list)
    for route in routes:
        by_department[route.department_node_id].append(route)
    successors = {(route.material_node_id, route.department_node_id): set() for route in routes}
    for edge in flow.edges:
        if nodes[edge.source_node_id].type == "part":
            continue
        for source in by_department[edge.source_node_id]:
            for target in by_department[edge.target_node_id]:
                same_material = source.material_node_id == target.material_node_id
                merges_input = (target.material_node_id == target.department_node_id
                                and set(source.part_node_ids) <= set(target.part_node_ids))
                if same_material or merges_input:
                    successors[(source.material_node_id, source.department_node_id)].add(
                        (target.material_node_id, target.department_node_id))
    return HandoffRoutes({key: frozenset(value) for key, value in successors.items()})

