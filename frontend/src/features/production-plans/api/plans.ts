import type { TableQuery } from '@/shared/table/useTableTimeSort'
import type { SalesHandoffLine } from '@/features/handoff-documents'
import { service } from '@/api/request'
import type { Operation } from './operations'
import type { PlanAction, PlanProductDesign, ProductionPlan, ProductionPlanInput } from '../domain/types'

export type PlanSort = 'status' | 'order_date' | 'delivery_date'

export type PlanListFilters = TableQuery & {
  is_completed?: boolean
  plan_id?: number
  kind?: 'order' | 'stock'
  sort_by?: PlanSort; sort_direction?: 'asc' | 'desc'
  plan_no?: string; product_keyword?: string
  order_from?: string; order_to?: string; delivery_from?: string; delivery_to?: string
}

export type OrderPlanLink = { customer_order_id: number; customer_order_item_id: number; plan_item_id: number; plan_id: number; plan_no: string; version_value: string }
export async function queryOrderPlanLinks(orderIds: number[], signal: AbortSignal) {
  const params = new URLSearchParams()
  orderIds.forEach(id => params.append('customer_order_ids', String(id)))
  return (await service.get<{ data: OrderPlanLink[] }>('/production-plans/order-plan-links', { params, signal })).data.data
}

export type PreparationPartChoice = { part_node_id: string; part_no: string; part_name: string; first_departments: { id: string; name: string; code: string }[] }
export async function queryPreparationParts(productId: number, version: number) {
  return (await service.get<{ data: PreparationPartChoice[] }>('/production-plans/preparation-parts', {
    params: { product_id: productId, version },
  })).data.data
}

export async function queryPlans(page: number, filters: PlanListFilters, signal: AbortSignal) {
  const response = await service.get<{ data: ProductionPlan[]; total: number }>('/production-plans', {
    params: { page, ...filters }, signal,
  })
  return response.data
}

export async function savePlan(input: ProductionPlanInput, plan?: ProductionPlan) {
  const response = plan
    ? await service.put<{ data: ProductionPlan }>(`/production-plans/${plan.id}`, {
        ...input, expected_revision: plan.revision,
      })
    : await service.post<{ data: ProductionPlan }>('/production-plans', input)
  return response.data.data
}

export async function changePlanStatus(plan: ProductionPlan, action: PlanAction) {
  const response = await service.post<{ data: ProductionPlan }>(
    `/production-plans/${plan.id}/${action}`, null,
    { params: { expected_revision: plan.revision } },
  )
  return response.data.data
}

export async function deletePlan(plan: ProductionPlan) {
  await service.delete(`/production-plans/${plan.id}`, {
    params: { expected_revision: plan.revision },
  })
}

export async function changeProductFreeze(plan: ProductionPlan, planItemId: number, note: string | null) {
  const response = await service.put<{ data: ProductionPlan }>(`/production-plans/${plan.id}/items/${planItemId}/freeze`, {
    expected_revision: plan.revision, freeze_note: note,
  })
  return response.data.data
}

export type PlanProduct = {
  version_value: string
  version: number
  id: number
  customer_id: number
  product_name: string
  factory_code: string
}

export async function queryPlanProducts(customerId: number | undefined, keyword = '') {
  const response = await service.get<{ data: PlanProduct[] }>('/products', {
    params: { customer_id: customerId, keyword: keyword || undefined, page: 1, page_size: 50 },
  })
  return response.data.data
}


export type WorkOrderComponent = {
  upstream_departments: string[]
  material_node_id: string
  part_no: string
  part_name: string
  required_quantity: string
  received_quantity: string
}

export type WorkOrderSchedule = {
  id: number
  scheduled_date: string | null
  schedule_revision: number
}

export async function saveWorkOrderSchedule(order: DepartmentWorkOrder, scheduledDate: string | null, orders?: WorkOrderSchedule[]) {
  const context = orders ?? (await service.get<{ data: WorkOrderSchedule[] }>(`/production-plans/department-work-orders/${order.id}/schedule-context`)).data.data
  const response = await service.put<{ data: WorkOrderSchedule[] }>(
    `/production-plans/department-work-orders/${order.id}/schedule`,
    { scheduled_date: scheduledDate, expected_revision: order.schedule_revision,
      expected_revisions: Object.fromEntries(context.map(item => [item.id, item.schedule_revision])) },
  )
  return response.data.data
}

export type ProductScheduleItem = { id: number; scheduled_date: string | null; expected_revision: number }
export async function saveProductSchedule(planId: number, planItemId: number, items: ProductScheduleItem[]) {
  return (await service.put<{ data: WorkOrderSchedule[] }>(
    `/production-plans/${planId}/items/${planItemId}/schedule`, { items },
  )).data.data
}

