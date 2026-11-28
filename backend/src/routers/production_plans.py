from datetime import date
from typing import Annotated, Literal
from urllib.parse import quote

from authorization import require_any_permission
from domain.permissions import (
    DEPARTMENT_WORK_ORDER_OPERATE,
    DEPARTMENT_WORK_ORDER_VIEW,
    PLAN_ADD,
    PLAN_CANCEL,
    PLAN_CONFIRM,
    PLAN_EDIT,
    PLAN_VIEW,
)
from fastapi import APIRouter, Depends, Query, Response, status
from modules.planning.api import (
    act_material_request,
    act_on_handoff,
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
    get_plan_product_snapshot,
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
    HandoffOptionsResponse,
    HandoffTicketListEnvelope,
    OrderPlanLinksEnvelope,
    PlanProductSnapshotEnvelope,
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
    WarehouseStocksEnvelope,
)
from schemas.workbench import MaterialRequestAction, MaterialRequestCreate

PlanReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW))]
ReportExporter = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, csrf=True))]
PlanCreator = Annotated[dict, Depends(require_any_permission(PLAN_ADD, csrf=True))]
PlanEditor = Annotated[dict, Depends(require_any_permission(PLAN_EDIT, csrf=True))]
ScheduleContextReader = Annotated[dict, Depends(require_any_permission(PLAN_EDIT))]
PlanCanceller = Annotated[dict, Depends(require_any_permission(PLAN_CANCEL, csrf=True))]
PlanConfirmer = Annotated[dict, Depends(require_any_permission(PLAN_CONFIRM, csrf=True))]
WorkOrderReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, DEPARTMENT_WORK_ORDER_VIEW))]
MovementOperator = Annotated[dict, Depends(require_any_permission(DEPARTMENT_WORK_ORDER_OPERATE, csrf=True))]

SalesStockReader = Annotated[dict, Depends(require_any_permission('sales:view'))]
SalesStockWriter = Annotated[dict, Depends(require_any_permission('sales:add', csrf=True))]

router = APIRouter(prefix="/production-plans", tags=["production-plans"])


DocumentReader = Annotated[dict, Depends(require_any_permission('order:view', PLAN_VIEW, DEPARTMENT_WORK_ORDER_VIEW))]
SalesReader = Annotated[dict, Depends(require_any_permission('order:view', PLAN_VIEW))]


