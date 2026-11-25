<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail, service } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'

const props = defineProps<{ planId: number; orderNo: string }>()
const emit = defineEmits<{ close: []; saved: [] }>()
type Assignment = { id: number | null; product_id: number; lot_id: number; quantity: number; target_work_order_id: number | null }
type EditableAssignment = Assignment & { key: string }
type Choice = {
  lot_id: number; product_id: number; product: string; material: string; version: string
  same_version: boolean; location: string; processing_status: string; source_department: string
  completed_step: number | null; available_quantity: number; recommended_target_id: number | null
  used_quantity: number
  targets: { id: number; label: string; source_id: number }[]
}
const choices = ref<Choice[]>([])
const rows = ref<EditableAssignment[]>([])
const usage = ref<Record<number, number>>({})
const revision = ref(0)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const keyword = ref('')
const visibleChoices = computed(() => choices.value.filter(choice =>
  `${choice.product} ${choice.material} ${choice.version} ${choice.processing_status}`.toLowerCase().includes(keyword.value.toLowerCase())))
let active = true
const controller = new AbortController()
function choiceFor(row: Assignment) { return choices.value.find(choice => choice.lot_id === row.lot_id) }
function used(row: Assignment) {
  return row.id !== null ? Number(usage.value[row.id] || 0) : choiceFor(row)?.location === 'finished' ? choiceFor(row)?.used_quantity || 0 : 0
}
function unassigned(choice: Choice) {
  return choice.available_quantity + choice.used_quantity -
    rows.value.filter(row => row.lot_id === choice.lot_id).reduce((sum, row) => sum + row.quantity, 0)
}
function quantityLimit(row: EditableAssignment) {
  const choice = choiceFor(row)
  return choice ? Math.max(used(row), unassigned(choice) + row.quantity) : row.quantity
}
function add(choice: Choice) {
  if (unassigned(choice) < 1) return
  const finished = rows.value.find(row => row.lot_id === choice.lot_id && row.target_work_order_id === null)
  if (choice.location === 'finished' && finished) { finished.quantity++; return }
  rows.value.push({ id: null, key: crypto.randomUUID(), product_id: choice.product_id,
    lot_id: choice.lot_id, quantity: 1, target_work_order_id: choice.location === 'finished' ? null : choice.recommended_target_id })
}
function hydrate(values: Assignment[]) {
  return values.map(row => ({ ...row, key: crypto.randomUUID() }))
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    const { data } = await service.get<{ revision: number; choices: Choice[]; rows: Assignment[]; used_by_assignment: Record<number, number> }>(
      `/production-plans/${props.planId}/stock-assignments`, { signal: controller.signal })
    if (active) {
      choices.value = data.choices
      rows.value = hydrate(data.rows)
      revision.value = data.revision
      usage.value = data.used_by_assignment
    }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '库存划拨加载失败' }
  finally { if (active) loading.value = false }
}
async function autoAssign() {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  try {
    const { data } = await service.get<{ revision: number; rows: Assignment[]; choices: Choice[]; used_by_assignment: Record<number, number> }>(
      `/production-plans/${props.planId}/stock-assignments/auto`, { signal: controller.signal })
    if (active) { choices.value = data.choices; rows.value = hydrate(data.rows); revision.value = data.revision; usage.value = data.used_by_assignment }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '自动分配失败' }
  finally { if (active) loading.value = false }
}
async function save() {
  if (loading.value || saving.value) return
  if (rows.value.some(row => !Number.isSafeInteger(row.quantity) || row.quantity < 1 ||
    (choiceFor(row)?.location === 'transit' && !row.target_work_order_id))) {
    error.value = '请输入正整数数量，并为配件或装配体选择拟接收工序'
    return
  }
  saving.value = true
  error.value = ''
  try {
    await service.put(`/production-plans/${props.planId}/stock-assignments`, {
      expected_revision: revision.value,
      rows: rows.value.map(({ key: _key, ...row }) => row),
    })
    if (active) {
      ElMessage.success(rows.value.some(row => row.target_work_order_id !== null)
        ? '划拨已确认，仓库待确认出料票已生成' : '成品库存划拨已确认')
      emit('saved')
    }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '库存划拨保存失败' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; controller.abort() })
</script>

