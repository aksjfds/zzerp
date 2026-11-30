import { service } from '@/api/request'
import type { DepartmentWorkOrder } from './plans'
import type { WarehouseDispatchTarget } from './warehouse'

export type PurchaseRecord = {
  id: number; quantity: string; note: string; actor_username: string; created_at: string
  vendor: string; purchase_no: string
  received_quantity: string; remaining_quantity: string
}
export type PurchaseWorkOrder = DepartmentWorkOrder & { purchases: PurchaseRecord[] }
export type PurchaseInput = { quantity: number; note: string; request_id: string; vendor: string; purchase_no: string }
export type PurchaseReceiptInput = Pick<PurchaseInput, 'quantity' | 'note' | 'request_id'>
export async function queryPurchaseWorkOrders(page: number) {
  return (await service.get<{ data: PurchaseWorkOrder[]; total: number }>('/production-plans/purchasing/work-orders', { params: { page } })).data
}
export async function createPurchase(orderId: number, input: PurchaseInput) {
  await service.post(`/production-plans/purchasing/work-orders/${orderId}`, input)
}
export async function receivePurchase(purchaseId: number, input: PurchaseReceiptInput) {
  await service.post(`/production-plans/purchasing/${purchaseId}/receipts`, input)
}

export async function queryPurchaseDispatchTargets(orderId: number) {
  return (await service.get<{ data: WarehouseDispatchTarget[] }>(`/production-plans/purchasing/work-orders/${orderId}/dispatch-targets`)).data.data
}

export async function dispatchPurchase(orderId: number, target: WarehouseDispatchTarget, input: PurchaseReceiptInput) {
  return (await service.post<{ ticket_count: number }>(`/production-plans/purchasing/work-orders/${orderId}/dispatch`, {
    ...input, target_work_order_id: target.target_order_id, warehouse_order_id: target.warehouse_order_id,
  })).data
}
