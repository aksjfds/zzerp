"""Immutable product identity projections for collaborating modules."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from domain.errors import DomainViolation
from domain.handoff_routes import department_occurrences, resolve_handoff_routes
from domain.outsourcing import validate_outsource_processes
from domain.process_flow import validate_process_flow
from domain.product import ProductReference
from domain.production_operations import flow_operation_name
from domain.route_order import department_route_order
from pydantic import ValidationError
from schemas.engineering import ProcessFlowPayload
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session, joinedload, selectinload

from modules.engineering.persistence import (
    Product,
    ProductBom,
    ProductProcessFlow,
    ProductVersion,
)
from modules.errors import DomainError


@dataclass(frozen=True, slots=True)
class ProductDesignReadiness:
    ready: bool
    reason: str


def _product_reference(product: Product) -> ProductReference:
    return ProductReference(
        id=product.id,
        customer_id=product.customer_id,
        product_name=product.product_name,
        factory_code=product.factory_code,
        customer_code=product.customer_code,
        version=product.version,
    )


def get_product_reference(
    session: Session,
    product_id: int,
) -> ProductReference | None:
    product = session.get(Product, product_id)
    if product is None:
        return None
    return _product_reference(product)


def get_product_references(
    session: Session,
    product_ids: Collection[int],
) -> dict[int, ProductReference]:
    if not product_ids:
        return {}
    return {
        product.id: _product_reference(product)
        for product in session.scalars(
            select(Product).where(Product.id.in_(product_ids))
        )
    }


def require_selectable_product_version(session: Session, product_id: int, version: int) -> str:
    record = session.get(ProductVersion, (product_id, version), populate_existing=True)
    if record is None:
        raise DomainError('product_version_missing', '所选产品版本不存在', path='version', status_code=409)
    ensure_selectable_version(record)
    return record.value


def ensure_selectable_version(version: ProductVersion) -> None:
    if version.status != 'published':
        raise DomainError('product_version_not_selectable', '请选择已发布且未停用的版本', path='version', status_code=409)


def resolve_plan_product(
    session: Session, product_id: int, customer_id: int,
) -> ProductReference:
    product = session.scalar(
        select(Product).where(Product.id == product_id).with_for_update()
    )
    if product is None:
        raise DomainError("product_not_found", "所选产品不存在", path="product_id", status_code=404)
    if product.customer_id != customer_id:
        raise DomainError(
            "plan_product_customer_mismatch", "所选产品必须属于所选客户",
            path="product_id",
        )
    return _product_reference(product)


def get_product_design_readinesses(
    session: Session,
    products: Collection[Product],
    requested_versions: Mapping[int, int] | None = None,
) -> dict[int, ProductDesignReadiness]:
    requested_versions = requested_versions or {}
    version_keys = {(product.id, requested_versions.get(product.id, product.version)) for product in products}
    return {product_id: readiness for (product_id, _), readiness in get_version_design_readinesses(session, version_keys).items()}


def get_version_design_readinesses(
    session: Session,
    version_keys: Collection[tuple[int, int]],
) -> dict[tuple[int, int], ProductDesignReadiness]:
    if not version_keys:
        return {}
    versions = list(version_keys)
    versions_with_bom = {
        (product_id, version) for product_id, version in session.execute(
            select(ProductBom.product_id, ProductBom.product_version).where(
                tuple_(ProductBom.product_id, ProductBom.product_version).in_(versions)
            ).distinct()
        )
    }
    flows = {
        (product_id, product_version): flow_json
        for product_id, product_version, flow_json in session.execute(
            select(
                ProductProcessFlow.product_id,
                ProductProcessFlow.product_version,
                ProductProcessFlow.flow_json,
            ).where(
                tuple_(
                    ProductProcessFlow.product_id,
                    ProductProcessFlow.product_version,
                ).in_(versions)
            )
        )
    }
    result: dict[tuple[int, int], ProductDesignReadiness] = {}
    for key in versions:
        if key not in versions_with_bom:
            result[key] = ProductDesignReadiness(False, "所选版本缺少 BOM")
            continue
        flow = flows.get(key)
        if not flow or not flow.get("nodes"):
            result[key] = ProductDesignReadiness(False, "所选版本缺少正式流程图")
            continue
        try:
            drawing = validate_process_flow(ProcessFlowPayload.model_validate(flow))
            validate_outsource_processes(drawing)
        except (ValidationError, DomainViolation) as error:
            reason = error.message if isinstance(error, DomainViolation) and error.code == 'outsource_process_required' else '所选版本正式流程图不完整'
            result[key] = ProductDesignReadiness(False, reason)
            continue
        result[key] = ProductDesignReadiness(True, "")
    return result


__all__ = [
    "ProductDesignReadiness",
    "ProductReference",
    "ensure_selectable_version",
    "get_product_design_readinesses",
    "get_product_reference",
    "get_product_references",
    "get_version_design_readinesses",
    "lock_product_rows",
    "matching_product_ids",
    "product_design_values",
    "read_product_design",
    "require_selectable_product_version",
    "resolve_plan_product",
    "warehouse_catalog",
]


def matching_product_ids(session, keyword: str) -> set[int]:
    pattern = f"%{keyword.strip()}%"
    return set(session.scalars(select(Product.id).where(
        Product.factory_code.ilike(pattern) | Product.product_name.ilike(pattern),
    )))


def lock_product_rows(session: Session, product_ids: Collection[int]) -> None:
    session.scalars(select(Product.id).where(Product.id.in_(product_ids)).order_by(Product.id).with_for_update()).all()


def product_design_values(version: ProductVersion) -> tuple[dict, list[dict]]:
    record = version.process_flow
    if record is None or not version.bom_items:
        raise DomainError('plan_product_design_missing', '所选版本必须有 BOM 和正式流程')
    return record.flow_json, [
        {'id': item.id, 'part_name': item.part_name, 'part_no': item.part_no, 'pcs': item.pcs,
         'remark': item.remark or '', 'sort_order': item.sort_order} for item in version.bom_items
    ]


def read_product_design(session: Session, product_id: int, version: int, *, selectable_only: bool = False) -> tuple[dict, list[dict]]:
    design = session.scalar(select(ProductVersion).options(
        joinedload(ProductVersion.process_flow), selectinload(ProductVersion.bom_items),
    ).where(ProductVersion.product_id == product_id, ProductVersion.version == version).execution_options(populate_existing=True))
    if design is None:
        raise DomainError('product_version_missing', '所选产品版本不存在', path='version', status_code=409)
    if selectable_only:
        ensure_selectable_version(design)
    return product_design_values(design)


def read_product_route_values(session, product_id: int, version: int):
    """Read a manual-stock version's route without acquiring a product write lock."""
    flow = session.scalar(select(ProductProcessFlow).where(
        ProductProcessFlow.product_id == product_id, ProductProcessFlow.product_version == version))
    if flow is None:
        return None
    bom = list(session.scalars(select(ProductBom).where(
        ProductBom.product_id == product_id, ProductBom.product_version == version)))
    return flow.flow_json, [{'id': row.id, 'part_no': row.part_no, 'part_name': row.part_name, 'pcs': row.pcs} for row in bom]


