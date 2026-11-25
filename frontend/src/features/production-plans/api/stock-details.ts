import { service } from '@/api/request'

export type PlanStockDetails = {
  finished: {
    product_id: number
    product: string
    version: string
    requested_quantity: number
    lots: {
      lot_id: number
      arrival_date: string
      reserved_quantity: number
      shipped_quantity: number
      locked_quantity: number
      released_quantity: number
    }[]
  }[]
  material_locks: {
    assignment_id: number
    lot_id: number; product: string; material: string; reserved_quantity: string
    used_quantity: string; locked_quantity: string; released_quantity: string
  }[]
  material_uses: {
    allocation_id: number
    lot_id: number
    product: string
    material: string
    target_department: string | null
    quantity: string
  }[]
  material_total: number
}

export async function queryPlanStockDetails(planId: number, page: number, signal: AbortSignal) {
  return (await service.get<PlanStockDetails>(`/production-plans/${planId}/stock-details`, { params: { page }, signal })).data
}