@router.get('/workbench/todos')
def workbench_todos(page: int = Query(default=1, gt=0), *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader):
    rows, total = department_todos(page, 50, department_scope=user['department_code'], table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.get('/workbench/stock-plans')
def workbench_stock_plans(user: WorkOrderReader):
    return {'data': stock_plan_choices(department_scope=user['department_code'])}


@router.get('/workbench/stocks')
def workbench_stocks(plan_id: int = Query(gt=0), page: int = Query(default=1, gt=0),
                     keyword: str = Query(default='', max_length=100), date_from: date | None = None,
                     date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader):
    rows, total = plan_stocks(plan_id, page, 50, department_scope=user['department_code'], keyword=keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.get('/workbench/material-requests')
def material_requests(page: int = Query(default=1, gt=0), *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader):
    rows, total = list_material_requests(page, 50, department_scope=user['department_code'], table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.post('/workbench/material-requests')
def material_request_create(payload: MaterialRequestCreate, *, user: MovementOperator):
    return create_material_request(payload, department_scope=user['department_code'], actor_user_id=user['id'])


@router.post('/workbench/material-requests/{request_id}/actions')
def material_request_act(request_id: int, payload: MaterialRequestAction, *, user: MovementOperator):
    return act_material_request(request_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])


@router.get('/sales/stocks', response_model=WarehouseStocksEnvelope)
def sales_finished_stocks(table_filters: Annotated[TableFilters, Depends()], user: SalesStockReader, page: int = Query(default=1, gt=0),
                          keyword: str = Query(default='', max_length=100), date_from: date | None = None, date_to: date | None = None):
    rows, total = warehouse_stocks(page, 50, department_scope=None, keyword=keyword, stock_location='finished', date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.get('/sales/summary')
def shipment_summary(order_ids: Annotated[list[int], Query(min_length=1, max_length=200)], user: SalesReader):
    return {'data': sales_summary(order_ids)}


@router.get('/sales/dispatches')
def shipment_records(user: SalesStockReader, page: int = Query(default=1, gt=0)):
    return sales_dispatch_records(page)


@router.get('/sales/orders/{order_id}/products/{product_id}/documents')
def shipment_documents(order_id: int, product_id: int, table_filters: Annotated[TableFilters, Depends()], user: SalesReader, page: int = Query(default=1, gt=0)):
    return sales_documents(order_id, product_id, page, table_filters=table_filters)


@router.post('/handoffs/{document_id}/cleanup-receipt')
def completed_stock_receipt(document_id: int, payload: FrozenTransferReceipt, user: MovementOperator):
    return receive_cleanup(document_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])


@router.get('/handoffs/issued')
def issued_handoffs(table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader, page: int = Query(default=1, gt=0), department_code: str | None = None):
    return issued_documents(page, department_scope=user['department_code'], department_code=department_code, table_filters=table_filters)


@router.get('/handoffs/trace')
def document_trace(user: DocumentReader, number: str = Query(pattern=r'^JT-[0-9]{1,20}$')):
    return {'data': trace_document(number, department_scope=user['department_code'],
        sales_only=PLAN_VIEW not in user['permissions'] and user['department_code'] is None)}


@router.get('/sales/orders/{order_id}/stocks', response_model=SalesStockChoicesEnvelope)
def sales_stocks(order_id: int, product_ids: Annotated[list[int], Query(min_length=1, max_length=200)], *, user: SalesStockReader):
    return sales_stock_choices(order_id, product_ids)


@router.post('/sales/orders/{order_id}/dispatch', response_model=SalesDispatchEnvelope)
def sales_dispatch(order_id: int, payload: SalesDispatchCreate, *, user: SalesStockWriter):
    return create_sales_dispatch(order_id, payload, actor_user_id=user['id'])








@router.post('/department-work-orders/{order_id}/handoffs')
def handoff_create(order_id: int, payload: DepartmentMovementCreate, *, user: MovementOperator):
    return {'data': create_movement_handoff(order_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}


@router.post('/handoffs/{document_id}/confirm')
def handoff_confirm(document_id: int, payload: HandoffAction, *, user: MovementOperator):
    return {'data': act_on_handoff(document_id, payload, confirm=True, department_scope=user['department_code'], actor_user_id=user['id'])}


@router.post('/handoffs/{document_id}/cancel')
def handoff_cancel(document_id: int, payload: HandoffAction, *, user: MovementOperator):
    return {'data': act_on_handoff(document_id, payload, confirm=False, department_scope=user['department_code'], actor_user_id=user['id'])}


@router.get('/department-materials')
def department_held_materials(page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200), keyword: str = Query(default='', max_length=100), plan_no: str = Query(default='', max_length=200), *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader):
    data, total = list_department_materials(page, page_size, department_scope=user['department_code'], keyword=keyword, plan_no=plan_no, table_filters=table_filters)
    return {'data': data, 'total': total}


@router.put('/{plan_id}/products/{product_id}/freeze', response_model=ProductionPlanEnvelope)
def freeze_product(plan_id: int, product_id: int, payload: ProductFreezeUpdate, *, _: PlanEditor):
    return {'data': change_product_freeze(plan_id, product_id, payload)}


@router.post('/operations/{kind}/{operation_id}/revoke', response_model=OutsourceCommandEnvelope)
def operation_revoke(kind: OperationKind, operation_id: int, payload: RevokeOperation, *, user: MovementOperator):
    return revoke_operation(kind, operation_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])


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
def order_plan_links(customer_order_ids: Annotated[list[int], Query(min_length=1, max_length=200)], *, _: PlanReader):
    return {'data': list_order_plan_links(customer_order_ids)}


@router.get('/preparation-parts', response_model=PreparationPartsEnvelope)
def preparation_parts(product_id: int = Query(gt=0), version: int = Query(gt=0),
                      plan_id: int | None = Query(default=None, gt=0), *, _: PlanReader):
    return {'data': preparation_options(product_id, version, plan_id)}


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProductionPlanEnvelope)
def plan_create(
    payload: ProductionPlanCreate,
    *, _: PlanCreator,
):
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
    *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader,
):
    data, total = list_work_orders(page, page_size, department_scope=user["department_code"], department_code=department_code,
                                  plan_id=plan_id, work_order_id=work_order_id, plan_no=plan_no, product_keyword=product_keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {"data": data, "total": total}


@router.put('/{plan_id}/products/{product_id}/schedule', response_model=WorkOrderScheduleEnvelope)
def product_schedule(plan_id: int, product_id: int, payload: ProductScheduleUpdate, *, user: PlanEditor):
    return {'data': update_product_schedule(plan_id, product_id, payload, department_scope=user['department_code'])}


@router.put("/department-work-orders/{order_id}/schedule", response_model=WorkOrderScheduleEnvelope)
def work_order_schedule(order_id: int, payload: WorkOrderScheduleUpdate, *, user: PlanEditor):
    return {"data": update_work_order_schedule(order_id, payload, department_scope=user["department_code"])}


@router.get("/department-work-orders/{order_id}/schedule-context", response_model=WorkOrderScheduleEnvelope)
def work_order_schedule_context(order_id: int, *, user: ScheduleContextReader):
    return {"data": get_schedule_context(order_id, department_scope=user["department_code"])}


@router.get("/progress", response_model=ProductionProgressEnvelope)
def production_progress(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=50),
    plan_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    plan_id: int | None = Query(default=None, gt=0),
    *, table_filters: Annotated[TableFilters, Depends()], user: PlanReader,
):
    data, total = list_production_progress(page, page_size, department_scope=user["department_code"],
                                          plan_no=plan_no, product_keyword=product_keyword, plan_id=plan_id, table_filters=table_filters)
    return {"data": data, "total": total}