def warehouse_catalog(session, keyword='', product_id=None, *, version=None):
    """Saved-version warehouse choices, without granting engineering management access."""
    from domain.process_flow import material_routes
    from domain.warehouse import finished_stock_key, material_stock_key

    if product_id is None:
        rows = session.scalars(select(Product).where(
            Product.factory_code.ilike(f'%{keyword}%') | Product.product_name.ilike(f'%{keyword}%'))
            .order_by(Product.id.desc()).limit(50))
        return [{'id': row.id, 'label': f'{row.factory_code} · {row.product_name}'} for row in rows]
    product = session.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        raise DomainError('product_not_found', '产品不存在', status_code=404)
    versions = list(session.scalars(select(ProductVersion).where(ProductVersion.product_id == product_id)
        .order_by(ProductVersion.version.desc())))
    selected_version = product.version if version is None else version
    selected = next((row for row in versions if row.version == selected_version), None)
    if selected is None:
        raise DomainError('warehouse_version_missing', '所选版本不存在，请重新选择', status_code=409)
    bom = {row.id: row for row in session.scalars(select(ProductBom).where(
        ProductBom.product_id == product_id, ProductBom.product_version == selected_version))}
    choices = {}
    checkpoints = []
    for row in bom.values():
        context = {'parts': {'part': {'part_no': row.part_no}}}
        choices[material_stock_key(context, 'part')] = f'{row.part_no} · {row.part_name}'
    flow_row = session.scalar(select(ProductProcessFlow).where(
        ProductProcessFlow.product_id == product_id, ProductProcessFlow.product_version == selected_version))
    if flow_row:
        flow = ProcessFlowPayload.model_validate(flow_row.flow_json)
        nodes = {node.id: node for node in flow.nodes}
        occurrences = department_occurrences(resolve_handoff_routes(flow),
            {node.id: (node.department_code, node.inspection_type) for node in flow.nodes if node.type == 'department'}, department_route_order(flow))
        parts = {node.id: {'part_no': bom[node.bom_item_id].part_no} for node in flow.nodes if node.type == 'part'}
        for route in material_routes(flow):
            route_context = {'parts': parts, 'requirements': {route.material_node_id: {
                node: bom[nodes[node].bom_item_id].pcs for node in route.part_node_ids}}}
            checkpoints.append({'material_key': material_stock_key(route_context, route.material_node_id),
                'material_node_id': route.material_node_id, 'department_node_id': route.department_node_id,
                'department_code': nodes[route.department_node_id].department_code,
                'operation_name': flow_operation_name(nodes[route.department_node_id]),
                'department_occurrence': occurrences[(route.material_node_id, route.department_node_id)]})
            if route.material_node_id in parts:
                continue
            members = sorted((bom[nodes[node].bom_item_id] for node in route.part_node_ids), key=lambda row: row.part_no)
            context = {'parts': parts, 'requirements': {route.material_node_id: {
                node: bom[nodes[node].bom_item_id].pcs for node in route.part_node_ids}}}
            choices[material_stock_key(context, route.material_node_id)] = '+'.join(row.part_no for row in members) + ' · （' + '+'.join(row.part_name for row in members) + '）装配体'
    return {'finished_material_key': finished_stock_key(product_id, selected_version), 'version': selected_version, 'version_value': selected.value, 'product': f'{product.factory_code} · {product.product_name}',
            'versions': [{'version': row.version, 'value': row.value} for row in versions],
            'checkpoints': checkpoints,
            'materials': [{'key': key, 'label': label} for key, label in choices.items()]}
