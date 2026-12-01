"""Match stock checkpoints by physical material and their complete route prefix."""

import json
from hashlib import sha256

from domain.warehouse import material_stock_key


def route_prefixes(context):
    routes, ranks = context['routes'].successors, context['ranks']
    predecessors = {key: [] for key in routes}
    for source, targets in routes.items():
        for target in targets:
            if ranks[source[1]] < ranks[target[1]]:
                predecessors[target].append(source)
    signatures = {}
    for key in sorted(routes, key=lambda node: (ranks[node[1]], node)):
        value = [material_stock_key(context, key[0]), context['departments'][key[1]],
            context['department_labels'][key[1]], sorted(signatures[parent] for parent in predecessors[key])]
        signatures[key] = sha256(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    return signatures


def stock_route_pairs(source_context, target_context, checkpoint, material_key, *, source_prefixes=None, target_prefixes=None):
    source_prefixes = route_prefixes(source_context) if source_prefixes is None else source_prefixes
    target_prefixes = route_prefixes(target_context) if target_prefixes is None else target_prefixes
    if checkpoint not in source_prefixes or material_stock_key(source_context, checkpoint[0]) != material_key:
        return []
    signature = source_prefixes[checkpoint]
    if checkpoint in target_prefixes:
        matches = [checkpoint] if target_prefixes[checkpoint] == signature else []
    else:
        matches = [key for key, value in target_prefixes.items() if value == signature]
    if len(matches) != 1:
        return []
    origin = matches[0]
    departments, ranks = target_context['departments'], target_context['ranks']
    result = []
    if departments[origin[1]] not in {'warehouse', 'purchase', 'finished'}:
        result.append((origin, origin))
    pending, visited = [origin], set()
    while pending:
        source = pending.pop()
        if source in visited or material_stock_key(target_context, source[0]) != material_key:
            continue
        visited.add(source)
        for target in sorted(target_context['routes'].successors[source]):
            if ranks[target[1]] <= ranks[source[1]]:
                continue
            code = departments[target[1]]
            if code == 'warehouse' and target[1] not in target_context['required_warehouse_nodes']:
                pending.append(target)
            elif code != 'purchase':
                result.append((source, target))
    return sorted(set(result))
