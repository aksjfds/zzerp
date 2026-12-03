import type { TableQuery } from '@/shared/table/useTableTimeSort'
import axios from 'axios'
import { service } from '@/api/request'

export type DepartmentReportType = 'issues' | 'grinding_workers' | 'qc_workers' | 'outsource'
export type DepartmentReportFilters = {
  table_filters?: TableQuery
  report_type: DepartmentReportType; date_from?: string; date_to?: string; plan_nos: string[]
  product: string; worker: string; process: string; vendor: string
}
export type DepartmentReportPage = {
  title: string; department: string; date_label: string; note: string; total: number | null; has_more: boolean
  columns: { key: string; label: string; numeric: boolean }[]
  data: Record<string, string | null>[]
}

export async function queryDepartmentReport(code: string, filters: DepartmentReportFilters, page: number, signal: AbortSignal) {
  return (await service.post<DepartmentReportPage>(`/departments/${encodeURIComponent(code)}/reports/query`, {
    ...filters, page, page_size: 50, include_total: false,
  }, { signal })).data
}

export async function exportDepartmentReport(code: string, filters: DepartmentReportFilters, signal: AbortSignal) {
  try {
    const response = await service.post<Blob>(`/departments/${encodeURIComponent(code)}/reports.xlsx`, filters, {
      responseType: 'blob', signal, timeout: 120000,
    })
    if (!response.data.size || !String(response.headers['content-type']).includes('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')) {
      throw new Error('未收到有效报表，请重试')
    }
    return response.data
  } catch (cause) {
    if (axios.isAxiosError(cause) && cause.response?.data instanceof Blob) {
      try {
        const data = JSON.parse(await cause.response.data.text())
        throw new Error(typeof data.detail === 'string' ? data.detail : data.detail?.message || '报表导出失败')
      } catch (error) {
        if (error instanceof SyntaxError) throw new Error('报表导出失败，请重试')
        throw error
      }
    }
    throw cause
  }
}
