import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'
import type { OutsourceProcess } from '@/shared/outsourcing/processes'

export type OutsourceReturn = { id: number; quantity: string; actor_username: string; created_at: string; note: string }
export type OutsourceDispatch = OutsourceReturn & {
  process: OutsourceProcess; vendor: string; returned_quantity: string; returns: OutsourceReturn[]
}
export type OutsourceReceipt = {
  version_value: string
  id: number; plan_no: string; product: string; material: string; plan_status: string
  quantity: string; dispatched_quantity: string; created_at: string; dispatches: OutsourceDispatch[]
  required_process: OutsourceProcess | null
}
export type OutsourceInput = { quantity: number; note: string; request_id: string }
export type OutsourceDispatchInput = OutsourceInput & { receipt_id: number; process: OutsourceProcess; vendor: string }

export async function queryOutsourceReceipts(page: number, receiptId?: number, tableQuery: TableQuery = {}) {
  return (await service.get<{ data: OutsourceReceipt[]; total: number }>('/production-plans/outsourcing/receipts', { params: { page, receipt_id: receiptId, ...tableQuery } })).data
}
export async function dispatchOutsource(input: OutsourceDispatchInput) {
  return (await service.post<{ id: number }>('/production-plans/outsourcing/dispatches', input)).data
}
export async function returnOutsource(id: number, input: OutsourceInput) {
  return (await service.post<{ id: number }>(`/production-plans/outsourcing/dispatches/${id}/returns`, input)).data
}

export type OriginalVendor = { process: OutsourceProcess; vendor: string }
export type OutsourceRework = {
  version_value: string
  ticket_id: number; quantity: string; dispatched_quantity: string; returned_quantity: string
  vendors: OriginalVendor[]; product: string; material: string; plan_no: string; plan_status: string
  dispatches: OutsourceDispatch[]
}
export async function queryOutsourceRework(ticketId: number) {
  return (await service.get<OutsourceRework>(`/production-plans/outsourcing/rework/${ticketId}`)).data
}
export async function dispatchOutsourceRework(ticketId: number, input: OutsourceInput & OriginalVendor) {
  return (await service.post<{ id: number }>(`/production-plans/outsourcing/rework/${ticketId}/dispatches`, input)).data
}
