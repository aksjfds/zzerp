from datetime import date
from typing import Annotated, Literal

from authorization import CsrfUser, CurrentUser, require_any_permission, production_scope
from domain import permissions as p
from domain.permissions import (
    DEPARTMENT_WORK_ORDER_VIEW,
    PLAN_CANCEL,
    PLAN_VIEW,
)
from fastapi import APIRouter, Depends, Query, Response, status
from modules.planning.api import (
    act_material_request,
    act_on_handoff,
    assignment_options,
    create_assignment,
    change_plan_status,
    change_product_freeze,
    create_material_request,
    create_movement_handoff,
    create_plan,
    create_rework_handoff,
    create_sales_dispatch,
    delete_plan,
    department_todos,
    department_warehouse_stocks,
    export_production_report,
    get_handoff_options,
    get_plan,
    get_plan_product_design,
    get_schedule_context,
    issued_documents,
    list_department_materials,
    list_department_movements,
    list_handoff_feed,
    list_handoff_tickets,
    list_material_requests,
    list_movements,
    list_order_plan_links,
    list_plans,
    list_production_progress,
    list_work_orders,
    plan_stocks,
    preparation_options,
    receive_cleanup,
    record_movement,
    record_rework,
    report_plan_choices,
    revoke_operation,
    sales_dispatch_records,
    sales_documents,
    sales_stock_choices,
    sales_summary,
    stock_plan_choices,
    trace_document,
    update_plan,
    update_product_schedule,
    update_work_order_schedule,
    warehouse_stocks,
)
from schemas.handoffs import HandoffAction, HandoffFeedEnvelope
from schemas.outsourcing import (
    OutsourceCommandEnvelope,
)
from schemas.planning import (
    DepartmentMovementCreate,
    DepartmentMovementEnvelope,
    DepartmentMovementListEnvelope,
    DepartmentWorkOrderListEnvelope,
    WorkshopAssignmentCreate,
    WorkshopAssignmentEnvelope,
    WorkshopAssignmentOptionsEnvelope,
    HandoffOptionsResponse,
    HandoffTicketListEnvelope,
    OrderPlanLinksEnvelope,
    PlanProductDesignEnvelope,
    PreparationPartsEnvelope,
    ProductFreezeUpdate,
    ProductionPlanCreate,
    ProductionPlanEnvelope,
    ProductionPlanListEnvelope,
    ProductionPlanUpdate,
    ProductionProgressEnvelope,
    ProductScheduleUpdate,
    ReportPlanChoicesEnvelope,
    WorkOrderScheduleEnvelope,
    WorkOrderScheduleUpdate,
)
from schemas.quality import (
    QcCommandEnvelope,
    QcReworkAction,
)
from schemas.reports import ProductionReportExport
from schemas.revocations import DepartmentLedgerEnvelope, OperationKind, RevokeOperation
from schemas.sales_dispatch import (
    SalesDispatchCreate,
    SalesDispatchEnvelope,
    SalesStockChoicesEnvelope,
)
from schemas.table_filters import TableFilters
from schemas.warehouse import (
    FrozenTransferReceipt,
    SalesFinishedStocksEnvelope,
    WarehouseStocksEnvelope,
)
from schemas.workbench import MaterialRequestAction, MaterialRequestCreate

from routers.report_download import report_download

PlanReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW))]
PlanCanceller = Annotated[dict, Depends(require_any_permission(PLAN_CANCEL, csrf=True))]
OrderPlanEditor = Annotated[dict, Depends(require_any_permission(p.PLAN_EDIT))]

SalesStockReader = Annotated[dict, Depends(require_any_permission('sales:view'))]
SalesStockWriter = Annotated[dict, Depends(require_any_permission('sales:add', csrf=True))]

router = APIRouter(prefix="/production-plans", tags=["production-plans"])


@router.get('/department-work-orders/{order_id}/assignment-options', response_model=WorkshopAssignmentOptionsEnvelope)
def department_assignment_options(order_id: int, *, user: CurrentUser):
    p.require_grant(user['permissions'], p.GRIND_ASSIGN, p.QC_ASSIGN)
    return {'data': assignment_options(order_id, department_scope=production_scope(user))}


