<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { FormInstance, FormRules } from 'element-plus'
import AssemblyBomCard from '../components/AssemblyBomCard.vue'
import BomEditor from '../components/BomEditor.vue'
import ProcessFlowEditor from '../components/ProcessFlowEditor.vue'
import type { BomItem, ProductEditSection, ProductForm } from '../domain/types'
import { useEngineeringProductsStore } from '../stores/engineeringProducts'
import { useAuthStore } from '@/stores/auth'
import { PRODUCT_PERMISSIONS } from '@/permission/constants'
import { useProductEditorForm } from '../composables/useProductEditorForm'
import { useProductSaveActions } from '../composables/useProductSaveActions'
import { useUnsavedChangesGuard } from '../composables/useUnsavedChangesGuard'
import { useProductVersionLoader } from '../composables/useProductVersionLoader'
import { useProductVersionActions } from '../composables/useProductVersionActions'
import { queryCustomers, type Customer } from '@/features/customers'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import PageHeader from '@/shared/layout/PageHeader.vue'

const route = useRoute()
const router = useRouter()
const store = useEngineeringProductsStore()
const authStore = useAuthStore()
const baseFormRef = ref<FormInstance>()
const flowEditor = ref<InstanceType<typeof ProcessFlowEditor>>()
const editorReady = ref(false)
const customers = ref<Customer[]>([])
const customerLoading = ref(false)
const customerError = ref('')
const initializationError = ref('')
const initializing = ref(false)
let customerRequest = 0
let initializationRequest = 0
const activeAction = ref<
  'create' | 'base' | 'bom' | 'assembly' | 'flow-draft' | 'flow' | 'version-create' | null
>(null)

async function performAction(action: NonNullable<typeof activeAction.value>, callback: () => Promise<unknown>) {
  if (activeAction.value || !contentReady.value) return
  activeAction.value = action
  try {
    await callback()
  } finally {
    activeAction.value = null
  }
}
const {
  allDirty,
  applyProduct,
  assemblyUpdates,
  baseDirty,
  bomDirty,
  bomSnapshot,
  flowDirty,
  flowSnapshot,
  form,
  markSaved,
  normalizedBom,
  normalizedFields,
  resetForm,
  validateBom,
} = useProductEditorForm()

const productId = computed(() => {
  const value = Number(route.params.productId)
  return Number.isInteger(value) && value > 0 ? value : null
})
const mode = computed(() => route.query.mode === 'view' ? 'view' : 'edit')
const viewing = computed(() => mode.value === 'view')
const editSection = computed<ProductEditSection | undefined>(() => {
  const section = route.query.section
  return !viewing.value && (section === 'base' || section === 'bom' || section === 'assembly' || section === 'flow') ? section : undefined
})
const canEditProduct = computed(() => authStore.hasPermission(PRODUCT_PERMISSIONS.edit))
const editableDirty = computed(() => mode.value === 'edit' && allDirty.value)

const baseRules: FormRules<ProductForm> = {
  version_value: [{ required: true, whitespace: true, message: '请输入版本', trigger: 'blur' },
    { max: 100, message: '版本不能超过100个字符', trigger: 'blur' }],
  customer_name: [{ required: true, whitespace: true, message: '请输入客户名称', trigger: 'blur' }],
  product_name: [{ required: true, whitespace: true, message: '请输入产品名称', trigger: 'blur' }],
  factory_code: [{ required: true, whitespace: true, message: '请输入本厂型号', trigger: 'blur' }],
  customer_code: [{ required: true, whitespace: true, message: '请输入客编', trigger: 'blur' }],
}

const customerSelection = computed(() => form.customer_id ?? form.customer_name)

function selectCustomer(value: number | string) {
  if (typeof value === 'number') {
    const customer = customers.value.find(item => item.id === value)
    form.customer_id = value
    form.customer_name = customer?.customer_name || ''
  } else {
    form.customer_id = null
    form.customer_name = value.trim()
  }
}

async function loadCustomers() {
  const request = ++customerRequest
  customerLoading.value = true
  customerError.value = ''
  try {
    const result = await queryCustomers()
    if (request === customerRequest) customers.value = result
  } catch (error) {
    if (request === customerRequest) customerError.value = getApiErrorDetail(error)?.message || '客户列表加载失败'
  } finally {
    if (request === customerRequest) customerLoading.value = false
  }
}

async function validateBase() {
  try {
    await baseFormRef.value?.validate()
    return true
  } catch {
    return false
  }
}

