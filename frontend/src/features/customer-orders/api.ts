import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'
export type OrderProduct = { product_id: number; order_quantity: number; product_name: string; factory_code: string; customer_code: string; customer_id: number; version: number; version_value: string }
export type CustomerOrder = { id: number; is_closed: boolean; closed_at: string | null; revision: number; customer_id: number; customer_name: string; order_no: string; order_date: string; delivery_date: string; note: string; created_at: string; items: OrderProduct[] }
export type OrderInput = { customer_id: number; order_no: string; order_date: string; delivery_date: string; note: string; items: { product_id: number; order_quantity: number; version: number | null }[] }
export type OrderFilters = TableQuery & { is_closed?: boolean; order_id?: number; product_keyword?: string; order_date_from?: string; order_date_to?: string; delivery_date_from?: string; delivery_date_to?: string }
export async function queryOrders(page = 1, keyword = '', signal?: AbortSignal, filters: OrderFilters = {}) {
  return (await service.get<{ data: CustomerOrder[]; total: number }>('/customer-orders', { params: { ...filters, page, keyword }, signal })).data
}
export async function getOrder(id: number) { return (await service.get<{ data: CustomerOrder }>(`/customer-orders/${id}`)).data.data }
export async function createOrder(input: OrderInput) { return (await service.post('/customer-orders', input)).data }

export type ProductChoice = { id: number; factory_code: string; product_name: string }
export async function queryOrderProducts(customerId: number, keyword: string, signal?: AbortSignal) {
  return (await service.get<{ data: ProductChoice[] }>('/products', { params: { customer_id: customerId, keyword, page_size: 200 }, signal })).data.data
}

export async function closeOrder(order: CustomerOrder) {
  return (await service.post<{ data: CustomerOrder }>(`/customer-orders/${order.id}/close`, { expected_revision: order.revision })).data.data
}
