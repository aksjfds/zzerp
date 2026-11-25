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
    act_on_handoff,
    assignment_preview,
    auto_assignments,
    change_plan_status,
    change_product_freeze,
    create_movement_handoff,
    create_plan,
    create_rework_handoff,
    delete_plan,
    department_warehouse_stocks,
    export_production_report,
    get_handoff_options,
    get_plan,
    get_plan_product_snapshot,
    get_schedule_context,
    list_department_materials,
    list_department_movements,
    list_handoff_feed,
    list_handoff_tickets,
    list_movements,
    list_plans,
    list_production_progress,
    list_work_orders,
    plan_stock_details,
    record_movement,
    record_rework,
    report_order_choices,
    revoke_operation,
    save_assignments,
    update_plan,
    update_work_order_schedule,
)
from schemas.handoffs import HandoffAction, HandoffFeedEnvelope
from schemas.outsourcing import (
    OutsourceCommandEnvelope,
)
from schemas.plan_stock_details import PlanStockDetails
from schemas.planning import (
    DepartmentMovementCreate,
    DepartmentMovementEnvelope,
    DepartmentMovementListEnvelope,
    DepartmentWorkOrderListEnvelope,
    HandoffOptionsResponse,
    HandoffTicketListEnvelope,
    PlanProductSnapshotEnvelope,
    ProductFreezeUpdate,
    ProductionPlanCreate,
    ProductionPlanEnvelope,
    ProductionPlanListEnvelope,
    ProductionPlanUpdate,
    ProductionProgressEnvelope,
    ReportOrderChoicesEnvelope,
    WorkOrderScheduleEnvelope,
    WorkOrderScheduleUpdate,
)
from schemas.quality import (
    QcCommandEnvelope,
    QcReworkAction,
)
from schemas.reports import ProductionReportExport
from schemas.revocations import DepartmentLedgerEnvelope, OperationKind, RevokeOperation
from schemas.stock_assignments import StockAssignmentUpdate
from schemas.warehouse import (
    WarehouseStocksEnvelope,
)

PlanReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW))]
ReportExporter = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, csrf=True))]
PlanCreator = Annotated[dict, Depends(require_any_permission(PLAN_ADD, csrf=True))]
PlanEditor = Annotated[dict, Depends(require_any_permission(PLAN_EDIT, csrf=True))]
PlanCanceller = Annotated[dict, Depends(require_any_permission(PLAN_CANCEL, csrf=True))]
PlanConfirmer = Annotated[dict, Depends(require_any_permission(PLAN_CONFIRM, csrf=True))]
WorkOrderReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, DEPARTMENT_WORK_ORDER_VIEW))]
MovementOperator = Annotated[dict, Depends(require_any_permission(DEPARTMENT_WORK_ORDER_OPERATE, csrf=True))]

router = APIRouter(prefix="/production-plans", tags=["production-plans"])


@router.get('/{plan_id}/stock-assignments')
def stock_assignment_preview(plan_id: int, *, user: PlanReader):
    return assignment_preview(plan_id, department_scope=user['department_code'])


@router.get('/{plan_id}/stock-assignments/auto')
def stock_assignment_auto(plan_id: int, *, user: PlanReader):
    return auto_assignments(plan_id, department_scope=user['department_code'])


@router.put('/{plan_id}/stock-assignments')
def stock_assignment_save(plan_id: int, payload: StockAssignmentUpdate, *, user: PlanEditor):
    return save_assignments(plan_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])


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
    page_size: int = Query(default=50, gt=0, le=200), *, user: WorkOrderReader):
    data, total = list_department_materials(page, page_size, department_scope=user['department_code'])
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
    order_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    order_from: date | None = None,
    order_to: date | None = None,
    delivery_from: date | None = None,
    delivery_to: date | None = None,
    sort_by: Literal['status', 'order_date', 'delivery_date'] | None = None,
    sort_direction: Literal['asc', 'desc'] = 'asc',
    *, _: PlanReader,
):
    data, total = list_plans(page, page_size, order_no=order_no, product_keyword=product_keyword,
        order_from=order_from, order_to=order_to, delivery_from=delivery_from, delivery_to=delivery_to,
        sort_by=sort_by, sort_direction=sort_direction)
    return {"data": data, "total": total}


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
    order_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    *, user: WorkOrderReader,
):
    data, total = list_work_orders(page, page_size, department_scope=user["department_code"], department_code=department_code,
                                  plan_id=plan_id, work_order_id=work_order_id, order_no=order_no, product_keyword=product_keyword)
    return {"data": data, "total": total}


@router.put("/department-work-orders/{order_id}/schedule", response_model=WorkOrderScheduleEnvelope)
def work_order_schedule(order_id: int, payload: WorkOrderScheduleUpdate, *, user: PlanEditor):
    return {"data": update_work_order_schedule(order_id, payload, department_scope=user["department_code"])}


@router.get("/department-work-orders/{order_id}/schedule-context", response_model=WorkOrderScheduleEnvelope)
def work_order_schedule_context(order_id: int, *, user: PlanEditor):
    return {"data": get_schedule_context(order_id, department_scope=user["department_code"])}


@router.get("/progress", response_model=ProductionProgressEnvelope)
def production_progress(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=50),
    order_no: str | None = Query(default=None, max_length=200),
    product_keyword: str | None = Query(default=None, max_length=200),
    plan_id: int | None = Query(default=None, gt=0),
    *, user: PlanReader,
):
    data, total = list_production_progress(page, page_size, department_scope=user["department_code"],
                                          order_no=order_no, product_keyword=product_keyword, plan_id=plan_id)
    return {"data": data, "total": total}


