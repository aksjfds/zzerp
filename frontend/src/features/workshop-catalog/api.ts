import { service } from '@/api/request'
export type CatalogKind = 'workers' | 'processes'
export type WorkshopRecord = { id: number; name: string; enabled: boolean; workshop_code: string; workshop_name: string }
export async function queryWorkshopRecords(kind: CatalogKind, page = 1, keyword = '', enabledOnly = false, workshopCode?: string, selection?: { targetCode: string; recordId?: number }) {
  return (await service.get<{ data: WorkshopRecord[]; total: number }>(`/workshop-catalog/${kind}`, { params: { page, page_size: enabledOnly ? 100 : 20, keyword, enabled_only: enabledOnly, workshop_code: workshopCode, execution_target: selection?.targetCode, record_id: selection?.recordId } })).data
}
export async function saveWorkshopRecord(kind: CatalogKind, input: Pick<WorkshopRecord, 'name' | 'enabled' | 'workshop_code'>, id?: number) {
  return id === undefined ? (await service.post<WorkshopRecord>(`/workshop-catalog/${kind}`, input)).data
    : (await service.put<WorkshopRecord>(`/workshop-catalog/${kind}/${id}`, input)).data
}
