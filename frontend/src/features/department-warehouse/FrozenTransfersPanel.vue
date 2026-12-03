<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { formatTimeCell } from '@/shared/format/dateTime'
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail, service } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'

defineProps<{ canReceive: boolean }>()
const emit = defineEmits<{ received: [] }>()

type FrozenTransfer = {
  version_value: string
  material_no: string
  id: number
  ticket_no: string
  plan_no: string
  product: string
  material: string
  source_department: string
  processing_status: string
  quantity: number
  created_at: string
  note: string
}

const rows = ref<FrozenTransfer[]>([])
const selected = ref<FrozenTransfer>()
const page = ref(1)
const size = 50
const total = ref(0)
const quantity = ref<number>()
const note = ref('')
const error = ref('')
const submitError = ref('')
const loading = ref(false)
const saving = ref(false)
let loadRevision = 0
let pending: { quantity: number; note: string; request_id: string } | undefined

async function refresh() {
  const revision = ++loadRevision
  loading.value = true
  error.value = ''
  try {
    const { data } = await service.get<{ data: FrozenTransfer[]; total: number }>('/departments/warehouse/frozen-transfers', {
      params: { page: page.value, page_size: size },
    })
    if (revision !== loadRevision) return
    const last = Math.max(1, Math.ceil(data.total / size))
    if (page.value > last) {
      page.value = last
      await refresh()
      return
    }
    rows.value = data.data
    total.value = data.total
  } catch (cause) {
    if (revision === loadRevision) error.value = getApiErrorDetail(cause)?.message || '冻结转仓待收加载失败'
  } finally {
    if (revision === loadRevision) loading.value = false
  }
}

function open(row: FrozenTransfer) {
  selected.value = row
  quantity.value = row.quantity
  note.value = ''
  submitError.value = ''
  pending = undefined
}

async function receive() {
  if (saving.value || !selected.value) return
  const value = quantity.value
  const trimmedNote = note.value.trim()
  if (!value || !Number.isSafeInteger(value) || value < 1 || value > selected.value.quantity) {
    submitError.value = '请输入不超过交接票数量的正整数'
    return
  }
  if (value < selected.value.quantity && !trimmedNote) {
    submitError.value = '少于票面数量时请填写备注'
    return
  }
  if (pending?.quantity !== value || pending.note !== trimmedNote) {
    pending = { quantity: value, note: trimmedNote, request_id: crypto.randomUUID() }
  }
  saving.value = true
  submitError.value = ''
  try {
    await service.post(`/departments/warehouse/frozen-transfers/${selected.value.id}/receipt`, pending)
    selected.value = undefined
    ElMessage.success('已登记到半成品仓')
    emit('received')
    await refresh()
  } catch (cause) {
    submitError.value = getApiErrorDetail(cause)?.message || '登记到料失败'
  } finally {
    saving.value = false
  }
}

onMounted(refresh)
defineExpose({ refresh })
</script>

<template>
  <ElCard class="card-motion" shadow="never">
    <template #header>
      <div class="transfer-heading"><strong>冻结转仓待收</strong><ElButton size="small" :loading="loading" @click="refresh">刷新</ElButton></div>
    </template>
    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ResizableTable width-key="warehouse.frozen-transfers" v-loading="loading" :data="rows" row-key="id" empty-text="暂无待收转仓单">
      <ElTableColumn prop="source_department" label="来自" min-width="100" />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>

      <ElTableColumn prop="plan_no" label="计划号" min-width="130" />
      <ElTableColumn prop="quantity" label="数量" min-width="90" />
      <ElTableColumn prop="processing_status" label="加工状态" min-width="110" />
      <ElTableColumn prop="created_at" label="时间" min-width="160"  :formatter="formatTimeCell" />
      <ElTableColumn v-if="canReceive" label="操作" width="105">
        <template #default="{ row }"><ElButton link type="primary" @click="open(row)">登记到料</ElButton></template>
      </ElTableColumn>
      <ElTableColumn prop="note" label="备注" min-width="120" show-overflow-tooltip />
    </ResizableTable>
    <ElPagination v-if="total > size" v-model:current-page="page" :page-size="size" :total="total"
      layout="prev, pager, next" @current-change="refresh" />
  </ElCard>
  <ElDialog v-if="selected" :model-value="true" :title="`登记到料 · ${selected.ticket_no}`"
    width="min(460px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving"
    :close-on-press-escape="!saving" @closed="selected = undefined">
    <p>{{ selected.product }} · {{ selected.material }}</p>
    <ElForm label-position="top" :disabled="saving" @submit.prevent="receive">
      <ElFormItem label="到料数量" required><ElInputNumber v-model="quantity" :min="1" :max="selected.quantity" :precision="0" /></ElFormItem>
      <ElFormItem label="备注" :required="quantity !== undefined && quantity < selected.quantity">
        <ElInput v-model="note" type="textarea" :rows="2" maxlength="1000" show-word-limit />
      </ElFormItem>
      <ElAlert v-if="submitError" type="error" :title="submitError" :closable="false" show-icon />
      <ElButton type="primary" native-type="submit" :loading="saving">登记到料</ElButton>
    </ElForm>
  </ElDialog>
</template>

<style scoped>
.transfer-heading { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.el-card { min-width: 0; }
.el-alert { margin-bottom: 12px; }
</style>
