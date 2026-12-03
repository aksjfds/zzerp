<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { service, getApiErrorDetail } from '@/api/request'
import type { HandoffTicket } from '../api/plans'
import ActualReceiptSheet from './ActualReceiptSheet.vue'

const modalDialog = ref<DialogInstance>()
const props = defineProps<{ ticket: HandoffTicket; qc?: boolean }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const quantity = ref<number | undefined>(props.ticket.quantity)
const note = ref(''), error = ref(''), saving = ref(false)
const requestId = crypto.randomUUID()
async function save() {
  if (saving.value) return
  if (quantity.value === undefined || !Number.isSafeInteger(quantity.value) || quantity.value > props.ticket.quantity || quantity.value < 1) { error.value = '请输入不超过票面数量的正整数'; return }
  if (quantity.value !== props.ticket.quantity && !note.value.trim()) { error.value = '修改到料数量后必须填写备注'; return }
  saving.value = true
  try {
    const url = props.ticket.action === 'cleanup_receive' ? `/production-plans/handoffs/${props.ticket.id}/cleanup-receipt` : props.qc ? `/departments/qc/handoffs/${props.ticket.id}/receive` : `/departments/warehouse/frozen-transfers/${props.ticket.source_record_id}/receipt`
    await service.post(url, {
      quantity: quantity.value, note: note.value.trim(), request_id: requestId,
    })
    ElMessage.success('已登记到料'); emit('saved'); emit('close')
  } catch (cause) { error.value = getApiErrorDetail(cause)?.message || '登记失败' }
  finally { saving.value = false }
}
</script>
<template>
  <ElDialog ref="modalDialog" class="handoff-document-dialog" :model-value="true" title="物料交接单" width="min(760px, 96vw)" align-center
    :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @closed="emit('close')">
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ActualReceiptSheet :ticket="ticket" v-model:quantity="quantity" v-model:note="note" :disabled="saving" />
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">关闭</ElButton><ElButton type="primary" :loading="saving" @click="save">登记到料</ElButton></template>
  </ElDialog>
</template>
