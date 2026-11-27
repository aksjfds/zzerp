<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import ScheduleDateInput from './ScheduleDateInput.vue'
import { saveWorkOrderSchedule, type DepartmentWorkOrder, type WorkOrderSchedule } from '../api/plans'

const props = defineProps<{ order: DepartmentWorkOrder; orders?: WorkOrderSchedule[]; editable: boolean }>()
const emit = defineEmits<{ saved: [updates: WorkOrderSchedule[]] }>()
const saving = ref(false), editing = ref(false), draftDate = ref<string | null>(null)
let active = true, editingRevision = 0
onBeforeUnmount(() => { active = false })
function startEditing() {
  if (!props.editable || saving.value) return
  draftDate.value = props.order.scheduled_date
  editingRevision = props.order.schedule_revision
  editing.value = true
}
async function save() {
  if (!editing.value || saving.value || !props.editable) return
  saving.value = true
  try {
    const updates = await saveWorkOrderSchedule({ ...props.order, schedule_revision: editingRevision }, draftDate.value || null, props.orders)
    if (active) {
      emit('saved', updates)
      editing.value = false
    }
  } catch (cause) {
    if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '交料日期保存失败')
  } finally { if (active) saving.value = false }
}
</script>
<template>
  <div v-if="editable" class="schedule-cell">
    <template v-if="editing">
      <ScheduleDateInput v-model="draftDate" :disabled="saving" />
      <ElButton type="primary" size="small" :loading="saving" @click="save">保存</ElButton>
    </template>
    <template v-else>
      <span v-if="order.scheduled_date" class="scheduled-date">{{ order.scheduled_date }}</span>
      <ElButton type="primary" link @click="startEditing">排产</ElButton>
    </template>
  </div>
  <span v-else-if="order.department_code !== 'warehouse'">{{ order.scheduled_date || '未安排' }}</span>
</template>
<style scoped>
.schedule-cell { display: inline-flex; align-items: center; justify-content: flex-end; gap: 8px; max-width: 100%; }
.schedule-cell :deep(.el-button) { margin: 0; flex-shrink: 0; }
.scheduled-date { font-size: 12px; color: var(--erp-text-secondary); font-variant-numeric: tabular-nums; white-space: nowrap; }
</style>
