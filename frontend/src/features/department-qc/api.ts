import { service } from '@/api/request'
import type { DepartmentWorkOrder } from '@/features/production-plans'

export type QcMaterial = { order: DepartmentWorkOrder; available_good: string; available_scrap: string }
export type ScrapBatch = { items: { order_id: number; quantity: number; request_id: string }[]; note: string }

export async function queryQcMaterials(page: number, signal: AbortSignal) {
  const response = await service.get<{ data: QcMaterial[]; total: number }>('/departments/qc/materials', { params: { page }, signal })
  return response.data
}

export async function issueScrapBatch(payload: ScrapBatch) {
  await service.post('/departments/qc/scrap-issues', payload)
}