@router.get("/department-movements", response_model=DepartmentLedgerEnvelope)
def department_ledger(
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    department_code: str | None = Query(default=None, max_length=50),
    work_order_id: int | None = Query(default=None, gt=0),
    *, user: WorkOrderReader,
):
    data,total = list_department_movements(page,page_size,department_scope=user["department_code"],department_code=department_code,work_order_id=work_order_id)
    return {"data":data,"total":total}


@router.get('/handoff-feed', response_model=HandoffFeedEnvelope)
def handoff_feed(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    history: bool = False, department_code: str | None = Query(default=None, max_length=50), *, user: WorkOrderReader):
    data, total = list_handoff_feed(page, page_size, history=history,
        department_scope=user['department_code'], department_code=department_code)
    return {'data': data, 'total': total}


@router.get("/handoff-tickets", response_model=HandoffTicketListEnvelope)
def handoff_ticket_list(
    direction: Literal['incoming', 'outgoing'] = 'incoming',
    page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
    unreceived: bool = False, processed: bool = False, order_no: str | None = Query(default=None, max_length=200),
    target_order_id: int | None = Query(default=None, gt=0),
    department_code: str | None = Query(default=None, max_length=50),
    *, user: WorkOrderReader,
):
    data,total = list_handoff_tickets(page,page_size,department_scope=user["department_code"],
        unreceived=unreceived,processed=processed,order_no=order_no,target_order_id=target_order_id,department_code=department_code,direction=direction)
    return {"data": data,"total": total}


@router.get("/department-work-orders/{order_id}/handoff-options", response_model=HandoffOptionsResponse)
def handoff_options(order_id: int, assignment_id: int | None = Query(default=None, gt=0), *, user: WorkOrderReader):
    return get_handoff_options(order_id, department_scope=user["department_code"], assignment_id=assignment_id)


@router.get("/department-work-orders/{order_id}/movements", response_model=DepartmentMovementListEnvelope)
def department_movement_list(
    order_id: int,
    page: int = Query(default=1, gt=0),
    page_size: int = Query(default=50, gt=0, le=200),
    input_material_node_id: str | None = Query(default=None, min_length=1, max_length=100),
    assignment_id: int | None = Query(default=None, gt=0),
    *, user: WorkOrderReader,
):
    data, total = list_movements(order_id, page, page_size, department_scope=user["department_code"],
                                 input_material_node_id=input_material_node_id, assignment_id=assignment_id)
    return {"data": data, "total": total}


@router.post("/department-work-orders/{order_id}/movements", response_model=DepartmentMovementEnvelope)
def department_movement_create(
    order_id: int,
    payload: DepartmentMovementCreate,
    *, user: MovementOperator,
):
    return {"data": record_movement(order_id, payload, department_scope=user["department_code"], actor_user_id=user["id"])}


@router.get("/warehouse/department-stocks", response_model=WarehouseStocksEnvelope)
def department_stock_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), department_code: str | None = None, *, user: WorkOrderReader):
    data, total = department_warehouse_stocks(page, page_size, department_scope=user["department_code"], department_code=department_code)
    return {"data": data, "total": total}


@router.post("/qc/rework/{ticket_id}/events", response_model=QcCommandEnvelope)
def quality_rework_event(ticket_id: int, payload: QcReworkAction, *, user: MovementOperator):
    if payload.action == 'return':
        return {'data': create_rework_handoff(ticket_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}
    return {"data": record_rework(ticket_id, payload, department_scope=user["department_code"], actor_user_id=user["id"])}


@router.post('/reports/production.xlsx')
def production_report(payload: ProductionReportExport, *, user: ReportExporter):
    content, filename = export_production_report(report_type=payload.report_type, department_code=payload.department_code,
        order_nos=payload.order_nos, delivery_from=payload.delivery_from, delivery_to=payload.delivery_to,
        department_scope=user['department_code'])
    return Response(content=content, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f"attachment; filename=production-report.xlsx; filename*=UTF-8''{quote(filename)}", 'Cache-Control': 'no-store'})


@router.get('/reports/order-choices', response_model=ReportOrderChoicesEnvelope)
def report_orders(
    report_type: Literal['summary', 'department'] = 'summary',
    department_code: str | None = Query(default=None, max_length=100),
    order_no: str | None = Query(default=None, max_length=200),
    delivery_from: date | None = None, delivery_to: date | None = None,
    *, user: PlanReader,
):
    return {'data': report_order_choices(report_type=report_type, department_code=department_code,
        order_no=order_no.strip() if order_no else None, delivery_from=delivery_from, delivery_to=delivery_to,
        department_scope=user['department_code'])}


@router.get("/{plan_id}/products/{product_id}/snapshot", response_model=PlanProductSnapshotEnvelope)
def plan_product_snapshot(plan_id: int, product_id: int, *, user: PlanReader):
    return {"data": get_plan_product_snapshot(plan_id, product_id, department_scope=user["department_code"])}


@router.get('/{plan_id}/stock-details', response_model=PlanStockDetails)
def stock_details(plan_id: int, page: int = Query(default=1, gt=0), *, user: PlanReader):
    return plan_stock_details(plan_id, page, 30, department_scope=user['department_code'])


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