@router.post('/department-work-orders/{order_id}/assignments', response_model=WorkshopAssignmentEnvelope)
def department_assignment_create(order_id: int, payload: WorkshopAssignmentCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.GRIND_ASSIGN)
    return {'data': create_assignment(order_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])}


OrderReader = Annotated[dict, Depends(require_any_permission('order:view'))]


@router.get('/workbench/todos')
def workbench_todos(page: int = Query(default=1, gt=0), *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.TODO_VIEW)
    rows, total = department_todos(page, 50, department_scope=production_scope(user), table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.get('/workbench/stock-plans')
def workbench_stock_plans(user: CurrentUser):
    p.require_grant(user['permissions'], p.STOCK_VIEW)
    return {'data': stock_plan_choices(department_scope=production_scope(user))}


@router.get('/workbench/stocks')
def workbench_stocks(plan_id: int = Query(gt=0), page: int = Query(default=1, gt=0), snapshot: bool = False,
                     keyword: str = Query(default='', max_length=100), date_from: date | None = None,
                     date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.STOCK_VIEW)
    rows, total = plan_stocks(plan_id, page, None if snapshot else 50, department_scope=production_scope(user), keyword=keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.get('/workbench/material-requests')
def material_requests(page: int = Query(default=1, gt=0), *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.REQUEST_VIEW)
    rows, total = list_material_requests(page, 50, department_scope=production_scope(user), table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.post('/workbench/material-requests')
def material_request_create(payload: MaterialRequestCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.REQUEST_CREATE)
    return create_material_request(payload, department_scope=production_scope(user), actor_user_id=user['id'])


@router.post('/workbench/material-requests/{request_id}/actions')
def material_request_act(request_id: int, payload: MaterialRequestAction, *, user: CsrfUser):
    p.require_grant(user['permissions'], {'cancel': p.REQUEST_CANCEL, 'reject': p.REQUEST_REJECT, 'ticket': p.REQUEST_TICKET}[payload.action])
    return act_material_request(request_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@router.get('/sales/stocks', response_model=WarehouseStocksEnvelope | SalesFinishedStocksEnvelope)
def sales_finished_stocks(table_filters: Annotated[TableFilters, Depends()], user: SalesStockReader, page: int = Query(default=1, gt=0), summary: bool = False,
                          keyword: str = Query(default='', max_length=100), date_from: date | None = None, date_to: date | None = None):
    rows, total = warehouse_stocks(page, 50, department_scope=None, keyword=keyword, stock_location='finished',
        date_from=date_from, date_to=date_to, table_filters=table_filters, finished_summary=summary)
    return {'data': rows, 'total': total}


@router.get('/sales/summary')
def shipment_summary(order_ids: Annotated[list[int], Query(min_length=1, max_length=200)], user: OrderReader):
    return {'data': sales_summary(order_ids)}


@router.get('/sales/dispatches')
def shipment_records(user: SalesStockReader, table_filters: Annotated[TableFilters, Depends()], page: int = Query(default=1, gt=0)):
    return sales_dispatch_records(page, table_filters)


@router.get('/sales/orders/{order_id}/products/{product_id}/documents')
def shipment_documents(order_id: int, product_id: int, table_filters: Annotated[TableFilters, Depends()], user: OrderReader, page: int = Query(default=1, gt=0)):
    return sales_documents(order_id, product_id, page, table_filters=table_filters)


@router.post('/handoffs/{document_id}/cleanup-receipt')
def completed_stock_receipt(document_id: int, payload: FrozenTransferReceipt, user: CsrfUser):
    p.require_grant(user['permissions'], p.WAREHOUSE_TRANSFER_RECEIVE)
    return receive_cleanup(document_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@router.get('/handoffs/issued')
def issued_handoffs(table_filters: Annotated[TableFilters, Depends()], user: CurrentUser, page: int = Query(default=1, gt=0), department_code: str | None = None):
    p.require_grant(user['permissions'], p.DOCUMENT_PRINT)
    return issued_documents(page, department_scope=production_scope(user), department_code=department_code,
        sales_only=user['account_department'] == 'business', table_filters=table_filters)


@router.get('/handoffs/trace')
def document_trace(user: CurrentUser, number: str = Query(pattern=r'^JT-[0-9]{1,20}$')):
    p.require_grant(user['permissions'], p.HANDOFF_VIEW, p.HISTORY_VIEW, p.DOCUMENT_PRINT, p.LEDGER_VIEW, p.QC_HISTORY, p.TODO_VIEW, 'order:view', 'sales:view')
    return {'data': trace_document(number, department_scope=production_scope(user),
        sales_only=user['department_code'] is None and not any(grant in user['permissions'] for grant in (p.HISTORY_VIEW, p.LEDGER_VIEW, p.QC_HISTORY)))}


@router.get('/sales/orders/{order_id}/stocks', response_model=SalesStockChoicesEnvelope)
def sales_stocks(order_id: int, product_ids: Annotated[list[int], Query(min_length=1, max_length=200)], *, user: SalesStockReader):
    return sales_stock_choices(order_id, product_ids)


@router.post('/sales/orders/{order_id}/dispatch', response_model=SalesDispatchEnvelope)
def sales_dispatch(order_id: int, payload: SalesDispatchCreate, *, user: SalesStockWriter):
    return create_sales_dispatch(order_id, payload, actor_user_id=user['id'])








@router.post('/department-work-orders/{order_id}/handoffs')
def handoff_create(order_id: int, payload: DepartmentMovementCreate, *, user: CsrfUser):
    return {'data': create_movement_handoff(order_id, payload, department_scope=production_scope(user),
        actor_user_id=user['id'], permissions=user['permissions'])}


@router.post('/handoffs/{document_id}/confirm')
def handoff_confirm(document_id: int, payload: HandoffAction, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.HANDOFF_CONFIRM, p.TRANSFER_CONFIRM, p.QC_SCRAP_CONFIRM, p.REPAIR_CONFIRM, p.WAREHOUSE_SALE_CONFIRM)
    return {'data': act_on_handoff(document_id, payload, confirm=True, department_scope=production_scope(user), actor_user_id=user['id'], permissions=user['permissions'])}


@router.post('/handoffs/{document_id}/cancel')
def handoff_cancel(document_id: int, payload: HandoffAction, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.HANDOFF_CANCEL, p.WAREHOUSE_SALE_CANCEL)
    return {'data': act_on_handoff(document_id, payload, confirm=False, department_scope=production_scope(user), actor_user_id=user['id'], permissions=user['permissions'])}


@router.get('/department-materials')
def department_held_materials(page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200), keyword: str = Query(default='', max_length=100), plan_no: str = Query(default='', max_length=200), *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.MATERIAL_VIEW)
    data, total = list_department_materials(page, page_size, department_scope=production_scope(user),
        include_outsourcing=p.OUTSOURCE_VIEW in user['permissions'], keyword=keyword, plan_no=plan_no, table_filters=table_filters)
    return {'data': data, 'total': total}


@router.put('/{plan_id}/items/{plan_item_id}/freeze', response_model=ProductionPlanEnvelope)
def freeze_product(plan_id: int, plan_item_id: int, payload: ProductFreezeUpdate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PLAN_UNFREEZE if payload.freeze_note is None else p.PLAN_FREEZE)
    return {'data': change_product_freeze(plan_id, plan_item_id, payload)}


@router.post('/operations/{kind}/{operation_id}/revoke', response_model=OutsourceCommandEnvelope)
def operation_revoke(kind: OperationKind, operation_id: int, payload: RevokeOperation, *, user: CsrfUser):
    p.require_grant(user['permissions'], *p.REVOKE_PERMISSIONS.values())
    return revoke_operation(kind, operation_id, payload, department_scope=production_scope(user), actor_user_id=user['id'], permissions=user['permissions'])


@router.get("", response_model=ProductionPlanListEnvelope)
def plan_list(
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200),
    plan_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    order_from: date | None = None,
    order_to: date | None = None,
    delivery_from: date | None = None,
    delivery_to: date | None = None,
    sort_by: Literal['status', 'order_date', 'delivery_date'] | None = None, is_completed: bool | None = None,
    sort_direction: Literal['asc', 'desc'] = 'asc',
    kind: Literal['order', 'stock'] | None = None,
    plan_id: int | None = Query(default=None, gt=0),
    *, table_filters: Annotated[TableFilters, Depends()], _: PlanReader,
):
    data, total = list_plans(page, page_size, is_completed=is_completed, plan_no=plan_no, product_keyword=product_keyword,
        order_from=order_from, order_to=order_to, delivery_from=delivery_from, delivery_to=delivery_to,
        sort_by=sort_by, sort_direction=sort_direction, kind=kind, plan_id=plan_id, table_filters=table_filters)
    return {"data": data, "total": total}


@router.get('/order-plan-links', response_model=OrderPlanLinksEnvelope)
def order_plan_links(customer_order_ids: Annotated[list[int], Query(min_length=1, max_length=200)], *, user: PlanReader):
    p.require_grant(user['permissions'], 'order:view')
    return {'data': list_order_plan_links(customer_order_ids)}


@router.get('/preparation-parts', response_model=PreparationPartsEnvelope)
def preparation_parts(product_id: int = Query(gt=0), version: int = Query(gt=0), *, _: PlanReader):
    return {'data': preparation_options(product_id, version)}


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProductionPlanEnvelope)
def plan_create(
    payload: ProductionPlanCreate,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PLAN_ADD if payload.kind == 'order' else p.PREPARATION_ADD)
    return {"data": create_plan(payload)}


@router.get("/department-work-orders", response_model=DepartmentWorkOrderListEnvelope)
def department_work_order_list(
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200),
    department_code: str | None = Query(default=None, max_length=50),
    plan_id: int | None = Query(default=None, gt=0),
    work_order_id: int | None = Query(default=None, gt=0),
    plan_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    date_from: date | None = None, date_to: date | None = None,
    *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser,
):
    grants = (DEPARTMENT_WORK_ORDER_VIEW, PLAN_VIEW)
    if work_order_id is not None and user['department_code'] is not None:
        grants += (p.HANDOFF_RECEIVE, p.WAREHOUSE_FINISHED_RECEIVE)
    p.require_grant(user['permissions'], *grants)
    data, total = list_work_orders(page, page_size, department_scope=production_scope(user), department_code=department_code,
                                  plan_id=plan_id, work_order_id=work_order_id, plan_no=plan_no, product_keyword=product_keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {"data": data, "total": total}


@router.put('/{plan_id}/items/{plan_item_id}/schedule', response_model=WorkOrderScheduleEnvelope)
def product_schedule(plan_id: int, plan_item_id: int, payload: ProductScheduleUpdate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PLAN_SCHEDULE)
    return {'data': update_product_schedule(plan_id, plan_item_id, payload, department_scope=production_scope(user))}


@router.put("/department-work-orders/{order_id}/schedule", response_model=WorkOrderScheduleEnvelope)
def work_order_schedule(order_id: int, payload: WorkOrderScheduleUpdate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PLAN_SCHEDULE)
    return {"data": update_work_order_schedule(order_id, payload, department_scope=production_scope(user))}


@router.get("/department-work-orders/{order_id}/schedule-context", response_model=WorkOrderScheduleEnvelope)
def work_order_schedule_context(order_id: int, *, user: CurrentUser):
    p.require_grant(user['permissions'], p.PLAN_SCHEDULE)
    return {"data": get_schedule_context(order_id, department_scope=production_scope(user))}


@router.get("/progress", response_model=ProductionProgressEnvelope)
def production_progress(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=50),
    plan_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    plan_id: int | None = Query(default=None, gt=0),
    plan_item_id: int | None = Query(default=None, gt=0),
    summary: bool = False,
    *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser,
):
    p.require_grant(user['permissions'], p.PLAN_PROGRESS)
    data, total = list_production_progress(page, page_size, department_scope=production_scope(user),
                                          plan_no=plan_no, product_keyword=product_keyword, plan_id=plan_id,
                                          plan_item_id=plan_item_id if plan_id is not None else None, summary=summary, table_filters=table_filters)
    return {"data": data, "total": total}


@router.get("/department-movements", response_model=DepartmentLedgerEnvelope)
def department_ledger(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    department_code: str | None = Query(default=None, max_length=50),
    work_order_id: int | None = Query(default=None, gt=0),
    plan_no: str = Query(default="", max_length=200), product: str = Query(default="", max_length=200),
    date_from: date | None = None, date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser,
):
    p.require_grant(user['permissions'], p.LEDGER_VIEW)
    data,total = list_department_movements(page,page_size,department_scope=production_scope(user),department_code=department_code,work_order_id=work_order_id, plan_no=plan_no, product=product, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {"data":data,"total":total}


@router.get('/handoff-feed', response_model=HandoffFeedEnvelope)
def handoff_feed(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    history: bool = False, department_code: str | None = Query(default=None, max_length=50), plan_no: str = Query(default="", max_length=200), product: str = Query(default="", max_length=200),
    date_from: date | None = None, date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.HISTORY_VIEW if history else p.HANDOFF_VIEW)
    data, total = list_handoff_feed(page, page_size, history=history,
        department_scope=production_scope(user), department_code=department_code, plan_no=plan_no, product=product, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': data, 'total': total}


@router.get("/handoff-tickets", response_model=HandoffTicketListEnvelope)
def handoff_ticket_list(
    direction: Literal['incoming', 'outgoing'] = 'incoming',
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    unreceived: bool = False, processed: bool = False, plan_no: str | None = Query(default=None, max_length=200),
    target_order_id: int | None = Query(default=None, gt=0),
    department_code: str | None = Query(default=None, max_length=50),
    *, user: CurrentUser,
):
    p.require_grant(user['permissions'], p.HANDOFF_VIEW if unreceived and not processed else p.HISTORY_VIEW)
    data,total = list_handoff_tickets(page,page_size,department_scope=production_scope(user),
        unreceived=unreceived,processed=processed,plan_no=plan_no,target_order_id=target_order_id,department_code=department_code,direction=direction)
    return {"data": data,"total": total}


@router.get("/department-work-orders/{order_id}/handoff-options", response_model=HandoffOptionsResponse)
def handoff_options(order_id: int, assignment_id: int | None = Query(default=None, gt=0),
                    output_material_node_id: str | None = Query(default=None, min_length=1, max_length=100), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.DEPARTMENT_WORK_ORDER_VIEW, p.MATERIAL_VIEW, p.HANDOFF_VIEW, p.HANDOFF_CREATE,
                    p.STOCK_VIEW, p.PLAN_VIEW, p.HANDOFF_RECEIVE, p.WAREHOUSE_FINISHED_RECEIVE)
    return get_handoff_options(order_id, department_scope=production_scope(user), assignment_id=assignment_id, output_material_node_id=output_material_node_id)


@router.get("/department-work-orders/{order_id}/movements", response_model=DepartmentMovementListEnvelope)
def department_movement_list(
    order_id: int,
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200),
    input_material_node_id: str | None = Query(default=None, min_length=1, max_length=100),
    assignment_id: int | None = Query(default=None, gt=0),
    *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser,
):
    p.require_grant(user['permissions'], p.LEDGER_VIEW)
    data, total = list_movements(order_id, page, page_size, department_scope=production_scope(user),
                                 input_material_node_id=input_material_node_id, assignment_id=assignment_id, table_filters=table_filters)
    return {"data": data, "total": total}


@router.post("/department-work-orders/{order_id}/movements", response_model=DepartmentMovementEnvelope)
def department_movement_create(
    order_id: int,
    payload: DepartmentMovementCreate,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.HANDOFF_RECEIVE, p.WAREHOUSE_FINISHED_RECEIVE)
    return {"data": record_movement(order_id, payload, department_scope=production_scope(user), actor_user_id=user["id"], permissions=user["permissions"])}


@router.get("/warehouse/department-stocks", response_model=WarehouseStocksEnvelope)
def department_stock_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), department_code: str | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.STOCK_VIEW)
    data, total = department_warehouse_stocks(page, page_size, department_scope=production_scope(user), department_code=department_code, table_filters=table_filters)
    return {"data": data, "total": total}


