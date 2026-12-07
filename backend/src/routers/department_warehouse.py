from datetime import date
from typing import Annotated

from authorization import CsrfUser, CurrentUser, production_scope
from domain import permissions as p
from fastapi import APIRouter, Depends, Query
from modules.department_warehouse.api import (
    create_purchase,
    create_purchase_dispatch,
    dispatch_plans,
    dispatch_targets,
    dispatch_warehouse,
    list_ledger,
    list_purchase_dispatch_targets,
    manual_stock_choices,
    pending_transfers,
    purchase_materials,
    purchase_work_orders,
    receive_frozen_transfer,
    receive_purchase,
    record_manual_stock,
    warehouse_picks,
    warehouse_stocks,
)
from schemas.purchasing import (
    PurchaseCommand,
    PurchaseCommandEnvelope,
    PurchaseCreate,
    PurchaseDispatchCreate,
    PurchaseDispatchEnvelope,
    PurchaseMaterialsEnvelope,
    PurchaseWorkOrderEnvelope,
)
from schemas.revocations import DepartmentLedgerEnvelope
from schemas.table_filters import TableFilters
from schemas.warehouse import (
    FrozenTransferReceipt,
    FrozenTransfersEnvelope,
    WarehouseCatalogEnvelope,
    WarehouseDispatchCreate,
    WarehouseDispatchEnvelope,
    WarehouseDispatchPlansEnvelope,
    WarehouseDispatchTargetsEnvelope,
    WarehouseManualCreate,
    WarehousePicksEnvelope,
    WarehouseStockGroupsEnvelope,
    WarehouseStocksEnvelope,
)

router = APIRouter(prefix='/departments/warehouse', tags=['warehouse'])


@router.get('/ledger', response_model=DepartmentLedgerEnvelope)
def warehouse_ledger(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    plan_no: str = Query(default="", max_length=200), product: str = Query(default="", max_length=200),
    date_from: date | None = None, date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser,
):
    p.require_grant(user['permissions'], p.LEDGER_VIEW)
    data, total = list_ledger(page, page_size, department_scope=production_scope(user), plan_no=plan_no, product=product, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': data, 'total': total}


operations = APIRouter(prefix='/production-plans', tags=['warehouse'])


@router.get('/frozen-transfers', response_model=FrozenTransfersEnvelope)
def frozen_transfer_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.HANDOFF_VIEW)
    data, total = pending_transfers(page, page_size, department_scope=production_scope(user))
    return {'data': data, 'total': total}


@router.post('/frozen-transfers/{issue_id}/receipt', response_model=WarehouseDispatchEnvelope)
def frozen_transfer_receive(issue_id: int, payload: FrozenTransferReceipt, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_TRANSFER_RECEIVE)
    return receive_frozen_transfer(issue_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.get('/purchasing/work-orders', response_model=PurchaseWorkOrderEnvelope)
def purchasing_orders(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.PURCHASE_VIEW)
    data, total = purchase_work_orders(page, page_size, department_scope=production_scope(user))
    return {'data': data, 'total': total}


@operations.get('/purchasing/materials', response_model=PurchaseMaterialsEnvelope)
def purchasing_materials(*, user: CurrentUser, page: int = Query(default=1, gt=0),
                         search: str = Query(default='', max_length=200)):
    p.require_grant(user['permissions'], p.PURCHASE_VIEW)
    data, total = purchase_materials(page, 50, department_scope=production_scope(user), search=search.strip())
    return {'data': data, 'total': total}


@operations.get('/purchasing/work-orders/{work_order_id}/dispatch-targets', response_model=WarehouseDispatchTargetsEnvelope)
def purchase_dispatch_targets(work_order_id: int, *, user: CurrentUser):
    p.require_grant(user['permissions'], p.PURCHASE_ISSUE)
    return {'data': list_purchase_dispatch_targets(work_order_id, department_scope=production_scope(user))}


@operations.post('/purchasing/work-orders/{work_order_id}/dispatch', response_model=PurchaseDispatchEnvelope)
def purchase_dispatch(work_order_id: int, payload: PurchaseDispatchCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PURCHASE_ISSUE)
    return create_purchase_dispatch(work_order_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.post('/purchasing/work-orders/{work_order_id}', response_model=PurchaseCommandEnvelope)
def purchasing_create(work_order_id: int, payload: PurchaseCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PURCHASE_CREATE)
    return create_purchase(work_order_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.post('/purchasing/{purchase_id}/receipts', response_model=PurchaseCommandEnvelope)
def purchasing_receive(purchase_id: int, payload: PurchaseCommand, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PURCHASE_RECEIVE)
    return receive_purchase(purchase_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.get('/warehouse/manual-choices', response_model=WarehouseCatalogEnvelope)
def warehouse_manual_choices(keyword: str = Query(default='', max_length=100), product_id: int | None = Query(default=None, gt=0),
                             version: int | None = Query(default=None, gt=0), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_MANUAL)
    return manual_stock_choices(keyword, product_id, department_scope=production_scope(user), version=version)


@operations.post('/warehouse/manual-stock', response_model=WarehouseDispatchEnvelope)
def warehouse_manual_create(payload: WarehouseManualCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_MANUAL)
    return record_manual_stock(payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.get("/warehouse/stocks", response_model=WarehouseStocksEnvelope | WarehouseStockGroupsEnvelope)
def warehouse_stock_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100),
    keyword: str = Query(default="", max_length=100), stock_location: str | None = None, date_from: date | None = None, date_to: date | None = None,
    grouped: bool = False, lot_ids: Annotated[list[int] | None, Query(min_length=1, max_length=200)] = None,
    *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.STOCK_VIEW)
    data, total = warehouse_stocks(page, None if lot_ids is not None else page_size, department_scope=production_scope(user),
        keyword=keyword, stock_location=stock_location, date_from=date_from, date_to=date_to, table_filters=table_filters,
        grouped=grouped, lot_ids=lot_ids)
    return {"data": data, "total": total}


@operations.get("/warehouse/picks", response_model=WarehousePicksEnvelope)
def warehouse_pick_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), pick_id: int | None = Query(default=None, gt=0), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.LEDGER_VIEW)
    data, total = warehouse_picks(page, page_size, department_scope=production_scope(user), pick_id=pick_id)
    return {"data": data, "total": total}


@operations.post("/warehouse/orders/{order_id}/dispatch", response_model=WarehouseDispatchEnvelope)
def warehouse_dispatch(order_id: int, payload: WarehouseDispatchCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_ISSUE)
    return dispatch_warehouse(order_id, payload, department_scope=production_scope(user), actor_user_id=user["id"])


@operations.get("/warehouse/lots/{lot_id}/dispatch-plans", response_model=WarehouseDispatchPlansEnvelope)
def warehouse_dispatch_plans(lot_id: int, keyword: str | None = Query(default=None, max_length=200), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_ISSUE)
    return {"data": dispatch_plans(lot_id, keyword, department_scope=production_scope(user))}


@operations.get("/warehouse/lots/{lot_id}/dispatch-targets", response_model=WarehouseDispatchTargetsEnvelope)
def warehouse_dispatch_targets(lot_id: int, plan_id: int = Query(gt=0), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_ISSUE)
    return {"data": dispatch_targets(lot_id, plan_id, department_scope=production_scope(user))}
