import { service } from '@/api/request'

export type ProductionDepartment = { code: string; name: string; operation_codes: string[]; can_receive: boolean; requires_inspection: boolean; is_warehouse: boolean }
export type ProductionOperation = { code: string; name: string; department_code: string }

export type ProductionWorkshop = { code: string; name: string; kind: string }

export async function queryProductionWorkshops() {
  return (await service.get<{ data: ProductionWorkshop[] }>('/production-departments/workshops')).data.data
}

export async function queryProductionDepartments() {
  const response = await service.get<ProductionDepartment[]>('/production-departments')
  return response.data
}

export async function queryProcessNodes() {
  const response = await service.get<ProductionOperation[]>('/production-departments/process-nodes')
  return response.data
}
