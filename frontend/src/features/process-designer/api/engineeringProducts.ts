import { service } from '@/api/request'
import type {
  AssemblyBomLabelUpdate,
  BomItem,
  CreateProductPayload,
  EngineeringProduct,
  ManagedProductVersion,
  ProcessFlow,
  ProductFields,
  ProductSummary,
  ProductVersionAction,
  ProductVersionChoice,
} from '../domain/types'

export async function queryProducts(page: number, pageSize: number) {
  const response = await service.get<{ data: ProductSummary[]; total: number }>('/products', {
    params: { page, page_size: pageSize, include_versions: true },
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

export async function queryManagedProductVersions(productId: number) {
  const response = await service.get<{ data: ManagedProductVersion[] }>(`/products/${productId}/versions/management`)
  return response.data.data
}

export async function createProductVersion(
  productId: number,
  expectedRevision: number,
  versionValue: string,
  sourceVersion: number,
  changeNote: string,
) {
  const response = await service.post<{ data: EngineeringProduct }>(
    `/products/${productId}/versions`,
    { expected_revision: expectedRevision, version_value: versionValue, source_version: sourceVersion, change_note: changeNote },
  )
  return response.data.data
}

export async function createProduct(payload: CreateProductPayload) {
  const response = await service.post<{ data: EngineeringProduct }>('/products', payload)
  return response.data.data
}

export async function changeProductVersionState(productId: number, version: number, expectedRevision: number, action: ProductVersionAction) {
  const response = await service.put<{ data: EngineeringProduct }>(`/products/${productId}/versions/${version}/state`, {
    expected_revision: expectedRevision, action,
  })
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