@router.post("/qc/rework/{ticket_id}/events", response_model=QcCommandEnvelope)
def quality_rework_event(ticket_id: int, payload: QcReworkAction, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.REPAIR_RETURN if payload.action == 'return' else p.REPAIR_RECEIVE)
    if payload.action == 'return':
        handoff = create_rework_handoff(ticket_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])
        return {'data': {'id': handoff['id']}}
    return {"data": record_rework(ticket_id, payload, department_scope=production_scope(user), actor_user_id=user["id"])}


@router.post('/reports/production.xlsx')
def production_report(payload: ProductionReportExport, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.PLAN_REPORT)
    content, filename = export_production_report(report_type=payload.report_type, department_code=payload.department_code,
        plan_nos=payload.plan_nos, delivery_from=payload.delivery_from, delivery_to=payload.delivery_to, product=payload.product,
        department_scope=production_scope(user))
    return report_download(content, filename, 'production-report.xlsx')


@router.get('/reports/plan-choices', response_model=ReportPlanChoicesEnvelope)
def report_orders(
    report_type: Literal['summary', 'department'] = 'summary',
    department_code: str | None = Query(default=None, max_length=100),
    plan_no: str | None = Query(default=None, max_length=200),
    delivery_from: date | None = None, delivery_to: date | None = None,
    *, user: CurrentUser,
):
    p.require_grant(user['permissions'], p.PLAN_REPORT)
    return {'data': report_plan_choices(report_type=report_type, department_code=department_code,
        plan_no=plan_no.strip() if plan_no else None, delivery_from=delivery_from, delivery_to=delivery_to,
        department_scope=production_scope(user))}


