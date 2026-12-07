import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'
import type { DepartmentWorkOrder } from '@/features/production-plans'

export type QcAssignment = { id: number; worker_name: string; process_name: string; workshop_code: string; quantity: number; inspected: boolean; created_at: string }
export type QcReceipt = {
  id: number
  work_order_id: number
  factory_code: string
  product_name: string
  material_name: string
  plan_no: string
  handoff_no: string
  document_type: 'normal' | 'piecework'
  worker_name: string
  quantity: number
  available_quantity: number
  plan_status: string
  source_kind: 'handoff' | 'warehouse' | 'return'
  source_id: number
  assignments: QcAssignment[]
  created_at: string
}
export type QcMaterial = { order: DepartmentWorkOrder; available_good: string; available_scrap: string; receipts: QcReceipt[] }
export type ScrapBatch = { items: { order_id: number; quantity: number; request_id: string }[]; note: string }

export async function queryQcMaterials(page: number, signal: AbortSignal, qualityStatus?: 'good' | 'scrap', keyword = '', planNo = '', tableQuery: TableQuery = {}) {
  const response = await service.get<{ data: QcMaterial[]; total: number }>('/departments/qc/materials', { params: { page, quality_status: qualityStatus, ...tableQuery, keyword, plan_no: planNo }, signal })
  return response.data
}

export async function issueScrapBatch(payload: ScrapBatch) {
  await service.post('/departments/qc/scrap-issues', payload)
}
