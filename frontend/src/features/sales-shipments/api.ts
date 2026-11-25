import { service } from '@/api/request'

export type ShipmentStatus = 'pending' | 'shipped' | 'cancelled'
export type ShipmentOrder = { id: number; order_no: string }
type Product = { product_id: number; product: string; version: string }
export type ShipmentOrderItem = Product & { order_quantity: number; pending_quantity: number; shipped_quantity: number }
export type Shipment = {
  id: number; order_no: string; status: ShipmentStatus; note: string; created_at: string
  handled_at: string | null; requested_by: string; handled_by: string | null
  items: (Product & { quantity: number; lots: { lot_id: number; quantity: number }[] })[]
}
export type ShipmentPayload = {
  production_plan_id: number; note: string; request_id: string
  items: { product_id: number; quantity: number }[]
}

const endpoint = '/sales-shipments'

export async function queryShipmentOrders(keyword: string, signal: AbortSignal) {
  return (await service.get<{ data: ShipmentOrder[] }>(endpoint + '/orders', { params: { keyword }, signal })).data.data
}

export async function queryShipmentItems(planId: number, signal: AbortSignal) {
  return (await service.get<{ data: ShipmentOrderItem[] }>(`${endpoint}/orders/${planId}/items`, { signal })).data.data
}

export async function queryShipments(page: number, status: ShipmentStatus | undefined, signal: AbortSignal) {
  return (await service.get<{ data: Shipment[]; total: number }>(endpoint, { params: { page, status }, signal })).data
}

export async function createShipment(payload: ShipmentPayload) {
  await service.post(endpoint, payload)
}

export async function handleShipment(id: number, action: 'confirm' | 'cancel') {
  await service.post(`${endpoint}/${id}/${action}`)
}