export async function queryAssignmentOptions(orderId: number) {
  return (await service.get<{ data: { workshops: { code: string; name: string }[]; available_quantity: string } }>(`/production-plans/department-work-orders/${orderId}/assignment-options`)).data.data
}

export type WorkshopAssignment = {
  id: number; worker_id: number; process_id: number; worker_name: string; process_name: string
  workshop_code: string; workshop_name: string
  quantity: string; issued_quantity: string; remaining_quantity: string; created_at: string; note: string
}
export async function createWorkshopAssignment(orderId: number, payload: { workshop_code: string; worker_id: number; process_id: number; quantity: number; request_id: string; note: string }) {
  return (await service.post<{ data: WorkshopAssignment }>(`/production-plans/department-work-orders/${orderId}/assignments`, payload)).data.data
}
export type DepartmentWorkOrder = WorkOrderSchedule & {
  plan_item_id: number
  execution_target_code: string
  is_frozen: boolean
  version_value: string
  preparation_type: 'finished' | 'parts' | null
  downstream_work_order_ids: number[]
  lost_quantity: string
  assignments: WorkshopAssignment[]
  department_occurrence: number
  upstream_departments: string[]
  downstream_departments: string[]
  can_issue: boolean
  supports_workshop_assignment: boolean
  requires_inspection: boolean
  good_quantity: string
  scrap_quantity: string
  rework_quantity: string
  id: number
  production_plan_id: number
  material_node_id: string
  department_node_id: string
  plan_no: string
  order_quantity: number | null
  customer_name: string
  product_id: number
  factory_code: string
  product_name: string
  part_no: string
  part_name: string
  department_code: string
  department_name: string
  can_receive: boolean
  plan_quantity: number
  received_quantity: string
  issued_quantity: string
  plan_status: ProductionPlan['status']
  components: WorkOrderComponent[]
}

type WorkOrderFilters = TableQuery & {
  date_from?: string; date_to?: string
  page: number
  department_code?: string
  plan_id?: number
  work_order_id?: number
  plan_no?: string
  product_keyword?: string
}

export async function queryDepartmentWorkOrders(params: WorkOrderFilters) {
  return readWorkOrders('/production-plans/department-work-orders', params)
}

async function readWorkOrders(path: string, params: WorkOrderFilters) {
  return (await service.get<{ data: DepartmentWorkOrder[]; total: number }>(path, { params })).data
}

export function departmentWorkOrderQuery(code: string) {
  return (params: WorkOrderFilters) =>
    readWorkOrders(`/departments/${code}/work-orders`, { ...params, department_code: code })
}

export type ProgressProduct = {
  plan_item_id: number
  version_value: string
  preparation_type: 'finished' | 'parts' | null
  completed_quantity: string
  order_quantity: number | null
  plan_quantity: number
  product_id: number
  factory_code: string
  product_name: string
  search_materials: { part_no: string; part_name: string }[]
  plan_status: DepartmentWorkOrder['plan_status'] | null
  can_schedule: boolean
  materials: {
    order_quantity: number | null
    plan_quantity: number
    material_node_id: string
    part_no: string
    part_name: string
    work_orders: (DepartmentWorkOrder & { schedule_rank: number })[]
  }[]
}

export async function queryProductionProgress(params: TableQuery & { page: number; plan_no?: string; product_keyword?: string; plan_id?: number; plan_item_id?: number; summary?: boolean }, signal?: AbortSignal) {
  return (await service.get<{ data: ProgressPlan[]; total: number }>(
    '/production-plans/progress', { params: { ...params, page_size: 20 }, signal },
  )).data
}

export type ProgressPlan = {
  production_plan_id: number
  plan_no: string
  customer_name: string
  products: ProgressProduct[]
}

export type DepartmentMovementInput = {
  output_material_node_id?: string | null
  freeze_to_warehouse?: boolean
  processing_status?: string | null
  source_department_code?: string | null
  assignment_id?: number | null
  quality_status: 'good' | 'scrap'
  direction: 'receipt' | 'issue'
  quantity: number
  note: string
  request_id: string
  receipt_source: 'ticket' | 'warehouse' | null
  ticket_id: number | null
  warehouse_pick_id: number | null
  input_material_node_id: string | null
  target_work_order_id: number | null
}

