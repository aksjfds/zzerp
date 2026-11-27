import { service } from '@/api/request'
import type { WarehouseStock } from './warehouse'

export type SalesStock = { id: number; product_id: number; version_value: string; available_quantity: number; arrival_date: string }
export type SalesStockChoices = { data: SalesStock[]; remaining: Record<number, number> }
export type SalesDispatchLine = { product_id: number; lot_id: number; quantity: number }

export async function querySalesStocks(orderId: number, productIds: number[]) {
  return (await service.get<SalesStockChoices>(`/production-plans/sales/orders/${orderId}/stocks`, {
    params: { product_ids: productIds }, paramsSerializer: { indexes: null },
  })).data
}
export async function createSalesDispatch(orderId: number, payload: { request_id: string; lines: SalesDispatchLine[]; note: string }) {
  return (await service.post<{ ids: number[] }>(`/production-plans/sales/orders/${orderId}/dispatch`, payload)).data
}

export async function querySalesFinishedStocks(page: number, keyword = '', dates?: [string, string]) {
  return (await service.get<{ data: WarehouseStock[]; total: number }>('/production-plans/sales/stocks', {
    params: { page, keyword, date_from: dates?.[0], date_to: dates?.[1] },
  })).data
}
