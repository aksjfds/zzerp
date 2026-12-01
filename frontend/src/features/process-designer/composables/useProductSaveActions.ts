import { ref, type ComputedRef, type Ref } from 'vue'
import type { Router } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import type { ApiErrorDetail } from '@/api/types'
import type { useEngineeringProductsStore } from '../stores/engineeringProducts'
import {
  type AssemblyBomLabelUpdate,
  type BomItem,
  type EngineeringProduct,
  type ProcessFlow,
  type ProductEditSection,
  type ProductFields,
  type ProductForm,
} from '../domain/types'

export type FlowEditorApi = {
  focusElement: (elementId?: string) => void
  getGraphData: () => ProcessFlow
  reload: (flow: ProcessFlow) => void
}

type EditorFormApi = {
  applyProduct: (product: EngineeringProduct) => void
  assemblyUpdates: ComputedRef<AssemblyBomLabelUpdate[]>
  bomSnapshot: Ref<string>
  flowSnapshot: Ref<string>
  form: ProductForm
  markSaved: (sections: ProductEditSection[]) => void
  normalizedBom: () => BomItem[]
  normalizedFields: () => ProductFields
  validateBom: () => string | null
}

type Options = EditorFormApi & {
  editorReady: Ref<boolean>
  flowEditor: Ref<FlowEditorApi | undefined>
  productId: Ref<number | null>
  router: Router
  store: ReturnType<typeof useEngineeringProductsStore>
  validateBase: () => Promise<boolean>
}

export function useProductSaveActions(options: Options) {
  const {
    applyProduct, assemblyUpdates, bomSnapshot, editorReady, flowEditor, flowSnapshot, form,
    markSaved, normalizedBom, normalizedFields, productId, router, store,
    validateBase, validateBom,
  } = options
  const flowSaveError = ref<ApiErrorDetail | null>(null)

  async function createProduct() {
    if (!await validateBase()) return
    const bomError = validateBom()
    if (bomError) return ElMessage.error(bomError)
    try {
      Object.assign(form, normalizedFields(), { bom_items: normalizedBom() })
      const product = await store.createProduct(form)
      applyProduct(product)
      editorReady.value = true
      markSaved(['base', 'bom', 'assembly', 'flow'])
      ElMessage.success('产品已创建')
      await router.replace({ path: `/products/${product.id}`, query: { mode: 'view' } })
    } catch (error) {
      showSaveError(error, '产品创建失败')
    }
  }

  async function saveBom(): Promise<boolean> {
    if (!productId.value || form.revision === null || form.version === null) return false
    const bomError = validateBom()
    if (bomError) {
      ElMessage.error(bomError)
      return false
    }
    try {
      const localFlow = flowSnapshot.value !== JSON.stringify(form.process_flow)
        ? flowEditor.value?.getGraphData() ?? form.process_flow
        : undefined
      const product = await store.saveProductBom(
        productId.value,
        form.revision,
        form.version,
        normalizedBom(),
      )
      form.version = product.version
      form.revision = product.revision
      form.bom_items = product.bom_items.map((item) => ({ ...item }))
      form.assembly_bom_items = product.assembly_bom_items
      markSaved(['assembly'])
      form.process_flow = localFlow ?? product.process_flow
      flowEditor.value?.reload(form.process_flow)
      bomSnapshot.value = JSON.stringify(form.bom_items)
      flowSnapshot.value = JSON.stringify(product.process_flow)
      ElMessage.success('BOM 已保存')
      return true
    } catch (error) {
      showSaveError(error, 'BOM 保存失败')
      return false
    }
  }

  async function saveAssemblyBom(): Promise<boolean> {
    if (!productId.value || form.revision === null || form.version === null || !assemblyUpdates.value.length) return false
    if (assemblyUpdates.value.some(item => item.assembly_no === '' || item.assembly_name === '')) {
      ElMessage.error('厂编和装配体名称不能为空')
      return false
    }
    try {
      const product = await store.saveAssemblyBom(productId.value, form.revision, form.version, assemblyUpdates.value)
      form.revision = product.revision
      form.assembly_bom_items = product.assembly_bom_items
      markSaved(['assembly'])
      ElMessage.success('装配体BOM已保存')
      return true
    } catch (error) {
      showSaveError(error, '装配体BOM保存失败')
      return false
    }
  }

  async function saveProductInfo(): Promise<boolean> {
    if (!productId.value || form.revision === null || form.version === null || !await validateBase()) return false
    try {
      const fields = normalizedFields()
      const product = await store.saveProductInfo(
        productId.value,
        form.revision,
        form.version,
        fields,
      )
      Object.assign(form, fields, {
        customer_id: product.customer_id,
        customer_name: product.customer_name,
        product_name: product.product_name,
        factory_code: product.factory_code,
        customer_code: product.customer_code,
        revision: product.revision,
        assembly_bom_items: product.assembly_bom_items,
      })
      markSaved(['base', 'assembly'])
      ElMessage.success('产品基础信息已保存')
      return true
    } catch (error) {
      showSaveError(error, '产品基础信息保存失败')
      return false
    }
  }

  async function saveFlow(): Promise<boolean> {
    if (!productId.value || form.revision === null || form.version === null || !flowEditor.value) return false
    flowSaveError.value = null
    form.process_flow = flowEditor.value.getGraphData()
    try {
      const product = await store.saveProcessFlow(
        productId.value,
        form.revision,
        form.version,
        form.process_flow,
      )
      form.version = product.version
      form.revision = product.revision
      form.assembly_bom_items = product.assembly_bom_items
      form.process_flow = product.process_flow
      form.process_flow_is_draft = product.process_flow_is_draft
      flowEditor.value.reload(product.process_flow)
      markSaved(['flow', 'assembly'])
      ElMessage.success('工序流程已保存')
      return true
    } catch (error) {
      showSaveError(error, '流程保存失败', true)
      return false
    }
  }

  async function saveFlowDraft(): Promise<boolean> {
    if (!productId.value || form.revision === null || form.version === null || !flowEditor.value) return false
    flowSaveError.value = null
    form.process_flow = flowEditor.value.getGraphData()
    try {
      const product = await store.saveProcessFlowDraft(
        productId.value,
        form.revision,
        form.version,
        form.process_flow,
      )
      form.version = product.version
      form.revision = product.revision
      form.process_flow = product.process_flow
      form.process_flow_is_draft = product.process_flow_is_draft
      flowEditor.value.reload(product.process_flow)
      markSaved(['flow'])
      ElMessage.success('流程草稿已保存')
      return true
    } catch (error) {
      showSaveError(error, '流程暂存失败', true)
      return false
    }
  }

  function showSaveError(error: unknown, fallback: string, isFlowError = false) {
    const detail = getApiErrorDetail(error)
    if (isFlowError) {
      flowSaveError.value = detail || {
        code: 'flow_save_failed',
        message: fallback,
      }
    }
    flowEditor.value?.focusElement(detail?.element_id)
    ElMessage.error(
      detail?.code === 'product_version_conflict'
        ? '资料已被其他用户更新，请返回列表后重新打开'
        : detail?.message || fallback,
    )
  }

  function clearFlowSaveError() {
    flowSaveError.value = null
  }

  return {
    clearFlowSaveError,
    createProduct,
    flowSaveError,
    saveAssemblyBom,
    saveBom,
    saveFlow,
    saveFlowDraft,
    saveProductInfo,
  }
}
