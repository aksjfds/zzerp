from typing import Annotated

from application.engineering import (
    change_product_version_state,
    create_product_version,
    get_product,
    list_managed_product_versions,
    replace_product_bom,
    save_product_process_flow_draft,
    update_assembly_bom,
    update_product_info,
    update_product_process_flow,
)
from authorization import CsrfUser, require_any_permission
from domain import permissions as p
from domain.permissions import PLAN_VIEW, PRODUCT_ADD, PRODUCT_VIEW
from fastapi import APIRouter, Depends, Path, Query, status
from modules.engineering.api import (
    create_product,
    list_selectable_product_versions,
    list_products,
)
from schemas.engineering import (
    CreateProductPayload,
    CreateProductVersionPayload,
    ManagedProductVersionsEnvelope,
    ProductDetailEnvelope,
    ProductListEnvelope,
    ProductVersionStateUpdate,
    ProductVersionsEnvelope,
    ReplaceBomPayload,
    UpdateAssemblyBomPayload,
    UpdateProcessFlowPayload,
    UpdateProductPayload,
)
from schemas.table_filters import TableFilters

ProductViewer = Annotated[dict, Depends(require_any_permission(PRODUCT_VIEW, PLAN_VIEW))]
EngineeringViewer = Annotated[dict, Depends(require_any_permission(PRODUCT_VIEW))]
ProductCreator = Annotated[dict, Depends(require_any_permission(PRODUCT_ADD, csrf=True))]


OrderProductReader = Annotated[dict, Depends(require_any_permission(PRODUCT_VIEW, PLAN_VIEW, 'order:view'))]

router = APIRouter(prefix="/products", tags=["engineering-products"])


@router.get("", response_model=ProductListEnvelope)
def product_list(
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200),
    keyword: str | None = Query(default=None, max_length=200),
    customer_id: int | None = Query(default=None, gt=0),
    include_versions: bool = False,
    *, table_filters: Annotated[TableFilters, Depends()], _user: OrderProductReader,
):
    if include_versions:
        p.require_grant(_user['permissions'], PRODUCT_VIEW)
    data, total = list_products(
        page, page_size, keyword, customer_id, table_filters=table_filters, include_versions=include_versions,
    )
    return {"data": data, "total": total}


@router.get("/{product_id}", response_model=ProductDetailEnvelope)
def product_detail(
    product_id: int,
    version: int | None = Query(default=None, gt=0),
    *, _user: ProductViewer,
):
    return {"data": get_product(product_id, version)}


@router.get("/{product_id}/versions", response_model=ProductVersionsEnvelope)
def product_versions(
    product_id: int,
    *, _user: OrderProductReader,
):
    return {"data": list_selectable_product_versions(product_id)}


@router.get("/{product_id}/versions/management", response_model=ManagedProductVersionsEnvelope)
def version_management(product_id: int, *, _user: EngineeringViewer):
    return {"data": list_managed_product_versions(product_id)}


@router.post("/{product_id}/versions", response_model=ProductDetailEnvelope)
def product_version_create(
    product_id: int,
    payload: CreateProductVersionPayload,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PRODUCT_VERSION)
    return {"data": create_product_version(product_id, payload.expected_revision, payload.version_value,
        payload.source_version, change_note=payload.change_note)}


@router.put("/{product_id}/versions/{version}/state", response_model=ProductDetailEnvelope)
def product_version_state(product_id: int, version: Annotated[int, Path(gt=0)], payload: ProductVersionStateUpdate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PRODUCT_VERSION_PUBLISH if payload.action == 'publish' else p.PRODUCT_VERSION_DISABLE)
    return {"data": change_product_version_state(product_id, version, payload)}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ProductDetailEnvelope,
)
def product_create(
    payload: CreateProductPayload,
    *, _user: ProductCreator,
):
    return {"data": create_product(payload)}


@router.put("/{product_id}", response_model=ProductDetailEnvelope)
def product_update(
    product_id: int,
    payload: UpdateProductPayload,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PRODUCT_EDIT)
    return {"data": update_product_info(product_id, payload)}


@router.put("/{product_id}/bom", response_model=ProductDetailEnvelope)
def product_bom_replace(
    product_id: int,
    payload: ReplaceBomPayload,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PRODUCT_BOM)
    return {
        "data": replace_product_bom(
            product_id,
            payload.expected_revision,
            payload.product_version,
            payload.bom_items,
        )
    }


@router.put("/{product_id}/assembly-bom", response_model=ProductDetailEnvelope)
def product_assembly_bom_update(
    product_id: int,
    payload: UpdateAssemblyBomPayload,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PRODUCT_ASSEMBLY_BOM)
    return {"data": update_assembly_bom(product_id, payload)}


@router.put("/{product_id}/process-flow", response_model=ProductDetailEnvelope)
def product_process_flow_update(
    product_id: int,
    payload: UpdateProcessFlowPayload,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PRODUCT_FLOW_EDIT)
    return {
        "data": update_product_process_flow(
            product_id,
            payload.expected_revision,
            payload.product_version,
            payload.process_flow,
        )
    }


@router.put("/{product_id}/process-flow/draft", response_model=ProductDetailEnvelope)
def product_process_flow_draft_save(
    product_id: int,
    payload: UpdateProcessFlowPayload,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PRODUCT_FLOW_EDIT)
    return {
        "data": save_product_process_flow_draft(
            product_id,
            payload.expected_revision,
            payload.product_version,
            payload.process_flow,
        )
    }
