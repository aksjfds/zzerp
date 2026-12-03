from typing import Literal

from domain.errors import DomainViolation

OutsourceProcess = Literal['etching', 'oil_filling', 'plating', 'polishing', 'cnc', 'resin_dropping', 'rubber_coating']
OUTSOURCE_PROCESS_NAMES: dict[OutsourceProcess, str] = {
    'etching': '蚀字',
    'oil_filling': '填油',
    'plating': '电镀',
    'polishing': '抛光',
    'cnc': 'CNC',
    'resin_dropping': '滴胶',
    'rubber_coating': '包胶',
}
OUTSOURCE_PROCESS_BY_NODE_LABEL = {f'外发{name}': process for process, name in OUTSOURCE_PROCESS_NAMES.items()}


def validate_outsource_processes(flow):
    for node in flow.nodes:
        if node.type == 'department' and node.department_code == 'outsource' and node.label not in OUTSOURCE_PROCESS_BY_NODE_LABEL:
            raise DomainViolation('outsource_process_required', '请为外发加工节点选择工序', 'process_flow.nodes', node.id)
