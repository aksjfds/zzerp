import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'
import type { WarehouseStock } from './warehouse'

export type SalesStock = { product_id: number; stock_location: 'finished'; factory_code: string; product_name: string; version_value: string; available_quantity: string }
export type SalesStockChoices = { data: SalesStock[]; remaining: Record<number, number> }
export type SalesDispatchLine = { product_id: number; quantity: number }
export type SalesDispatchRecord = {
  id: number; ticket_no: string; order_no: string; factory_code: string; product_name: string
  material_no: string; material_name: string; version_value: string; is_finished: boolean
  quantity: number; shipped_quantity: number; status: 'pending' | 'received' | 'cancelled'
  created_at: string; issued_at: string | null; note: string
}

export async function querySalesDispatchRecords(page: number) {
  return (await service.get<{ data: SalesDispatchRecord[]; total: number }>('/production-plans/sales/dispatches', { params: { page } })).data
}

export async function querySalesStocks(orderId: number, productIds: number[]) {
  const productLimit = 200
  const requests: Promise<SalesStockChoices>[] = []
  for (let offset = 0; offset < productIds.length; offset += productLimit) {
    requests.push(service.get<SalesStockChoices>(`/production-plans/sales/orders/${orderId}/stocks`, {
      params: { product_ids: productIds.slice(offset, offset + productLimit) }, paramsSerializer: { indexes: null },
    }).then(response => response.data))
  }
  const results = await Promise.all(requests)
  return { data: results.flatMap(result => result.data), remaining: Object.assign({}, ...results.map(result => result.remaining)) }
}
export async function createSalesDispatch(orderId: number, payload: { request_id: string; lines: SalesDispatchLine[]; note: string }) {
  return (await service.post<{ id: number }>(`/production-plans/sales/orders/${orderId}/dispatch`, payload)).data
}

export async function querySalesFinishedStocks(page: number, keyword = '', dates?: [string, string], tableQuery: TableQuery = {}) {
  return (await service.get<{ data: WarehouseStock[]; total: number }>('/production-plans/sales/stocks', {
    params: { ...tableQuery, page, keyword, date_from: dates?.[0], date_to: dates?.[1] },
  })).data
}
