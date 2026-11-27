<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { HandoffTraceDialog } from '@/features/handoff-documents'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { getApiErrorDetail } from '@/api/request'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryMaterialRequests, actMaterialRequest, type MaterialRequest } from '../api/workbench'
const props = defineProps<{ warehouse?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore(), rows = ref<MaterialRequest[]>([]), page = ref(1), total = ref(0), history = ref(false)
const loading = ref(false), busy = ref(false), error = ref(''), trace = ref<string>()
let active = true, revision = 0
const statuses = { pending: '待处理', ticketed: '已生成交接票', rejected: '已驳回', cancelled: '已取消' }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try { const result = await queryMaterialRequests(page.value, history.value); if (active && current === revision) {
    if (!result.data.length && page.value > 1) { page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return }
    rows.value = result.data; total.value = result.total
  } } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '领料申请加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function act(row: MaterialRequest, action: 'ticket' | 'reject' | 'cancel') {
  if (busy.value || !auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)) return
  let note = ''
  try {
    if (action === 'reject') note = (await ElMessageBox.prompt('可填写驳回备注', '驳回领料申请', { inputType: 'textarea', confirmButtonText: '驳回', cancelButtonText: '取消' })).value || ''
    else await ElMessageBox.confirm(action === 'ticket' ? '生成仓库出料交接票？此时将占用库存，仍需到物料交接确认出料。' : '取消这条领料申请？', '领料申请', { confirmButtonText: '确认', cancelButtonText: '取消' })
  } catch { return }
  if (!active) return
  busy.value = true; error.value = ''
  try { await actMaterialRequest(row, action, note); if (active) { emit('changed'); await load() } }
  catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '申请处理失败' }
  finally { if (active) busy.value = false }
}
defineExpose({ refresh: load })
onMounted(load); onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <DataTableCard>
    <template #title>{{ props.warehouse ? '领料申请待办' : '领料申请记录' }}</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>
    <template #filters><SearchFilters @submit.prevent="page = 1; load()"><ElFormItem><ElSelect v-model="history" @change="page = 1; load()"><ElOption label="待处理申请" :value="false" /><ElOption label="已处理申请" :value="true" /></ElSelect></ElFormItem></SearchFilters></template>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElTable :data="rows" v-loading="loading" row-key="id">
      <ElTableColumn prop="department" label="申请部门" min-width="110" />
      <ElTableColumn prop="plan_no" label="计划号" min-width="150" />
      <ElTableColumn prop="product" label="产品" min-width="200" /><ElTableColumn prop="material" label="配件" min-width="130" />
      <ElTableColumn prop="version_value" label="版本" width="85" /><ElTableColumn prop="quantity" label="申请数" width="110" align="right" />
      <ElTableColumn label="状态" min-width="150"><template #default="{ row }"><ElButton v-if="row.ticket_no" link type="primary" @click="trace = row.ticket_no">{{ row.ticket_no }}</ElButton><span v-else>{{ statuses[row.status as keyof typeof statuses] }}</span></template></ElTableColumn>
      <ElTableColumn label="申请时间" min-width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
      <ElTableColumn prop="note" label="申请备注" min-width="130" /><ElTableColumn v-if="history" prop="handling_note" label="处理备注" min-width="130" />
      <ElTableColumn label="操作" min-width="180"><template #default="{ row }"><template v-if="row.status === 'pending' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)"><template v-if="warehouse"><ElButton link type="primary" :disabled="busy" @click="act(row, 'ticket')">生成交接票</ElButton><ElButton link type="danger" :disabled="busy" @click="act(row, 'reject')">驳回</ElButton></template><ElButton v-else link type="danger" :disabled="busy" @click="act(row, 'cancel')">取消申请</ElButton></template></template></ElTableColumn>
    </ElTable>
    <ElPagination v-model:current-page="page" :page-size="50" :total="total" layout="prev, pager, next, total" @current-change="load" />
  </DataTableCard>
  <HandoffTraceDialog v-if="trace" :number="trace" @close="trace = undefined" />
</template>