@router.get("/{plan_id}/items/{plan_item_id}/design", response_model=PlanProductDesignEnvelope)
def plan_product_design(plan_id: int, plan_item_id: int, *, user: PlanReader):
    return {"data": get_plan_product_design(plan_id, plan_item_id, department_scope=production_scope(user))}




@router.get("/{plan_id}", response_model=ProductionPlanEnvelope)
def plan_detail(plan_id: int, *, _: PlanReader):
    return {"data": get_plan(plan_id)}


@router.put("/{plan_id}", response_model=ProductionPlanEnvelope)
def plan_update(
    plan_id: int,
    payload: ProductionPlanUpdate,
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PLAN_EDIT if payload.kind == 'order' else p.PREPARATION_EDIT)
    return {"data": update_plan(plan_id, payload)}


@router.post("/{plan_id}/cancel", response_model=ProductionPlanEnvelope)
def plan_cancel(
    plan_id: int,
    expected_revision: int = Query(gt=0),
    *, user: PlanCanceller,
):
    return {"data": change_plan_status(plan_id, "cancel", expected_revision, user["username"])}


@router.post("/{plan_id}/{action}", response_model=ProductionPlanEnvelope)
def plan_status(
    plan_id: int,
    action: Literal["confirm", "unconfirm", "complete"],
    expected_revision: int = Query(gt=0),
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PLAN_STATUS_PERMISSIONS[action])
    return {"data": change_plan_status(plan_id, action, expected_revision, user["username"])}


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def plan_delete(
    plan_id: int,
    expected_revision: int = Query(gt=0),
    *, user: CsrfUser,
):
    p.require_grant(user['permissions'], p.PLAN_DELETE)
    delete_plan(plan_id, expected_revision)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
