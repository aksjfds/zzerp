<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import type { CustomerOrder, OrderProduct } from '@/features/customer-orders'
import { savePlan } from '../api/plans'

const props = defineProps<{ order: CustomerOrder; products: OrderProduct[] }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const planNo = ref('')
const items = ref(props.products.map(product => ({ ...product, planQuantity: 1 })))
const saving = ref(false)
const error = ref('')
let active = true

async function save() {
  if (saving.value) return
  if (!items.value.length || items.value.some(item => !Number.isInteger(item.planQuantity)
    || item.planQuantity < 1 || item.planQuantity > 2147483647)) {
    error.value = '请为每个产品填写有效的正整数计划数'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const plan = await savePlan({
      kind: 'order', customer_order_id: props.order.id,
      plan_no: planNo.value.trim(),
      items: items.value.map(item => ({ product_id: item.product_id, plan_quantity: item.planQuantity })),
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
  <ElDialog :model-value="true" title="创建生产计划" width="min(640px, 94vw)" align-center
    :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @close="emit('close')">
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="计划号"><ElInput v-model="planNo" placeholder="留空则自动生成" maxlength="200" clearable /></ElFormItem>
      <ElFormItem v-for="item in items" :key="item.product_id" :label="`${item.factory_code} · ${item.product_name} · 计划数`" required>
        <span class="product-version">{{ item.version_value }}</span>
        <ElInputNumber v-model="item.planQuantity" :min="1" :max="2147483647" :precision="0" :aria-label="`${item.product_name}计划数`" />
      </ElFormItem>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="save">创建计划</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.product-version { width: 180px; margin-right: 12px; }
</style>