const {
  clearFlowSaveError,
  createProduct,
  flowSaveError,
  saveAssemblyBom,
  saveBom,
  saveFlow,
  saveFlowDraft,
  saveProductInfo,
} = useProductSaveActions({
  applyProduct,
  assemblyUpdates,
  bomSnapshot,
  editorReady,
  flowEditor,
  flowSnapshot,
  form,
  markSaved,
  normalizedBom,
  normalizedFields,
  productId,
  router,
  store,
  validateBase,
  validateBom,
})
watch(() => form.version, clearFlowSaveError)

const {
  baseInfoEditable,
  currentVersion,
  loadProductVersion,
  loadingProduct,
  productError,
  requestedVersion,
  retryProductVersion,
  reloadVersions,
  switchVersion,
  versionEditable,
  versions,
} = useProductVersionLoader({
  applyProduct,
  editSection,
  editorReady,
  markSaved,
  mode,
  productId,
  router,
  store,
  versionDirty: editableDirty,
})
const selectedVersion = computed(() => form.version || currentVersion.value)
const contentReady = computed(() => !productId.value || (editorReady.value && !initializing.value && !loadingProduct.value && !initializationError.value))
const pageDirty = computed(() => contentReady.value && editableDirty.value)
const canEditBase = computed(() => canEditProduct.value && (!productId.value || baseInfoEditable.value))
const canEditVersion = computed(() => canEditProduct.value && (!productId.value || versionEditable.value))
const editingLockedSection = computed(() => !viewing.value && (editSection.value === 'base' ? !baseInfoEditable.value : !versionEditable.value))
function editing(section: ProductEditSection) {
  return !viewing.value && (!editSection.value || editSection.value === section)
}
const editingBase = computed(() => editing('base') && (!productId.value || canEditBase.value))
const editingBom = computed(() => editing('bom') && canEditVersion.value && contentReady.value)
const editingAssembly = computed(() => editSection.value === 'assembly' && canEditVersion.value && contentReady.value)
const editingFlow = computed(() => editing('flow') && canEditVersion.value && contentReady.value)

function updateBom(items: BomItem[]) {
  form.bom_items = items
}

useUnsavedChangesGuard(pageDirty)

const { createVersion, enterEditMode, returnViewMode } = useProductVersionActions({
  form,
  loadProductVersion,
  productId,
  reloadVersions,
  router,
  selectedVersion,
  store,
  versionDirty: pageDirty,
})

function performSave(action: ProductEditSection | 'flow-draft', save: () => Promise<boolean>) {
  return performAction(action, async () => {
    const savingRoute = router.currentRoute.value
    if (await save() && router.currentRoute.value === savingRoute) await returnViewMode()
  })
}

async function initializeProduct() {
  const request = ++initializationRequest
  initializationError.value = ''
  if (!productId.value) {
    initializing.value = false
    resetForm()
    markSaved(['base', 'bom', 'assembly', 'flow'])
    return
  }
  initializing.value = true
  editorReady.value = false
  try {
    await reloadVersions()
    if (request !== initializationRequest) return
    const requestedVersion = Number(route.query.version)
    await loadProductVersion(Number.isInteger(requestedVersion) && requestedVersion > 0
      ? requestedVersion
      : undefined)
  } catch (error) {
    if (request === initializationRequest) initializationError.value = getApiErrorDetail(error)?.message || '产品版本列表加载失败'
  } finally {
    if (request === initializationRequest) initializing.value = false
  }
}

onMounted(() => {
  void loadCustomers()
  void initializeProduct()
})
watch(productId, () => { void initializeProduct() })
onScopeDispose(() => {
  customerRequest++
  initializationRequest++
})
</script>