@router.get("/department-movements", response_model=DepartmentLedgerEnvelope)
def department_ledger(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    department_code: str | None = Query(default=None, max_length=50),
    work_order_id: int | None = Query(default=None, gt=0),
    plan_no: str = Query(default="", max_length=200), product: str = Query(default="", max_length=200),
    date_from: date | None = None, date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader,
):
    data,total = list_department_movements(page,page_size,department_scope=user["department_code"],department_code=department_code,work_order_id=work_order_id, plan_no=plan_no, product=product, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {"data":data,"total":total}


@router.get('/handoff-feed', response_model=HandoffFeedEnvelope)
def handoff_feed(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    history: bool = False, department_code: str | None = Query(default=None, max_length=50), plan_no: str = Query(default="", max_length=200), product: str = Query(default="", max_length=200),
    date_from: date | None = None, date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader):
    data, total = list_handoff_feed(page, page_size, history=history,
        department_scope=user['department_code'], department_code=department_code, plan_no=plan_no, product=product, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': data, 'total': total}


@router.get("/handoff-tickets", response_model=HandoffTicketListEnvelope)
def handoff_ticket_list(
    direction: Literal['incoming', 'outgoing'] = 'incoming',
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    unreceived: bool = False, processed: bool = False, plan_no: str | None = Query(default=None, max_length=200),
    target_order_id: int | None = Query(default=None, gt=0),
    department_code: str | None = Query(default=None, max_length=50),
    *, user: WorkOrderReader,
):
    data,total = list_handoff_tickets(page,page_size,department_scope=user["department_code"],
        unreceived=unreceived,processed=processed,plan_no=plan_no,target_order_id=target_order_id,department_code=department_code,direction=direction)
    return {"data": data,"total": total}


@router.get("/department-work-orders/{order_id}/handoff-options", response_model=HandoffOptionsResponse)
def handoff_options(order_id: int, assignment_id: int | None = Query(default=None, gt=0),
                    output_material_node_id: str | None = Query(default=None, min_length=1, max_length=100), *, user: WorkOrderReader):
    return get_handoff_options(order_id, department_scope=user["department_code"], assignment_id=assignment_id, output_material_node_id=output_material_node_id)


@router.get("/department-work-orders/{order_id}/movements", response_model=DepartmentMovementListEnvelope)
def department_movement_list(
    order_id: int,
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200),
    input_material_node_id: str | None = Query(default=None, min_length=1, max_length=100),
    assignment_id: int | None = Query(default=None, gt=0),
    *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader,
):
    data, total = list_movements(order_id, page, page_size, department_scope=user["department_code"],
                                 input_material_node_id=input_material_node_id, assignment_id=assignment_id, table_filters=table_filters)
    return {"data": data, "total": total}


@router.post("/department-work-orders/{order_id}/movements", response_model=DepartmentMovementEnvelope)
def department_movement_create(
    order_id: int,
    payload: DepartmentMovementCreate,
    *, user: MovementOperator,
):
    return {"data": record_movement(order_id, payload, department_scope=user["department_code"], actor_user_id=user["id"])}


@router.get("/warehouse/department-stocks", response_model=WarehouseStocksEnvelope)
def department_stock_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), department_code: str | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader):
    data, total = department_warehouse_stocks(page, page_size, department_scope=user["department_code"], department_code=department_code, table_filters=table_filters)
    return {"data": data, "total": total}


