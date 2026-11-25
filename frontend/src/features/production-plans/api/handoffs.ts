import { service } from '@/api/request'
import type { DepartmentMovementInput, HandoffTicket } from './plans'

export async function createHandoff(orderId: number, payload: DepartmentMovementInput) {
  return (await service.post<{ data: { id: number; ticket_no: string } }>(
    `/production-plans/department-work-orders/${orderId}/handoffs`, payload)).data.data
}
export type HandoffFeedEntry = HandoffTicket & {
  direction: 'incoming' | 'outgoing'; receipt_applicable: boolean
  receipt_quantity: number | null; difference_quantity: number | null
  issued_actor: string; issued_at: string | null; issue_note: string
  receipt_actor: string | null; receipt_at: string | null; receipt_note: string | null
}
export async function queryHandoffFeed(page: number, history: boolean, departmentCode?: string) {
  return (await service.get<{ data: HandoffFeedEntry[]; total: number }>('/production-plans/handoff-feed', {
    params: { page, history, department_code: departmentCode },
  })).data
}
export async function actOnHandoff(row: HandoffTicket, action: 'confirm' | 'cancel') {
  await service.post(`/production-plans/handoffs/${row.id}/${action}`, { expected_revision: row.revision })
}
