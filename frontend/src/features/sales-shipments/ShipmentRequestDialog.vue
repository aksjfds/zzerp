<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import {
  createShipment, queryShipmentItems, queryShipmentOrders, type ShipmentOrder, type ShipmentOrderItem, type ShipmentPayload,
} from './api'

const emit = defineEmits<{ close: []; saved: [] }>()
const orders = ref<ShipmentOrder[]>([])
const items = ref<ShipmentOrderItem[]>([])
const quantities = ref<Record<number, number | undefined>>({})
const planId = ref<number>()
const note = ref('')
const searching = ref(false), loading = ref(false), saving = ref(false), error = ref('')
let searchRequest: AbortController | undefined
let itemRequest: AbortController | undefined
let pending: ShipmentPayload | undefined
let signature = ''
let active = true

const remaining = (item: ShipmentOrderItem) => item.order_quantity - item.pending_quantity - item.shipped_quantity
const selected = computed(() => items.value.flatMap(item => {
  const quantity = quantities.value[item.product_id]
  return quantity ? [{ product_id: item.product_id, quantity }] : []
}))
const valid = computed(() => !!planId.value && selected.value.length > 0 && selected.value.length <= 100
  && items.value.every(item => {
    const quantity = quantities.value[item.product_id] ?? 0
    return Number.isSafeInteger(quantity) && quantity >= 0 && quantity <= remaining(item)
  }))

async function search(keyword: string) {
  searchRequest?.abort()
  const current = new AbortController()
  searchRequest = current
  searching.value = true
  error.value = ''
  try {
    const result = await queryShipmentOrders(keyword.trim(), current.signal)
    if (!current.signal.aborted) orders.value = result
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '订单加载失败'
  } finally {
    if (!current.signal.aborted) searching.value = false
  }
}

async function loadItems() {
  itemRequest?.abort()
  const current = new AbortController()
  itemRequest = current
  items.value = []
  quantities.value = {}
  error.value = ''
  loading.value = !!planId.value
  if (!planId.value) return
  try {
    const result = await queryShipmentItems(planId.value, current.signal)
    if (!current.signal.aborted) items.value = result
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '订单产品加载失败'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}

async function save() {
  if (saving.value || loading.value || !valid.value || !planId.value) return
  const value = { production_plan_id: planId.value, note: note.value.trim(), items: selected.value }
  const key = JSON.stringify(value)
  if (!pending || key !== signature) {
    signature = key
    pending = { ...value, request_id: crypto.randomUUID() }
  }
  saving.value = true
  error.value = ''
  try {
    await createShipment(pending)
    if (active) emit('saved')
  } catch (cause) {
    if (active) error.value = getApiErrorDetail(cause)?.message || '申请提交失败，请重试'
  } finally { saving.value = false }
}
onMounted(() => { void search('') })
onBeforeUnmount(() => { active = false; searchRequest?.abort(); itemRequest?.abort() })
</script>

<template>
  <ElDialog :model-value="true" title="申请销售出库" width="min(880px, 94vw)" align-center
    :show-close="!saving" :close-on-click-modal="false" :close-on-press-escape="!saving" @close="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="订单号" required>
        <ElSelect v-model="planId" filterable remote clearable :remote-method="search" :loading="searching"
          placeholder="搜索订单号" @change="loadItems">
          <ElOption v-for="order in orders" :key="order.id" :value="order.id" :label="order.order_no" />
        </ElSelect>
      </ElFormItem>
      <ElTable v-if="planId" v-loading="loading" :data="items" row-key="product_id" max-height="380">
        <ElTableColumn label="产品" prop="product" min-width="160" />
        <ElTableColumn label="外观" prop="version" min-width="80" />
        <ElTableColumn label="订单数量" prop="order_quantity" min-width="90" align="right" />
        <ElTableColumn label="待出库" prop="pending_quantity" min-width="85" align="right" />
        <ElTableColumn label="已出库" prop="shipped_quantity" min-width="85" align="right" />
        <ElTableColumn label="本次数量" min-width="150">
          <template #default="{ row }">
            <ElInputNumber v-model="quantities[row.product_id]" :min="0" :max="remaining(row)" :precision="0"
              :disabled="remaining(row) <= 0" :aria-label="`${row.product} 本次出库数量`" />
          </template>
        </ElTableColumn>
      </ElTable>
      <ElFormItem label="备注" class="note"><ElInput v-model="note" type="textarea" :rows="2" maxlength="1000" /></ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="emit('close')">取消</ElButton>
      <ElButton type="primary" :disabled="loading || !valid" :loading="saving" @click="save">提交仓库</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.note { margin-top: 16px; }
</style>
