import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { service } from '@/api/request'
import type {
  AssemblyBomLabelUpdate,
  BomItem,
  CreateProductPayload,
  EngineeringProduct,
  ProcessFlow,
  ProductFields,
  ProductSummary,
  ProductVersionChoice,
} from '../domain/types'

export async function queryProducts(page = 1, pageSize = 50, keyword?: string, tableQuery: TableQuery = {}) {
  const response = await service.get<{ data: ProductSummary[]; total: number }>('/products', {
    params: { page, page_size: pageSize, keyword: keyword || undefined, ...tableQuery },
  })
  return { items: response.data.data, total: response.data.total }
}

export async function queryProduct(productId: number, version?: number) {
  const response = await service.get<{ data: EngineeringProduct }>(`/products/${productId}`, {
    params: version ? { version } : undefined,
  })
  return response.data.data
}

export async function queryProductVersions(productId: number) {
  const response = await service.get<{ data: ProductVersionChoice[] }>(`/products/${productId}/versions`)
  return response.data.data
}

export async function createProductVersion(
  productId: number,
  expectedRevision: number,
  versionValue: string,
  version?: number,
) {
  const response = await service.post<{ data: EngineeringProduct }>(
    `/products/${productId}/versions`,
    undefined,
    { params: { expected_revision: expectedRevision, version_value: versionValue, version: version } },
  )
  return response.data.data
}

export async function createProduct(payload: CreateProductPayload) {
  const response = await service.post<{ data: EngineeringProduct }>('/products', payload)
  return response.data.data
}

export async function updateProductInfo(
  productId: number,
  expectedRevision: number,
  productVersion: number,
  payload: ProductFields,
) {
  const response = await service.put<{ data: EngineeringProduct }>(
    `/products/${productId}`,
    { ...payload, expected_revision: expectedRevision, product_version: productVersion },
  )
  return response.data.data
}

export async function replaceProductBom(
  productId: number,
  expectedRevision: number,
  productVersion: number,
  bomItems: BomItem[],
) {
  const response = await service.put<{ data: EngineeringProduct }>(
    `/products/${productId}/bom`,
    { expected_revision: expectedRevision, product_version: productVersion, bom_items: bomItems },
  )
  return response.data.data
}

export async function updateProductProcessFlow(
  productId: number,
  expectedRevision: number,
  productVersion: number,
  processFlow: ProcessFlow,
) {
  const response = await service.put<{ data: EngineeringProduct }>(
    `/products/${productId}/process-flow`,
    { expected_revision: expectedRevision, product_version: productVersion, process_flow: processFlow },
  )
  return response.data.data
}

export async function updateAssemblyBom(productId: number, expectedRevision: number, productVersion: number, items: AssemblyBomLabelUpdate[]) {
  const response = await service.put<{ data: EngineeringProduct }>(`/products/${productId}/assembly-bom`, {
    expected_revision: expectedRevision, product_version: productVersion, items,
  })
  return response.data.data
}

export async function saveProductProcessFlowDraft(
  productId: number,
  expectedRevision: number,
  productVersion: number,
  processFlow: ProcessFlow,
) {
  const response = await service.put<{ data: EngineeringProduct }>(
    `/products/${productId}/process-flow/draft`,
    { expected_revision: expectedRevision, product_version: productVersion, process_flow: processFlow },
  )
  return response.data.data
}
