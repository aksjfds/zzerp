import axios from 'axios'
import { service } from '@/api/request'

type ProductionReportContext = {
  report_type: 'summary' | 'department'
  department_code?: string
  delivery_from?: string
  delivery_to?: string
}

export type ProductionReportFilters = ProductionReportContext & { plan_nos: string[]; product?: string }
export type ReportPlanSearch = ProductionReportContext & { plan_no?: string }

export async function exportProductionReport(filters: ProductionReportFilters, signal: AbortSignal) {
  try {
    const response = await service.post<Blob>('/production-plans/reports/production.xlsx', filters, {
      responseType: 'blob', signal, timeout: 120000,
    })
    const contentType = response.headers['content-type']
    if (!response.data.size || typeof contentType !== 'string' || !contentType.includes('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')) {
      throw new Error('服务器未返回有效的XLSX报表')
    }
    return response.data
  } catch (cause) {
    if (axios.isAxiosError(cause) && cause.response?.data instanceof Blob) {
      const text = await cause.response.data.text()
      try { cause.response.data = JSON.parse(text) }
      catch { throw new Error('导出请求失败，服务器返回了无法识别的错误，请稍后重试') }
    }
    throw cause
  }
}


export type ReportPlanChoice = { value: string }
export async function queryReportPlanChoices(filters: ReportPlanSearch, signal: AbortSignal) {
  return (await service.get<{ data: ReportPlanChoice[] }>('/production-plans/reports/plan-choices', {
    params: filters, signal,
  })).data.data
}