<template>
  <main class="editor-page">
    <PageHeader class="editor-heading" section-name="工程资料" :actions-motion="viewing" :page-title="productId ? contentReady ? form.product_name || '产品工程资料' : '产品工程资料' : '新建产品'">
      <template #actions>
        <div v-if="productId" class="version-selector">
          <span>当前版本</span>
          <ElSelect
            :model-value="requestedVersion ?? form.version"
            :disabled="store.saving || initializing || loadingProduct"
            :loading="initializing || loadingProduct"
            placement="top-start"
            :fallback-placements="['top-start', 'top-end']"
            @change="switchVersion"
          >
            <ElOption v-for="version in versions" :key="version.version" :label="version.value" :value="version.version" />
          </ElSelect>
        </div>
        <ElTooltip
          v-if="productId && contentReady && !versionEditable"
          content="已有生产计划或备料计划引用此版本"
          placement="top"
          effect="light"
          :trigger="['hover', 'focus']"
        >
          <ElTag type="info" tabindex="0">版本已锁定</ElTag>
        </ElTooltip>
        <div class="action-group navigation-actions">
          <ElButton v-if="productId && contentReady && editingLockedSection" @click="returnViewMode">返回查看</ElButton>
          <ElButton :disabled="store.saving" @click="router.push('/products')">返回产品列表</ElButton>
        </div>
        <div v-if="productId && canEditProduct" class="action-group version-actions">
          <ElButton
            type="primary"
            plain
            :disabled="store.saving || !contentReady"
            :loading="activeAction === 'version-create'"
            @click="performAction('version-create', createVersion)"
          >新增版本</ElButton>
        </div>
        <ElButton
          v-if="!productId"
          type="primary"
          :disabled="store.saving"
          :loading="activeAction === 'create'"
          @click="performAction('create', createProduct)"
        >保存</ElButton>
      </template>
    </PageHeader>

    <LoadErrorAlert :message="initializationError" :loading="initializing" @retry="initializeProduct" />
    <LoadErrorAlert :message="productError" :loading="loadingProduct" @retry="retryProductVersion" />
    <div v-if="productId && (initializing || loadingProduct)" class="editor-loading card-motion" role="status">
      <ElSkeleton :rows="6" animated />
      <p>正在加载产品资料与版本…</p>
    </div>
    <template v-if="contentReady">
      <section class="editor-card base-card card-motion">
        <header class="section-heading">
          <h2>基础信息</h2>
          <ElButton v-if="viewing && canEditBase" aria-label="编辑基础信息" @click="enterEditMode('base')">编辑</ElButton>
          <ElTag v-else-if="productId && !baseInfoEditable" type="info">基础信息已锁定</ElTag>
          <div v-else-if="productId && editingBase" class="section-actions">
            <ElButton type="primary" :disabled="!baseDirty || store.saving" :loading="activeAction === 'base'"
              @click="performSave('base', saveProductInfo)">保存</ElButton>
            <ElButton :disabled="store.saving" @click="returnViewMode">退出编辑</ElButton>
          </div>
        </header>
        <LoadErrorAlert :message="customerError" :loading="customerLoading" @retry="loadCustomers" />
        <dl v-if="!editingBase" class="base-details">
          <div><dt>厂编</dt><dd>{{ form.factory_code }}</dd></div>
          <div><dt>产品名称</dt><dd>{{ form.product_name }}</dd></div>
          <div><dt>客户名称</dt><dd>{{ form.customer_name }}</dd></div>
          <div><dt>客编</dt><dd>{{ form.customer_code?.trim() || '未填写' }}</dd></div>
        </dl>
        <ElForm v-else ref="baseFormRef" :model="form" :rules="baseRules" :disabled="!canEditBase || store.saving" label-position="top">
          <div class="form-grid">
            <ElFormItem prop="factory_code" label="厂编"><ElInput v-model="form.factory_code" /></ElFormItem>
            <ElFormItem prop="product_name" label="产品名称"><ElInput v-model="form.product_name" /></ElFormItem>
            <ElFormItem v-if="!productId" prop="version_value" label="版本"><ElInput v-model="form.version_value" maxlength="100" placeholder="例如：V1、金色、亮银" /></ElFormItem>
            <ElFormItem prop="customer_name" label="客户名称">
              <ElSelect
                :model-value="customerSelection"
                placement="top-start"
                :fallback-placements="['top-start', 'top-end']"
                filterable
                allow-create
                default-first-option
                :loading="customerLoading"
                :disabled="customerLoading || Boolean(customerError)"
                placeholder="选择已有客户或输入新客户"
                style="width: 100%"
                @change="selectCustomer"
              >
                <ElOption
                  v-for="customer in customers"
                  :key="customer.id"
                  :label="customer.customer_name"
                  :value="customer.id"
                />
              </ElSelect>
            </ElFormItem>
            <ElFormItem prop="customer_code" label="客编"><ElInput v-model="form.customer_code" /></ElFormItem>
          </div>
        </ElForm>
      </section>

      <section class="editor-card card-motion">
        <BomEditor
          :model-value="form.bom_items"
          :factory-code="form.factory_code"
          :product-name="form.product_name"
          :version-value="form.version_value"
          :readonly="!editingBom"
          :can-save="Boolean(productId && editingBom)"
          :dirty="bomDirty"
          :saving="activeAction === 'bom'"
          @update:model-value="updateBom"
          @save="performSave('bom', saveBom)"
        >
          <template v-if="viewing && canEditVersion" #view-actions>
            <ElButton aria-label="编辑配件BOM" @click="enterEditMode('bom')">编辑</ElButton>
          </template>
          <template v-if="productId && editingBom" #edit-actions>
            <ElButton :disabled="store.saving" @click="returnViewMode">退出编辑</ElButton>
          </template>
        </BomEditor>
      </section>

      <AssemblyBomCard v-if="productId" v-model:items="form.assembly_bom_items" class="assembly-bom-card"
        :version-value="form.version_value" :editable="editingAssembly" :saving="store.saving">
        <template v-if="viewing && canEditVersion || editingAssembly" #actions>
          <ElButton v-if="viewing" aria-label="编辑装配体BOM" :disabled="!form.assembly_bom_items.length"
            @click="enterEditMode('assembly')">编辑</ElButton>
          <template v-else>
            <ElButton type="primary" :disabled="!assemblyUpdates.length || store.saving" :loading="activeAction === 'assembly'"
              @click="performSave('assembly', saveAssemblyBom)">保存</ElButton>
            <ElButton :disabled="store.saving" @click="returnViewMode">退出编辑</ElButton>
          </template>
        </template>
      </AssemblyBomCard>

      <ElAlert v-if="!productId" title="请先保存基础信息和配件BOM，再配置工序流程" type="info" :closable="false" show-icon />
      <template v-else-if="editorReady">
        <ElAlert
          v-if="flowSaveError"
          class="flow-error"
          :title="flowSaveError.message"
          type="error"
          :closable="false"
          show-icon
        />
        <ProcessFlowEditor
          ref="flowEditor"
          v-model="form.process_flow"
          :bom-items="form.bom_items"
          :readonly="!editingFlow"
          aria-labelledby="product-process-title"
          @update:model-value="clearFlowSaveError"
        >
          <template v-if="viewing && canEditVersion" #view-actions>
            <ElButton aria-label="编辑流程图" @click="enterEditMode('flow')">编辑</ElButton>
          </template>
          <template #actions="{ disabled }">
            <ElButton
              plain
              :disabled="disabled || !flowDirty || store.saving"
              :loading="activeAction === 'flow-draft'"
              @click="performSave('flow-draft', saveFlowDraft)"
            >暂存草稿</ElButton>
            <ElButton
              type="primary"
              :disabled="disabled || (!flowDirty && !form.process_flow_is_draft) || store.saving"
              :loading="activeAction === 'flow'"
              @click="performSave('flow', saveFlow)"
            >保存</ElButton>
            <ElButton :disabled="store.saving" @click="returnViewMode">退出编辑</ElButton>
          </template>
        </ProcessFlowEditor>
      </template>
      <div v-else v-loading="true" class="flow-loading">正在加载流程图</div>
    </template>
  </main>
