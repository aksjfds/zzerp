<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatBusinessDateTime, formatTimeCell } from '@/shared/format/dateTime'
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { printElement } from '@/shared/printing/printElement'
import { outsourceProcessNames, type OutsourceProcess } from '@/shared/outsourcing/processes'
import type { HandoffTicket } from '../api/plans'
import { queryOutsourceRework, dispatchOutsourceRework, returnOutsource, type OutsourceRework, type OutsourceDispatch } from '../api/outsourcing'
import ProductionDocumentSheet from '@/shared/printing/ProductionDocumentSheet.vue'
import type { DocumentScanField } from '@/shared/printing/documentScanText'

const modalDialog = ref<DialogInstance>()
const props = defineProps<{ ticket: HandoffTicket; canReturn: boolean }>()
const emit = defineEmits<{ close: []; changed: []; qcReturn: [] }>()
const data = ref<OutsourceRework>(), error = ref(''), saveError = ref(''), loading = ref(false), saving = ref(false), printing = ref(false)
const selectedVendor = ref<string>(), returning = ref<OutsourceDispatch>(), quantity = ref<number>(), note = ref('')
const auth = useAuthStore()
const sheet = ref<InstanceType<typeof ProductionDocumentSheet>>()
let active = true, revision = 0
let pending: { signature: string; requestId: string } | undefined
const vendorChoice = computed(() => data.value?.vendors.find(item => JSON.stringify([item.process, item.vendor]) === selectedVendor.value))
const limit = computed(() => !data.value ? 0 : returning.value
  ? Number(BigInt(returning.value.quantity) - BigInt(returning.value.returned_quantity))
  : Number(BigInt(data.value.quantity) - BigInt(data.value.dispatched_quantity)))
