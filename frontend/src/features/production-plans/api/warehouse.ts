import { service } from '@/api/request'

export const stockLocationNames = { transit: '半成品仓', finished: '成品仓', scrap: '报废仓' } as const
export type StockLocation = keyof typeof stockLocationNames
export type WarehouseStock = { source_version_value: string; frozen_transfer: boolean; source_department: string | null; processing_status: string | null; finished_version_value: string; reserved_quantity: string; stock_location: StockLocation; id: number; arrival_date: string; product_id: number; material_key: string; product: string; material: string; available_quantity: string; completed_step: { sequence: number; department: string } | null }
export type WarehousePick = {
  ticket_no: string
  id: number; order_no: string; product: string; material: string; quantity: string
  department: string; actor_username: string; created_at: string; sources: string; note: string
}
export async function queryWarehouseStocks(page: number) {
  return (await service.get<{ data: WarehouseStock[]; total: number }>('/production-plans/warehouse/stocks', { params: { page, page_size: 50 } })).data
}
export async function queryWarehousePicks(page: number, pickId?: number) {
  return (await service.get<{ data: WarehousePick[]; total: number }>('/production-plans/warehouse/picks', { params: { page, page_size: 50, pick_id: pickId } })).data
}

export type WarehouseDispatchPlan = { id: number; order_no: string }
export type WarehouseDispatchTarget = { material_assignment_id: number; is_finished: boolean; source_units_per_item: number; source_department: string; target_order_id: number; warehouse_order_id: number; department: string; department_sequence: number; material: string; available_quantity: string }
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
    material_assignment_id: target.material_assignment_id,
    quantity: quantity * target.source_units_per_item, request_id: requestId, note,
  })).data
}

export async function queryDepartmentWarehouseStocks(page: number, departmentCode: string) {
  return (await service.get<{ data: WarehouseStock[]; total: number }>('/production-plans/warehouse/department-stocks', {
    params: { page, page_size: 50, department_code: departmentCode },
  })).data
}

export async function queryManualStockChoices(keyword = '', productId?: number) {
  return (await service.get<{ data: { id?: number; key?: string; label: string }[]; departments: { code: string; name: string }[]; checkpoints: { material_key: string; material_node_id: string; department_node_id: string; sequence: number; department_code: string }[]; source_version: number | null; source_version_value: string; finished_material_key: string }>('/production-plans/warehouse/manual-choices', { params: { keyword, product_id: productId } })).data
}
export async function recordManualStock(payload: { source_version: number; completed_material_node_id: string | null; completed_department_node_id: string | null; source_department_code: string; processing_status: string; finished_version: number | null; stock_location: StockLocation; product_id: number; material_key: string; quantity: number; note: string; request_id: string }) {
  return (await service.post<{ id: number }>('/production-plans/warehouse/manual-stock', payload)).data
}
