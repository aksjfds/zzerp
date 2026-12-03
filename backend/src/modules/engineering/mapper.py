from domain.time import business_iso
from schemas.engineering import ProcessFlowPayload

from modules.engineering.persistence import Product, ProductBom, ProductVersion
from modules.engineering.routing import assembly_generation_routes, validate_nodes


def serialize_bom(item: ProductBom) -> dict:
    return {
        "id": item.id,
        "product_id": item.product_id,
        "product_version": item.product_version,
        "part_name": item.part_name,
        "part_no": item.part_no,
        "pcs": item.pcs,
        "remark": item.remark or "",
        "sort_order": item.sort_order,
    }


def serialize_assembly_bom(flow: ProcessFlowPayload, bom_items: list[ProductBom], factory_code: str) -> list[dict]:
    nodes = {node.id: node for node in flow.nodes}
    bom = {item.id: item for item in bom_items}
    labels = flow.assembly_bom_labels or {}
    routes = assembly_generation_routes(flow)
    occupied = {item.part_no for item in bom_items}
    occupied.update(custom.assembly_no for node_id, custom in labels.items() if node_id in routes and custom.assembly_no)
    assemblies = []
    for suffix, (node_id, route) in enumerate(routes.items(), start=81):
        department = nodes[node_id]
        custom = labels.get(node_id)
        parts = sorted((bom[nodes[node_id].bom_item_id] for node_id in route.part_node_ids), key=lambda part: part.part_no)
        assembly_no = custom.assembly_no if custom else None
        if not assembly_no:
            while f'{factory_code}-{suffix}' in occupied:
                suffix += 1
            assembly_no = f'{factory_code}-{suffix}'
            occupied.add(assembly_no)
        assemblies.append({
            'node_id': department.id,
            'department_name': department.label,
            'assembly_no': assembly_no,
            'assembly_name': (custom.assembly_name if custom else None) or ('（' + '+'.join(part.part_name for part in parts) + '）装配体'),
            'components': [{'part_no': part.part_no, 'part_name': part.part_name, 'pcs': part.pcs} for part in parts],
        })
    return assemblies


def serialize_product_summary(
    product: Product,
    bom_count: int,
    customer_name: str,
    *,
    version: ProductVersion,
    design_ready: bool,
    design_ready_reason: str,
) -> dict:
    return {
        "id": product.id,
        "version": version.version,
        "version_value": version.value,
        "version_status": version.status,
        "revision": product.revision,
        "customer_id": product.customer_id,
        "customer_name": customer_name,
        "product_name": product.product_name,
        "factory_code": product.factory_code,
        "customer_code": product.customer_code,
        "bom_count": bom_count,
        "design_ready": design_ready,
        "design_ready_reason": design_ready_reason,
        "created_at": business_iso(product.created_at),
        "updated_at": business_iso(product.updated_at),
    }


def serialize_product_detail(
    session,
    product: Product,
    empty_flow: dict,
    requested_version: int | None = None,
    *,
    customer_name: str,
    design_ready: bool,
    design_ready_reason: str,
    base_info_editable: bool = True,
    version_editable: bool = True,
) -> dict:
    version = requested_version or product.version
    version_record = next(item for item in product.versions if item.version == version)
    bom_items = [item for item in product.bom_items if item.product_version == version]
    process_flow = next(
        (item for item in product.process_flows if item.product_version == version), None
    )
    formal_data = process_flow.flow_json if process_flow else empty_flow
    draft_data = process_flow.draft_flow_json if process_flow and version_editable else None
    flow = validate_nodes(session, product.id, version, ProcessFlowPayload.model_validate(
        draft_data if draft_data is not None else formal_data))
    formal_flow = ProcessFlowPayload.model_validate(formal_data) if draft_data is not None else flow
    return {
        "id": product.id,
        "version": version,
        "version_value": version_record.value,
        "version_status": version_record.status,
        "current_version": product.version,
        "revision": product.revision,
        "base_info_editable": base_info_editable,
        "version_editable": version_editable,
        "design_ready": design_ready,
        "design_ready_reason": design_ready_reason,
        "customer_id": product.customer_id,
        "customer_name": customer_name,
        "product_name": product.product_name,
        "factory_code": product.factory_code,
        "customer_code": product.customer_code,
        "bom_items": [serialize_bom(item) for item in bom_items],
        "assembly_bom_items": serialize_assembly_bom(formal_flow, bom_items, product.factory_code),
        "process_flow": flow.model_dump(exclude_none=True, exclude={'assembly_bom_labels'}),
        "process_flow_is_draft": draft_data is not None,
        "created_at": business_iso(product.created_at),
        "updated_at": business_iso(product.updated_at),
    }