const ready = computed(() => data.value && data.value.dispatched_quantity === data.value.returned_quantity && (data.value.plan_status === 'completed' || data.value.quantity === data.value.dispatched_quantity))
const canOperate = computed(() => !loading.value && !error.value && (data.value?.plan_status === 'confirmed' || data.value?.plan_status === 'completed'))
function processName(process: OutsourceProcess) { return outsourceProcessNames[process] }
const fields = computed<[string, string | null, string?][]>(() => [
  ['产品', data.value?.product || ''], ['配件', data.value?.material || ''],
  ['原加工厂商 / 工艺', null, 'vendor'], ['退货数量', null, 'quantity'], ['备注', null, 'note'],
])
const draftFields = computed<[string, string | null][]>(() => [
  ['产品', data.value?.product || ''], ['配件', data.value?.material || ''],
  ['原加工厂商', vendorChoice.value?.vendor || ''], ['原工艺', vendorChoice.value ? processName(vendorChoice.value.process) : ''],
  ['退货数量', String(quantity.value ?? '')], ['备注', note.value.trim()],
])
const scanFields = computed<DocumentScanField[]>(() => [
  ['来源单据', props.ticket.ticket_no], ['计划号', data.value?.plan_no], ['版本', data.value?.version_value],
  ...draftFields.value,
])
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try { const result = await queryOutsourceRework(props.ticket.source_record_id!); if (!active || current !== revision) return
    data.value = result
    if (result.vendors.length === 1) selectedVendor.value = JSON.stringify([result.vendors[0]!.process, result.vendors[0]!.vendor])
    else if (!result.vendors.some(item => JSON.stringify([item.process, item.vendor]) === selectedVendor.value)) selectedVendor.value = undefined
  } catch (cause) { if (active && current === revision) { error.value = getApiErrorDetail(cause)?.message || '返修退货加载失败' } }
  finally { if (active && current === revision) loading.value = false }
}
function beginReturn(row: OutsourceDispatch) { returning.value = row; quantity.value = undefined; note.value = ''; saveError.value = ''; pending = undefined }
function validate() {
  if (!returning.value && data.value?.plan_status === 'completed') { saveError.value = '计划已完成，只能登记原有回料或转入仓库'; return false }
  if (!auth.hasPermission(returning.value ? 'outsource:repair-receive' : 'outsource:repair-send') || !canOperate.value || !Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1 || quantity.value > limit.value) { saveError.value = `请输入1至${limit.value}的整数数量`; return false }
  if (!returning.value && !vendorChoice.value) { saveError.value = '请选择原加工厂商和工艺'; return false }
  saveError.value = ''; return true
}
async function print() {
  if (!auth.hasPermission('document:print') || loading.value || saving.value || printing.value || returning.value || !sheet.value?.element || !validate()) return
  printing.value = true
  try { await printElement(sheet.value.element, '委外返修退货单') }
  catch (cause) { if (active) saveError.value = cause instanceof Error ? cause.message : '打印失败' }
  finally { if (active) printing.value = false }
}
async function save() {
  if (loading.value || saving.value || printing.value || !validate() || quantity.value === undefined) return
  const values = { quantity: quantity.value, note: note.value.trim(), dispatch_id: returning.value?.id ?? null,
    process: vendorChoice.value?.process, vendor: vendorChoice.value?.vendor }
  const signature = JSON.stringify(values)
  if (!pending || pending.signature !== signature) pending = { signature, requestId: crypto.randomUUID() }
  saving.value = true
  try {
    const input = { quantity: quantity.value, note: note.value.trim(), request_id: pending.requestId }
    if (returning.value) await returnOutsource(returning.value.id, input)
    else if (vendorChoice.value) await dispatchOutsourceRework(props.ticket.source_record_id!, { ...input, ...vendorChoice.value })
    if (!active) return
    ElMessage.success(returning.value ? '厂商返修回料已登记' : '已登记退货到原加工厂商')
    returning.value = undefined; quantity.value = undefined; note.value = ''; pending = undefined
    emit('changed'); await load()
  } catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '登记失败，请重试' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>
<template>
  <ElDialog ref="modalDialog" :model-value="true" title="委外返修退货" width="min(760px, 96vw)" align-center :close-on-click-modal="!saving && !printing" :close-on-press-escape="!saving && !printing" :show-close="!saving && !printing" @closed="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" /><ElButton v-if="error" :loading="loading" @click="load">重新加载</ElButton>
    <template v-if="data">
      <p><strong>{{ data.plan_no }}</strong> · 已接收 {{ data.quantity }} / 已退货 {{ data.dispatched_quantity }} / 已回料 {{ data.returned_quantity }}</p>
      <ElForm :disabled="saving || printing || !canOperate" @submit.prevent="save">
        <ProductionDocumentSheet v-if="!returning && limit > 0" title="委外返修退货单" number="未退货" :fields="fields" :scan-fields="scanFields">
          <template #vendor><ElSelect v-model="selectedVendor" aria-label="原加工厂商和工艺" :disabled="data.vendors.length === 1" placeholder="选择原厂商及工艺"><ElOption v-for="item in data.vendors" :key="JSON.stringify([item.process, item.vendor])" :value="JSON.stringify([item.process, item.vendor])" :label="`${item.vendor} · ${processName(item.process)}`" /></ElSelect><p v-if="!data.vendors.length">未找到此产品物料的原加工厂商记录</p></template>
          <template #quantity><ElInputNumber v-model="quantity" aria-label="退货数量" :min="1" :max="Math.max(1, limit)" :precision="0" /></template>
          <template #note><ElInput v-model="note" aria-label="退货备注" type="textarea" :rows="2" maxlength="1000" /></template>
        </ProductionDocumentSheet>
        <template v-if="returning"><p><strong>{{ returning.vendor }}</strong> · {{ processName(returning.process) }} · 待回料 {{ limit }}</p><ElFormItem label="厂商返修回料数量" required><ElInputNumber v-model="quantity" :min="1" :max="Math.max(1, limit)" :precision="0" /></ElFormItem><ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="2" maxlength="1000" /></ElFormItem></template>
      </ElForm>
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" />
      <DataTableCard embedded>
<ResizableTable width-key="outsource.rework" v-loading="loading" :data="data.dispatches" row-key="id" empty-text="尚未退货厂商">
        <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default>
          {{ materialIdentity(data)[field.key] }}
        </template>
      </ElTableColumn>
        <ElTableColumn type="expand" width="44"><template #default="{ row }"><p>{{ row.actor_username }} · {{ formatBusinessDateTime(row.created_at) }} · {{ row.note }}</p><ResizableTable width-key="outsource.rework-returns" :data="row.returns" size="small" empty-text="等待厂商返修回料"><ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default>
          {{ materialIdentity(data)[field.key] }}
        </template>
      </ElTableColumn><ElTableColumn prop="quantity" label="回料数量" width="110" /><ElTableColumn prop="actor_username" label="操作人" width="120" /><ElTableColumn sortable prop="created_at" label="时间" width="160"  :formatter="formatTimeCell" /><ElTableColumn prop="note" label="备注" min-width="120" /></ResizableTable></template></ElTableColumn>
        <ElTableColumn prop="vendor" label="原加工厂商" min-width="140" /><ElTableColumn label="工艺" width="80"><template #default="{ row }">{{ processName(row.process) }}</template></ElTableColumn><ElTableColumn prop="quantity" label="退货数量" width="110" /><ElTableColumn prop="returned_quantity" label="回料数量" width="110" /><ElTableColumn label="操作" width="120"><template #default="{ row }"><ElButton v-if="auth.hasPermission('outsource:repair-receive')" link type="primary" :disabled="saving || printing || !canOperate || BigInt(row.returned_quantity) >= BigInt(row.quantity)" @click="beginReturn(row)">登记返修回料</ElButton></template></ElTableColumn>
      </ResizableTable>
</DataTableCard>
      <div hidden><ProductionDocumentSheet ref="sheet" title="委外返修退货单" number="未退货" :fields="draftFields" :scan-fields="scanFields" /></div>
    </template>
    <template #footer><ElButton :disabled="saving || printing" :loading="loading" @click="load">刷新</ElButton><ElButton :disabled="saving || printing" @click="modalDialog?.handleClose()">关闭</ElButton><ElButton v-if="returning" :disabled="saving || printing" @click="returning = undefined; quantity = undefined; note = ''; saveError = ''">取消回料</ElButton><ElButton v-if="data && !returning && limit > 0 && auth.hasPermission(['outsource:repair-send']) && auth.hasPermission('document:print')" :loading="printing" :disabled="saving || loading || !canOperate" @click="print">打印</ElButton><ElButton v-if="data && limit > 0 && auth.hasPermission(returning ? 'outsource:repair-receive' : 'outsource:repair-send')" type="primary" :loading="saving" :disabled="printing || loading || !canOperate" @click="save">{{ returning ? '登记返修回料' : '退货到原厂商' }}</ElButton><ElButton v-if="ready && !returning && auth.hasPermission('repair:return')" type="primary" :disabled="saving || printing || loading || !canOperate || !canReturn" @click="emit('qcReturn')">{{ data?.plan_status === 'completed' ? '转入仓库' : '回交QC' }}</ElButton></template>
  </ElDialog>
</template>
