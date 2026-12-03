import { computed, reactive, ref } from 'vue'
import { splitPartNumber } from '../domain/bomNumbers'
import {
  EMPTY_FLOW,
  type AssemblyBomLabelUpdate,
  type BomItem,
  type EngineeringProduct,
  type ProductFields,
  type ProductEditSection,
  type ProductForm,
} from '../domain/types'

function emptyProductForm(): ProductForm {
  return {
    version: null,
    version_value: 'V1',
    revision: null,
    customer_id: null,
    customer_name: '',
    product_name: '',
    factory_code: '',
    customer_code: '',
    bom_items: [{ part_name: '', part_no: '', pcs: 1, remark: '' }],
    assembly_bom_items: [],
    process_flow: EMPTY_FLOW(),
    process_flow_is_draft: false,
  }
}

export function useProductEditorForm() {
  const form = reactive<ProductForm>(emptyProductForm())
  const baseSnapshot = ref('')
  const bomSnapshot = ref('')
  const flowSnapshot = ref('')
  const assemblySnapshot = ref(new Map<string, { assembly_no: string; assembly_name: string }>())
  const serializeBase = () => JSON.stringify({
    version_value: form.version_value,
    customer_id: form.customer_id,
    customer_name: form.customer_name,
    product_name: form.product_name,
    factory_code: form.factory_code,
    customer_code: form.customer_code,
  })
  const baseDirty = computed(() => baseSnapshot.value !== serializeBase())
  const bomDirty = computed(() => bomSnapshot.value !== JSON.stringify(form.bom_items))
  const flowDirty = computed(() => flowSnapshot.value !== JSON.stringify(form.process_flow))
  const assemblyUpdates = computed(() => form.assembly_bom_items.flatMap(item => {
    const saved = assemblySnapshot.value.get(item.node_id)
    const update: AssemblyBomLabelUpdate = { node_id: item.node_id }
    const assemblyNo = item.assembly_no.trim()
    const assemblyName = item.assembly_name.trim()
    if (assemblyNo !== saved?.assembly_no) update.assembly_no = assemblyNo
    if (assemblyName !== saved?.assembly_name) update.assembly_name = assemblyName
    return update.assembly_no !== undefined || update.assembly_name !== undefined ? [update] : []
  }))
  const versionDirty = computed(() => bomDirty.value || flowDirty.value || assemblyUpdates.value.length > 0)
  const allDirty = computed(() => baseDirty.value || versionDirty.value)

  function markSaved(sections: ProductEditSection[]) {
    if (sections.includes('base')) baseSnapshot.value = serializeBase()
    if (sections.includes('bom')) bomSnapshot.value = JSON.stringify(form.bom_items)
    if (sections.includes('flow')) flowSnapshot.value = JSON.stringify(form.process_flow)
    if (sections.includes('assembly')) {
      assemblySnapshot.value = new Map(form.assembly_bom_items.map(({ node_id, assembly_no, assembly_name }) => [node_id, { assembly_no, assembly_name }]))
    }
  }

  function normalizedFields(): ProductFields {
    return {
      customer_id: form.customer_id,
      customer_name: form.customer_name.trim(),
      product_name: form.product_name.trim(),
      factory_code: form.factory_code.trim(),
      customer_code: form.customer_code.trim(),
    }
  }

  function normalizedBom(): BomItem[] {
    return form.bom_items.map((item) => {
      const payload: BomItem = {
        part_name: item.part_name.trim(),
        part_no: item.part_no.trim(),
        pcs: item.pcs,
        remark: item.remark.trim(),
      }
      if (item.id !== undefined) payload.id = item.id
      return payload
    })
  }

  function validateBom(): string | null {
    if (!form.bom_items.length) return '请至少添加一条 BOM 明细'
    const partNumbers = new Set<string>()
    for (const [index, item] of form.bom_items.entries()) {
      if (
        !item.part_name.trim()
        || !splitPartNumber(item.part_no).suffix
        || !Number.isInteger(item.pcs)
        || item.pcs < 1
      ) {
        return `BOM 第 ${index + 1} 行的配件名称、配件编号和用量必须填写`
      }
      const partNo = item.part_no.trim()
      if (partNumbers.has(partNo)) return `BOM 配件编号重复：${partNo}`
      partNumbers.add(partNo)
    }
    return null
  }

  function applyProduct(product: EngineeringProduct) {
    Object.assign(form, {
      version: product.version,
      version_value: product.version_value,
      revision: product.revision,
      customer_id: product.customer_id,
      customer_name: product.customer_name,
      product_name: product.product_name,
      factory_code: product.factory_code,
      customer_code: product.customer_code,
      bom_items: product.bom_items.map((item) => ({ ...item })),
      assembly_bom_items: product.assembly_bom_items,
      process_flow: product.process_flow,
      process_flow_is_draft: product.process_flow_is_draft,
    })
  }

  function resetForm() {
    Object.assign(form, emptyProductForm())
  }

  return {
    applyProduct,
    assemblyUpdates,
    baseDirty,
    baseSnapshot,
    bomDirty,
    bomSnapshot,
    flowDirty,
    flowSnapshot,
    form,
    allDirty,
    markSaved,
    normalizedBom,
    normalizedFields,
    resetForm,
    validateBom,
    versionDirty,
  }
}
