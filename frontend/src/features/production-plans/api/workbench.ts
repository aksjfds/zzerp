import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'
import type { WarehouseStock, WarehouseDispatchTarget } from './warehouse'
type StockGroup = Pick<WarehouseStock, 'stock_location' | 'product' | 'material' | 'version_value' | 'source_department' | 'processing_status'>
export type PlanStock = StockGroup & { key: string; available_quantity: string; reserved_quantity: string; targets: WarehouseDispatchTarget[] }
export type MaterialRequest = StockGroup & { id: number; revision: number; status: 'pending' | 'ticketed' | 'rejected' | 'cancelled'; plan_no: string; department: string; quantity: string; note: string; handling_note: string; created_at: string; handled_at: string | null; handoff_id: number | null; ticket_no: string | null; ticket_status: string | null }
export type DepartmentTodo = { version_value: string; material_no: string; id: string; plan_no: string; product: string; material: string; quantity: string; note: string; ticket_no: string | null; created_at: string; tab: string } & (
  { kind: 'sales'; handoff_id: number; revision: number } | { kind: 'frozen' }
)
export async function queryStockPlans() { return (await service.get<{ data: { id: number; plan_no: string }[] }>('/production-plans/workbench/stock-plans')).data.data }
export async function queryPlanStocks(planId: number, page: number, keyword: string, dates: [string, string] | null, tableQuery: TableQuery = {}) { return (await service.get<{ data: PlanStock[]; total: number }>('/production-plans/workbench/stocks', { params: { plan_id: planId, ...tableQuery, page, keyword, date_from: dates?.[0], date_to: dates?.[1] } })).data }
export async function createMaterialRequest(payload: { work_order_id: number; warehouse_order_id: number; group_key: string; quantity: number; note: string; request_id: string }) { return (await service.post<{ id: number }>('/production-plans/workbench/material-requests', payload)).data }
export async function queryMaterialRequests(page: number, tableQuery: TableQuery = {}) { return (await service.get<{ data: MaterialRequest[]; total: number }>('/production-plans/workbench/material-requests', { params: { ...tableQuery, page } })).data }
export async function actMaterialRequest(row: MaterialRequest, action: 'ticket' | 'reject' | 'cancel', note = '') { return (await service.post(`/production-plans/workbench/material-requests/${row.id}/actions`, { action, expected_revision: row.revision, note })).data }
export async function queryDepartmentTodos(page: number, tableQuery: TableQuery = {}) { return (await service.get<{ data: DepartmentTodo[]; total: number }>('/production-plans/workbench/todos', { params: { ...tableQuery, page } })).data }
