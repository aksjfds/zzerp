import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'

export type QualityRow = {
  qc_worker_name: string
  version_value: string
  lost_quantity: string
  repair_kind: 'original' | 'cross' | null
  repair_worker_name: string
  id: number
  work_order_id: number
  source_ref: string
  plan_no: string
  product: string
  material: string
  department: string
  quantity: string
  plan_status: string
  created_at: string
  actor_username: string
  note: string
  good_quantity: string
  scrap_quantity: string
  rework_quantity: string
  repair_department: string

}
export type InspectionBatch = Pick<QualityRow, 'id' | 'work_order_id' | 'plan_no' | 'product' | 'material' | 'quantity'> & { source_kind: 'handoff' | 'return' | 'warehouse'; assignment_id: number }
export type InspectionInput = {
  assignment_id: number
  lost_quantity: number
  repair_kind: 'original' | 'cross' | null
  good_quantity: number
  scrap_quantity: number
  rework_quantity: number
  repair_department_code: string | null
  request_id: string
  note: string
}
export type RepairTarget = { code: string; label: string }
export type QualityEvent = {
  worker_id: number | null
  worker_name: string
  key: string
  kind: 'inspection' | 'receive' | 'return'
  round: number
  created_at: string
  actor_username: string
  department: string
  quantity: string
  ticket_no: string
  note: string
  repaired_quantity: string
  unrepaired_quantity: string
  inspection: QualityRow | null
}
export type QualityBatch = {
  version_value: string
  id: number
  source_ref: string
  plan_no: string
  product: string
  material: string
  quantity: string
  status: 'stocked' | 'awaiting_stock' | 'finished' | 'awaiting_repair_receipt' | 'repairing' | 'awaiting_reinspection'
  events: QualityEvent[]
}
export async function queryQuality(page: number) {
  return (await service.get<{ data: QualityBatch[]; total: number }>('/production-plans/qc/history', {
    params: { page, page_size: 20 },
  })).data
}
export async function queryRepairTargets(orderId: number) {
  return (await service.get<{ data: RepairTarget[] }>(`/production-plans/qc/orders/${orderId}/targets`)).data.data
}
export type QualityOrigin = { department_code: string; worker_name: string }
export async function queryQualityOrigin(batch: InspectionBatch) {
  return (await service.get<{ data: QualityOrigin }>('/production-plans/qc/source-origin', { params: { source_kind: batch.source_kind, source_id: batch.id } })).data.data
}
export type WorkerTicket = { version_value: string; lost_quantity: string; defective_quantity: string; id: string; ticket_no: string; piecework_process: string; quantity: string; good_quantity: string; scrap_quantity: string; unsettled_quantity: string; first_only: boolean; created_at: string; note: string; plan_no: string; product: string; material: string; events: QualityEvent[] }
export type WorkerResult = { lost_quantity: string; defective_quantity: string; worker_id: number; worker_name: string; quantity: string; good_quantity: string; scrap_quantity: string; unsettled_quantity: string; tickets: WorkerTicket[] }
export async function queryWorkers(page: number, workerName: string, planNo = '', product = '', process = '', tableQuery: TableQuery = {}) {
  return (await service.get<{ data: WorkerResult[]; total: number }>('/production-plans/piecework/workers', { params: { page, page_size: 20, worker_name: workerName.trim() || undefined, ...tableQuery, plan_no: planNo, product, process } })).data
}
export async function saveInspection(input: InspectionInput) {
  await service.post('/production-plans/qc/inspections', input)
}
export type ReworkInput = {
  worker_id?: number | null
  action: 'receive' | 'return'
  quantity?: number
  repaired_quantity?: number
  unrepaired_quantity?: number
  request_id: string
  note: string
}
export async function saveRework(ticketId: number, input: ReworkInput) {
  await service.post(`/production-plans/qc/rework/${ticketId}/events`, input)
}