</template>

<style scoped>
.editor-page { padding: 32px; }
.editor-heading :deep(.page-heading-actions) { box-sizing: border-box; gap: 12px; width: 100%; padding: 16px; border: 1px solid var(--erp-border); border-radius: 8px; background: var(--erp-surface); }
.action-group { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }.action-group + .action-group { border-left: 1px solid var(--erp-border); padding-left: 12px; }
.version-selector { display: flex; align-items: center; gap: 8px; margin-right: auto; color: var(--erp-text-muted); font-size: 12px; }.version-selector :deep(.el-select) { width: 120px; }
.editor-loading, .editor-card { min-width: 0; padding: 24px; margin-bottom: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
.editor-loading p { margin: 16px 0 0; color: var(--erp-text-muted); }
.section-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 16px; margin-bottom: 24px; }.section-heading h2 { margin: 0; font-size: 24px; font-weight: 700; line-height: 1.4; }
.section-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-left: auto; }.section-actions :deep(.el-button) { margin: 0; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 24px; }.base-details { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 24px; margin: 0; }.base-details div { min-width: 0; }.base-details dt { color: var(--erp-text-muted); font-size: 14px; margin-bottom: 8px; }.base-details dd { margin: 0; font-size: 18px; overflow-wrap: anywhere; }
.base-card :deep(.el-form-item__label), .base-card :deep(.el-input__inner), .base-card :deep(.el-select__selected-item) { font-size: 16px; }
.assembly-bom-card, .flow-error { margin-bottom: 24px; }.flow-loading { display: grid; min-height: 260px; place-items: center; color: var(--erp-text-muted); }
@media (max-width: 1000px) { .base-details { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 760px) { .editor-page { padding: 24px 16px; }.editor-card { padding: 16px; }.form-grid { grid-template-columns: 1fr; }.editor-heading :deep(.page-heading-actions) { align-items: stretch; flex-direction: column; }.version-selector { justify-content: space-between; margin-right: 0; }.action-group { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }.action-group + .action-group { border-left: 0; border-top: 1px solid var(--erp-border); padding: 12px 0 0; } }
@media (max-width: 480px) { .base-details { grid-template-columns: 1fr; }.action-group { grid-template-columns: 1fr; } }
</style>