@router.post("/qc/rework/{ticket_id}/events", response_model=QcCommandEnvelope)
def quality_rework_event(ticket_id: int, payload: QcReworkAction, *, user: MovementOperator):
    if payload.action == 'return':
        return {'data': create_rework_handoff(ticket_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}
    return {"data": record_rework(ticket_id, payload, department_scope=user["department_code"], actor_user_id=user["id"])}


@router.post('/reports/production.xlsx')
def production_report(payload: ProductionReportExport, *, user: ReportExporter):
    content, filename = export_production_report(report_type=payload.report_type, department_code=payload.department_code,
        plan_nos=payload.plan_nos, delivery_from=payload.delivery_from, delivery_to=payload.delivery_to, product=payload.product,
        department_scope=user['department_code'])
    return Response(content=content, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f"attachment; filename=production-report.xlsx; filename*=UTF-8''{quote(filename)}", 'Cache-Control': 'no-store'})


@router.get('/reports/plan-choices', response_model=ReportPlanChoicesEnvelope)
def report_orders(
    report_type: Literal['summary', 'department'] = 'summary',
    department_code: str | None = Query(default=None, max_length=100),
    plan_no: str | None = Query(default=None, max_length=200),
    delivery_from: date | None = None, delivery_to: date | None = None,
    *, user: PlanReader,
):
    return {'data': report_plan_choices(report_type=report_type, department_code=department_code,
        plan_no=plan_no.strip() if plan_no else None, delivery_from=delivery_from, delivery_to=delivery_to,
        department_scope=user['department_code'])}


@router.get("/{plan_id}/products/{product_id}/snapshot", response_model=PlanProductSnapshotEnvelope)
def plan_product_snapshot(plan_id: int, product_id: int, *, user: PlanReader):
    return {"data": get_plan_product_snapshot(plan_id, product_id, department_scope=user["department_code"])}




@router.get("/{plan_id}", response_model=ProductionPlanEnvelope)
def plan_detail(plan_id: int, *, _: PlanReader):
    return {"data": get_plan(plan_id)}


@router.put("/{plan_id}", response_model=ProductionPlanEnvelope)
def plan_update(
    plan_id: int,
    payload: ProductionPlanUpdate,
    *, _: PlanEditor,
):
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
    action: Literal["confirm", "unconfirm", "complete", "reopen"],
    expected_revision: int = Query(gt=0),
    *, user: PlanConfirmer,
):
    return {"data": change_plan_status(plan_id, action, expected_revision, user["username"])}


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def plan_delete(
    plan_id: int,
    expected_revision: int = Query(gt=0),
    *, _: PlanEditor,
):
    delete_plan(plan_id, expected_revision)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