<template>
  <ElDialog :model-value="true" :title="`库存划拨 · ${orderNo}`" width="min(1200px, 96vw)" align-center
    :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @close="emit('close')">
    <div class="assignment-toolbar">
      <ElInput v-model="keyword" placeholder="搜索产品、物料、版本、加工状态" clearable />
      <ElButton type="primary" plain :loading="loading" :disabled="saving" @click="autoAssign">自动分配同版本库存</ElButton>
      <ElButton :disabled="loading || saving" @click="load">重新加载</ElButton>
    </div>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElTable v-loading="loading || saving" :data="visibleChoices" row-key="lot_id" max-height="260" empty-text="暂无可划拨库存">
      <ElTableColumn label="产品" prop="product" min-width="150" />
      <ElTableColumn label="配件/装配体" prop="material" min-width="120" />
      <ElTableColumn label="批次" prop="lot_id" width="80" />
      <ElTableColumn label="版本" min-width="105"><template #default="{ row }">
        {{ row.version }} <ElTag v-if="!row.same_version" type="warning" size="small">跨版本</ElTag>
      </template></ElTableColumn>
      <ElTableColumn label="来源部门" prop="source_department" min-width="100" />
      <ElTableColumn label="加工状态" prop="processing_status" min-width="110" />
      <ElTableColumn label="工序" prop="completed_step" width="65" />
      <ElTableColumn label="未划拨数量" min-width="110" align="right"><template #default="{ row }">{{ unassigned(row) }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="110"><template #default="{ row }">
        <ElButton link type="primary" :disabled="saving || loading || unassigned(row) < 1" @click="add(row)">新增划拨</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <h3>划拨明细</h3>
    <p class="assignment-note">确认划拨后自动生成仓库待确认出料票。仓库确认出料后，接收部门登记到料。</p>
    <ElTable :data="rows" row-key="key" max-height="340" empty-text="尚未添加划拨">
      <ElTableColumn label="划拨" width="95"><template #default="{ row }">{{ row.id ? `#${row.id}` : '待保存' }}</template></ElTableColumn>
      <ElTableColumn label="产品" min-width="150"><template #default="{ row }">{{ choiceFor(row)?.product || '冻结产品' }}</template></ElTableColumn>
      <ElTableColumn label="配件/装配体" min-width="120"><template #default="{ row }">{{ choiceFor(row)?.material || '已保留物料' }}</template></ElTableColumn>
      <ElTableColumn label="批次" prop="lot_id" width="80" />
      <ElTableColumn label="划拨数量" min-width="150"><template #default="{ row }">
        <ElInputNumber v-model="row.quantity" :min="Math.max(1, used(row))" :max="quantityLimit(row)"
          :precision="0" controls-position="right" :disabled="saving || loading || !choiceFor(row)" />
      </template></ElTableColumn>
      <ElTableColumn label="拟接收工序" min-width="195"><template #default="{ row }">
        <span v-if="choiceFor(row)?.location === 'finished'">成品抵扣</span>
        <ElSelect v-else v-model="row.target_work_order_id" :disabled="saving || loading || used(row) > 0 || !choiceFor(row)"
          placeholder="选择部门及工序">
          <ElOption v-for="target in choiceFor(row)?.targets || []" :key="target.id" :value="target.id" :label="target.label" />
        </ElSelect>
      </template></ElTableColumn>
      <ElTableColumn label="已交接/出库" min-width="100" align="right"><template #default="{ row }">{{ used(row) }}</template></ElTableColumn>
      <ElTableColumn label="状态" min-width="120"><template #default="{ row }">
        {{ choiceFor(row)?.location === 'finished' ? '成品库存' : !row.id ? '待确认划拨' : row.quantity > used(row) ? '待仓库确认' : '已确认出料' }}
      </template></ElTableColumn>
      <ElTableColumn label="操作" width="80"><template #default="{ row }">
        <ElButton link type="danger" :disabled="saving || loading || used(row) > 0 || !choiceFor(row)"
          @click="rows = rows.filter(item => item.key !== row.key)">移除</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <template #footer>
      <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="loading" @click="save">确认划拨</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.assignment-toolbar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.assignment-toolbar .el-input { flex: 1; min-width: 180px; }
.el-input-number { width: 125px; }
h3 { margin: 20px 0 8px; font-size: 16px; }
.assignment-note { margin: 0 0 12px; color: var(--erp-text-secondary); font-size: 13px; }
</style>
