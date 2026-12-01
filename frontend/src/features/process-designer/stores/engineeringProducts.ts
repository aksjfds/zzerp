import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { getApiErrorDetail } from '@/api/request'
import {
  createProduct as createProductApi,
  createProductVersion as createProductVersionApi,
  queryProduct,
  queryProducts,
  replaceProductBom,
  saveProductProcessFlowDraft,
  updateAssemblyBom,
  updateProductInfo,
  updateProductProcessFlow,
} from '../api/engineeringProducts'
import type {
  AssemblyBomLabelUpdate,
  BomItem,
  EngineeringProduct,
  ProcessFlow,
  ProductFields,
  ProductForm,
  ProductSummary,
} from '../domain/types'

export const useEngineeringProductsStore = defineStore('engineeringProducts', () => {
  const products = ref<ProductSummary[]>([])
  const productTotal = ref(0)
  const activeProduct = ref<EngineeringProduct | null>(null)
  const productsLoading = ref(false)
  const productLoading = ref(false)
  const loading = computed(() => productsLoading.value || productLoading.value)
  const productsError = ref('')
  let productsRequest = 0
  let productRequest = 0
  const saving = ref(false)

  async function loadProducts(page = 1, pageSize = 50, tableQuery: TableQuery = {}) {
    const request = ++productsRequest
    productsLoading.value = true
    productsError.value = ''
    try {
      const result = await queryProducts(page, pageSize, undefined, tableQuery)
      if (request !== productsRequest) return
      products.value = result.items
      productTotal.value = result.total
    } catch (error) {
      if (request !== productsRequest) return
      productsError.value = getApiErrorDetail(error)?.message || '产品列表加载失败'
    } finally {
      if (request === productsRequest) productsLoading.value = false
    }
  }

  async function loadProduct(productId: number, version?: number) {
    const request = ++productRequest
    productLoading.value = true
    try {
      const product = await queryProduct(productId, version)
      if (request === productRequest) activeProduct.value = product
      return product
    } finally {
      if (request === productRequest) productLoading.value = false
    }
  }

  async function createProduct(form: ProductForm) {
    return withSaving(async () => {
      const product = await createProductApi({
        version_value: form.version_value.trim(),
        customer_id: form.customer_id,
        customer_name: form.customer_name,
        product_name: form.product_name,
        factory_code: form.factory_code,
        customer_code: form.customer_code,
        bom_items: form.bom_items,
      })
      commitActive(product)
      return product
    })
  }

  async function saveProductInfo(productId: number, revision: number, version: number, fields: ProductFields) {
    return withSaving(async () => {
      const product = await updateProductInfo(productId, revision, version, fields)
      commitActive(product)
      return product
    })
  }

  async function saveProductBom(
    productId: number,
    revision: number,
    productVersion: number,
    bomItems: BomItem[],
  ) {
    return withSaving(async () => {
      const product = await replaceProductBom(productId, revision, productVersion, bomItems)
      commitActive(product)
      return product
    })
  }

  async function saveProcessFlow(
    productId: number,
    revision: number,
    productVersion: number,
    flow: ProcessFlow,
  ) {
    return withSaving(async () => {
      const product = await updateProductProcessFlow(
        productId,
        revision,
        productVersion,
        flow,
      )
      commitActive(product)
      return product
    })
  }

  async function saveAssemblyBom(productId: number, revision: number, version: number, items: AssemblyBomLabelUpdate[]) {
    return withSaving(async () => {
      const product = await updateAssemblyBom(productId, revision, version, items)
      commitActive(product)
      return product
    })
  }

  async function saveProcessFlowDraft(
    productId: number,
    revision: number,
    productVersion: number,
    flow: ProcessFlow,
  ) {
    return withSaving(async () => {
      const product = await saveProductProcessFlowDraft(
        productId,
        revision,
        productVersion,
        flow,
      )
      commitActive(product)
      return product
    })
  }

  async function createVersion(
    productId: number,
    expectedRevision: number,
    versionValue: string,
    version?: number,
  ) {
    return withSaving(async () => {
      const product = await createProductVersionApi(
        productId,
        expectedRevision,
        versionValue,
        version,
      )
      commitActive(product)
      return product
    })
  }

  function commitActive(product: EngineeringProduct) {
    activeProduct.value = product
    const summary: ProductSummary = {
      id: product.id,
      version: product.version,
      version_value: product.version_value,
      revision: product.revision,
      customer_id: product.customer_id,
      customer_name: product.customer_name,
      product_name: product.product_name,
      factory_code: product.factory_code,
      customer_code: product.customer_code,
      bom_count: product.bom_items.length,
      design_ready: product.design_ready,
      design_ready_reason: product.design_ready_reason,
      created_at: product.created_at,
      updated_at: product.updated_at,
    }
    products.value = [summary, ...products.value.filter(item => item.id !== product.id)]
  }

  async function withSaving<T>(action: () => Promise<T>) {
    saving.value = true
    try {
      return await action()
    } finally {
      saving.value = false
    }
  }

  return {
    activeProduct,
    createProduct,
    createVersion,
    loadProduct,
    loadProducts,
    loading,
    productsError,
    products,
    productTotal,
    saveAssemblyBom,
    saveProcessFlow,
    saveProcessFlowDraft,
    saveProductBom,
    saveProductInfo,
    saving,
  }
})
