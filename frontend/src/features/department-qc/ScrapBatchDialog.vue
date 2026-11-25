<script setup lang="ts">
import { computed, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import { issueScrapBatch, type QcMaterial, type ScrapBatch } from './api'

const props = defineProps<{ materials: QcMaterial[] }>()
const emit = defineEmits<{ close: []; saved: [] }>()
function limit(row: QcMaterial) { return Math.min(Number(row.available_scrap), Number.MAX_SAFE_INTEGER) }
const amounts = ref<Record<number, number | undefined>>(
  Object.fromEntries(props.materials.map(row => [row.order.id, limit(row)])),
)
const note = ref('')
const saving = ref(false)
const error = ref('')
let pending: { signature: string; payload: ScrapBatch } | undefined
const ready = computed(() => props.materials.length > 0 && props.materials.length <= 100
  && props.materials.every(row => {
    const quantity = amounts.value[row.order.id]
    return quantity !== undefined && Number.isSafeInteger(quantity) && quantity > 0 && quantity <= limit(row)
  }))

async function save() {
  if (saving.value || !ready.value) return
  const items = props.materials.map(row => ({ order_id: row.order.id, quantity: amounts.value[row.order.id]! }))
  const remark = note.value.trim()
  const signature = JSON.stringify({ items, note: remark })
  if (!pending || pending.signature !== signature) {
    pending = { signature, payload: { note: remark, items: items.map(row => ({ ...row, request_id: crypto.randomUUID() })) } }
  }
  saving.value = true
  error.value = ''
  try {
    await issueScrapBatch(pending.payload)
    emit('saved')
  } catch (cause) {
    error.value = getApiErrorDetail(cause)?.message || '统一出料失败，请重试'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <ElDialog :model-value="true" title="统一报废出料 · 报废仓" width="min(820px, 94vw)" align-center
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @close="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <ElTable :data="materials" max-height="420">
      <ElTableColumn label="产品" min-width="150"><template #default="{ row }">{{ row.order.factory_code }} · {{ row.order.product_name }}</template></ElTableColumn>
      <ElTableColumn label="配件/装配体" prop="order.part_name" min-width="120" />
      <ElTableColumn label="订单号" prop="order.order_no" min-width="120" />
      <ElTableColumn label="可出报废" prop="available_scrap" min-width="100" align="right" />
      <ElTableColumn label="出料数量" min-width="150">
        <template #default="{ row }"><ElInputNumber v-model="amounts[row.order.id]" :disabled="saving"
          :min="1" :max="limit(row)" :precision="0" :aria-label="`${row.order.order_no} ${row.order.part_name}出料数量`" /></template>
      </ElTableColumn>
    </ElTable>
    <ElForm label-position="top" class="batch-note" :disabled="saving">
      <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="2" maxlength="1000" /></ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!ready" @click="save">创建报废交接票</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.batch-note { margin-top: 16px; }
</style>