export type DepartmentMovement = Omit<DepartmentMovementInput, 'receipt_source'> & {
  version_value: string
  assignment_worker_name: string
  assignment_process_name: string
  is_finished: boolean
  display_quantity: number
  worker_id: number | null
  process_id: number | null
  document_type: 'normal' | 'piecework'
  worker_name: string
  piecework_process: string
  receipt_source: 'external' | 'ticket' | 'warehouse' | null
  warehouse_pick_id: number | null
  source_department: string | null
  target_department: string | null
  id: number
  actor_username: string
  created_at: string
  ticket_no: string | null
  material_no: string
  material_name: string
}

export async function recordDepartmentMovement(orderId: number, payload: DepartmentMovementInput) {
  const response = await service.post<{ data: DepartmentMovement }>(
    `/production-plans/department-work-orders/${orderId}/movements`, payload,
  )
  return response.data.data
}

export async function queryDepartmentMovements(orderId: number, page = 1, inputMaterialNodeId?: string, assignmentId?: number, tableQuery: TableQuery = {}) {
  const response = await service.get<{ data: DepartmentMovement[]; total: number }>(
    `/production-plans/department-work-orders/${orderId}/movements`,
    { params: { ...tableQuery, page, page_size: 50, input_material_node_id: inputMaterialNodeId, assignment_id: assignmentId } },
  )
  return response.data
}

export type DepartmentLedgerMovement = DepartmentMovement & {
  kind?: 'movement'
  plan_no: string; factory_code: string; product_name: string; department_name: string
}
export type DepartmentLedgerRecord = Operation & {
  version_value: string; ticket_nos: string[]; handoff: string; can_revoke: boolean; revoke_blocker: string | null; movement: DepartmentLedgerMovement | null
}
export type MaterialHistoryFilters = TableQuery & { plan_no?: string; product?: string; date_from?: string; date_to?: string }
export async function queryDepartmentLedger(page: number, departmentCode?: string, path = '/production-plans/department-movements', workOrderId?: number, filters: MaterialHistoryFilters = {}) {
  return (await service.get<{ data: DepartmentLedgerRecord[]; total: number }>(
    path, { params: { page, page_size: 50, department_code: departmentCode, work_order_id: workOrderId, ...filters } },
  )).data
}

export type HandoffOptions = {
  freeze_to_warehouse: boolean
  warehouse_quality_sources: { code: string; name: string; available_quantity: string }[]
  available_scrap_quantity: string | null
  available_issue_quantity: string | null
  can_receive: boolean
  targets: { is_warehouse: boolean; requires_processing_status: boolean; is_finished: boolean; source_units_per_item: number; id: number; label: string; department_name: string; can_piecework: boolean }[]
}
export type HandoffTicket = {
  original_worker_id?: number | null
  frozen_product?: boolean
  source_record_id: number | null; revision: number; department_code: string
  status: 'pending' | 'confirmed' | 'received' | 'cancelled' | 'revoked'
  sales_lines?: SalesHandoffLine[]
  is_finished: boolean
  outsource_available_quantity: string | null
  outsource_pending_return: boolean
  document_type: 'normal' | 'piecework'
  worker_name: string
  piecework_process: string
  kind: 'normal' | 'rework' | 'return' | 'warehouse' | 'frozen' | 'component' | 'scrap' | 'terminal' | 'sales'
  order_no?: string | null
  version_value?: string
  issued_at?: string | null
  action: 'none' | 'receive' | 'inspect' | 'rework_receive' | 'rework_return' | 'outsource' | 'confirm' | 'frozen_receive' | 'qc_receive' | 'cleanup_receive'
  receipt_id: number | null
  can_receive: boolean
  id: number; ticket_no: string; plan_no: string; material_no: string; material_name: string
  factory_code: string; product_name: string
  source_department: string; target_department: string; target_operation_code?: string | null; quantity: number; received_quantity: string
  created_at: string; note: string; target_work_order_id: number | null; plan_status: ProductionPlan['status']
}
export async function queryHandoffOptions(orderId: number, assignmentId?: number, outputMaterialNodeId?: string) {
  return (await service.get<HandoffOptions>(`/production-plans/department-work-orders/${orderId}/handoff-options`, { params: { assignment_id: assignmentId, output_material_node_id: outputMaterialNodeId } })).data
}
export async function queryHandoffTickets(params: { page: number; unreceived: boolean; processed?: boolean; plan_no?: string; department_code?: string; direction?: 'incoming' | 'outgoing' }) {
  return (await service.get<{ data: HandoffTicket[]; total: number }>('/production-plans/handoff-tickets', { params })).data
}


export async function queryPlanProductDesign(planId: number, planItemId: number) {
  const response = await service.get<{ data: PlanProductDesign }>(
    `/production-plans/${planId}/items/${planItemId}/design`,
  )
  return response.data.data
}
