import { service } from '@/api/request'

export const stockLocationNames = { transit: '半成品仓', finished: '成品仓', scrap: '报废仓' } as const
export type StockLocation = keyof typeof stockLocationNames
export type WarehouseStock = { version_value: string; frozen_transfer: boolean; source_department: string | null; processing_status: string | null; reserved_quantity: string; stock_location: StockLocation; id: number; arrival_date: string; product_id: number; material_key: string; product: string; material: string; available_quantity: string; completed_department: string | null }
export type WarehouseStockGroup = {
  stock_location: StockLocation; factory_code: string; name: string; search_labels: [string, string][]
  batch_ids: number[]; oldest_rank: number; stock: WarehouseStock | null
}
export type WarehousePick = {
  ticket_no: string
  id: number; plan_no: string; product: string; material: string; quantity: string
  department: string; actor_username: string; created_at: string; sources: string; note: string
}
export async function queryWarehouseStockGroups() {
  return (await service.get<{ data: WarehouseStockGroup[] }>('/production-plans/warehouse/stocks', { params: { grouped: true } })).data.data
}
export async function queryWarehouseStockBatches(ids: number[], signal: AbortSignal) {
  const rows: WarehouseStock[] = []
  for (let start = 0; start < ids.length; start += 200) {
    const { data } = await service.get<{ data: WarehouseStock[] }>('/production-plans/warehouse/stocks', {
      params: { lot_ids: ids.slice(start, start + 200) }, paramsSerializer: { indexes: null }, signal,
    })
    rows.push(...data.data)
  }
  return rows
}
export async function queryWarehousePicks(page: number, pickId?: number) {
  return (await service.get<{ data: WarehousePick[]; total: number }>('/production-plans/warehouse/picks', { params: { page, page_size: 50, pick_id: pickId } })).data
}

export type WarehouseDispatchPlan = { id: number; plan_no: string }
export type WarehouseDispatchTarget = { is_finished: boolean; source_units_per_item: number; source_department: string; target_order_id: number; warehouse_order_id: number; department: string; material: string; available_quantity: string }
export async function queryDispatchPlans(lotId: number, keyword = '') {
  return (await service.get<{ data: WarehouseDispatchPlan[] }>(`/production-plans/warehouse/lots/${lotId}/dispatch-plans`, { params: { keyword: keyword || undefined } })).data.data
}
export async function queryDispatchTargets(lotId: number, planId: number) {
  return (await service.get<{ data: WarehouseDispatchTarget[] }>(`/production-plans/warehouse/lots/${lotId}/dispatch-targets`, { params: { plan_id: planId } })).data.data
}
export async function dispatchWarehouse(stock: WarehouseStock, target: WarehouseDispatchTarget, quantity: number, requestId: string, note: string) {
  return (await service.post<{ id: number }>(`/production-plans/warehouse/orders/${target.target_order_id}/dispatch`, {
    product_id: stock.product_id, material_key: stock.material_key, warehouse_order_id: target.warehouse_order_id,
    frozen_lot_id: stock.id,
    quantity: quantity * target.source_units_per_item, request_id: requestId, note,
  })).data
}

export type WarehouseCheckpoint = { material_key: string; material_node_id: string; department_node_id: string; department_code: string; operation_name: string; department_occurrence: number }
export type WarehouseCatalog = {
  data: { id?: number; key?: string; label: string }[]
  departments: { code: string; name: string }[]
  versions: { version: number; value: string }[]
  checkpoints: WarehouseCheckpoint[]
  version: number | null; version_value: string; finished_material_key: string
}
export async function queryManualStockChoices(keyword = '', productId?: number, version?: number, signal?: AbortSignal) {
  return (await service.get<WarehouseCatalog>('/production-plans/warehouse/manual-choices', {
    params: { keyword, product_id: productId, version: version }, signal,
  })).data
}
export async function recordManualStock(payload: { version: number; completed_material_node_id: string | null; completed_department_node_id: string | null; processing_status: string | null; stock_location: StockLocation; product_id: number; material_key: string; quantity: number; note: string; request_id: string }) {
  return (await service.post<{ id: number }>('/production-plans/warehouse/manual-stock', payload)).data
}
