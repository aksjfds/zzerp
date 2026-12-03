import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { getApiErrorDetail } from '@/api/request'
import { productVersionKey } from '../domain/types'
import {
  changeProductVersionState,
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
  ProductVersionAction,
} from '../domain/types'

export const useEngineeringProductsStore = defineStore('engineeringProducts', () => {
  const products = ref<ProductSummary[]>([])
  const activeProduct = ref<EngineeringProduct | null>(null)
  const productsLoading = ref(false)
  const productLoading = ref(false)
  const loading = computed(() => productsLoading.value || productLoading.value)
  const productsError = ref('')
  let productsRequest = 0
  let productRequest = 0
  const saving = ref(false)

  async function loadProducts() {
    const request = ++productsRequest
    productsLoading.value = true
    productsError.value = ''
    try {
      const batchSize = 200
      const first = await queryProducts(1, batchSize)
      if (request !== productsRequest) return
      const items = new Map(first.items.map(item => [productVersionKey(item), item]))
      const pageCount = Math.ceil(first.total / batchSize)
      for (let page = 2; page <= pageCount; page += 1) {
        const batch = await queryProducts(page, batchSize)
        if (request !== productsRequest) return
        for (const item of batch.items) items.set(productVersionKey(item), item)
      }
      products.value = [...items.values()]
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
    sourceVersion: number,
    changeNote: string,
  ) {
    return withSaving(async () => {
      const product = await createProductVersionApi(
        productId,
        expectedRevision,
        versionValue,
        sourceVersion,
        changeNote,
      )
      commitActive(product)
      return product
    })
  }

  async function changeVersionState(productId: number, version: number, revision: number, action: ProductVersionAction) {
    return withSaving(async () => {
      const product = await changeProductVersionState(productId, version, revision, action)
      commitActive(product)
      return product
    })
  }

  function commitActive(product: EngineeringProduct) {
    activeProduct.value = product
    const shared = {
      revision: product.revision,
      customer_id: product.customer_id,
      customer_name: product.customer_name,
      product_name: product.product_name,
      factory_code: product.factory_code,
      customer_code: product.customer_code,
      updated_at: product.updated_at,
    }
    const summary: ProductSummary = {
      ...shared,
      id: product.id,
      version: product.version,
      version_value: product.version_value,
      version_status: product.version_status,
      bom_count: product.bom_items.length,
      design_ready: product.design_ready,
      design_ready_reason: product.design_ready_reason,
      created_at: product.created_at,
    }
    const otherVersions = products.value.filter(item => productVersionKey(item) !== productVersionKey(summary))
    products.value = [summary, ...otherVersions.map(item => item.id === product.id ? { ...item, ...shared } : item)]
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
    changeVersionState,
    createProduct,
    createVersion,
    loadProduct,
    loadProducts,
    loading,
    productsError,
    products,
    saveAssemblyBom,
    saveProcessFlow,
    saveProcessFlowDraft,
    saveProductBom,
    saveProductInfo,
    saving,
  }
})
