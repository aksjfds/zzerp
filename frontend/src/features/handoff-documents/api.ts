import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'

export type SalesHandoffLine = {
  product_id: number; factory_code: string; product_name: string; version_value: string
  quantity: number; status: 'pending' | 'received' | 'cancelled'
}
export type TraceDocument = {
  id: number; ticket_no: string; status: string; kind: string; version_value?: string
  order_no?: string; plan_no: string; factory_code: string; product_name: string; material_no: string; material_name: string
  source_department: string; target_department: string; quantity: number; receipt_quantity: number | null
  issued_actor: string; issued_at: string | null; receipt_actor: string | null; receipt_at: string | null
  issue_note: string; receipt_note: string | null
  created_at: string; note: string; sales_lines?: SalesHandoffLine[]
}
export async function queryShippedQuantities(ids: number[]) {
  if (!ids.length) return []
  return (await service.get<{ data: { order_id: number; product_id: number; quantity: number }[] }>('/production-plans/sales/summary', {
    params: { order_ids: ids }, paramsSerializer: { indexes: null },
  })).data.data
}
export async function querySalesDocuments(order: number, product: number, page: number, tableQuery: TableQuery = {}) {
  return (await service.get<{ data: TraceDocument[]; total: number }>(`/production-plans/sales/orders/${order}/products/${product}/documents`, { params: { ...tableQuery, page } })).data
}
export async function queryTrace(number: string) {
  return (await service.get<{ data: TraceDocument }>('/production-plans/handoffs/trace', { params: { number } })).data.data
}
