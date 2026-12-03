<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import type { CustomerOrder } from '@/features/customer-orders'
import { savePlan } from '../api/plans'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ order: CustomerOrder }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const planNo = ref('')
const items = ref(props.order.items.map(product => ({
  ...product,
  planQuantity: undefined as number | null | undefined,
})))
const saving = ref(false)
const error = ref('')
let active = true

async function save() {
  if (saving.value) return
  const planItems = items.value.flatMap(item => item.planQuantity == null ? [] : [
    { product_id: item.product_id, plan_quantity: item.planQuantity },
  ])
  if (!planItems.length || planItems.some(item => !Number.isInteger(item.plan_quantity)
    || item.plan_quantity < 1 || item.plan_quantity > 2147483647)) {
    error.value = '请至少为一个产品填写有效的正整数计划数'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const plan = await savePlan({
      kind: 'order', customer_order_id: props.order.id,
      plan_no: planNo.value.trim(),
      items: planItems,
    })
    if (!active) return
    ElMessage.success(`生产计划 ${plan.plan_no} 已创建`)
    emit('saved')
  } catch (cause) {
    if (active) error.value = getApiErrorDetail(cause)?.message || '生产计划创建失败'
  } finally {
    if (active) saving.value = false
  }
}

onBeforeUnmount(() => { active = false })
</script>

<template>
  <ElDialog ref="modalDialog" :model-value="true" title="创建生产计划" width="min(640px, 94vw)" align-center
    :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @closed="emit('close')">
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="订单号">{{ order.order_no }}</ElFormItem>
      <ElFormItem label="计划号"><ElInput v-model="planNo" placeholder="留空则自动生成" maxlength="200" clearable /></ElFormItem>
      <p class="quantity-hint">填写要排产产品的计划数，留空的产品不纳入计划。</p>
      <ElFormItem v-for="item in items" :key="item.product_id"
        :label="`${item.factory_code} · ${item.product_name} · ${item.version_value}`">
        <ElInputNumber v-model="item.planQuantity" :min="1" :max="2147483647" :precision="0"
          :value-on-clear="null" placeholder="计划数" :aria-label="`${item.product_name}计划数`" />
      </ElFormItem>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="save">创建计划</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.quantity-hint { margin: 0 0 12px; color: var(--erp-text-secondary); }
</style>
