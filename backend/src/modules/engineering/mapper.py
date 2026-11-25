from domain.route_order import department_route_order
from domain.time import business_iso
from schemas.engineering import ProcessFlowPayload

from modules.engineering.persistence import Product, ProductBom
from modules.engineering.routing import validate_nodes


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


def serialize_product_summary(
    product: Product,
    bom_count: int,
    customer_name: str,
    *,
    version_value: str,
    design_ready: bool,
    design_ready_reason: str,
) -> dict:
    return {
        "id": product.id,
        "version": product.version,
        "version_value": version_value,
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
    bom_items = [item for item in product.bom_items if item.product_version == version]
    process_flow = next(
        (item for item in product.process_flows if item.product_version == version), None
    )
    flow = validate_nodes(
        session, product.id, version, ProcessFlowPayload.model_validate(
            process_flow.draft_flow_json
            if process_flow and process_flow.draft_flow_json is not None
            else process_flow.flow_json if process_flow else empty_flow
        ),
    )
    return {
        "id": product.id,
        "version": version,
        "version_value": next(item.value for item in product.versions if item.version == version),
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
        "process_flow": flow.model_dump(exclude_none=True),
        "department_sequences": department_route_order(flow),
        "process_flow_is_draft": bool(
            process_flow and process_flow.draft_flow_json is not None
        ),
        "created_at": business_iso(product.created_at),
        "updated_at": business_iso(product.updated_at),
    }
