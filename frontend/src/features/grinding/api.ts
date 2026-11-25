import { service } from '@/api/request'
export type CatalogKind = 'workers' | 'processes'
export type GrindingRecord = { id: number; name: string; enabled: boolean }
export async function queryGrindingRecords(kind: CatalogKind, page = 1, keyword = '', enabledOnly = false) {
  return (await service.get<{ data: GrindingRecord[]; total: number }>(`/grinding/${kind}`, { params: { page, page_size: enabledOnly ? 100 : 20, keyword, enabled_only: enabledOnly } })).data
}
export async function saveGrindingRecord(kind: CatalogKind, input: { name: string; enabled: boolean }, id?: number) {
  return id === undefined ? (await service.post<GrindingRecord>(`/grinding/${kind}`, input)).data
    : (await service.put<GrindingRecord>(`/grinding/${kind}/${id}`, input)).data
}
