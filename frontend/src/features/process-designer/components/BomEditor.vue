<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useCompactViewport } from '@/shared/layout/useCompactViewport'

import { computed, watch } from 'vue'
import { nextPartNumber, splitPartNumber } from '../domain/bomNumbers'
import type { BomItem } from '../domain/types'

const compact = useCompactViewport()
const props = defineProps<{
  modelValue: BomItem[]
  factoryCode: string
  productName: string
  versionValue: string
  readonly?: boolean
  canSave?: boolean
  dirty?: boolean
  saving?: boolean
}>()
const emit = defineEmits<{
  'update:modelValue': [value: BomItem[]]
  save: []
}>()
const factoryPrefix = computed(() => props.factoryCode.trim() ? `${props.factoryCode.trim()}-` : '')

function partPrefix(partNo: string) {
  return partNo.trim() ? splitPartNumber(partNo).prefix : factoryPrefix.value
}

function update(index: number, field: keyof BomItem, value: string | number | undefined) {
  if (props.readonly || props.saving) return
  const rows = props.modelValue.map((item) => ({ ...item }))
  const row = rows[index]
  if (!row) return
  Object.assign(row, { [field]: field === 'pcs' ? (value ?? 1) : value })
  emit('update:modelValue', rows)
}

function updatePartSuffix(index: number, value: string) {
  const row = props.modelValue[index]
  if (!row) return
  const prefix = partPrefix(row.part_no) || factoryPrefix.value
  const suffix = value.startsWith(prefix) ? value.slice(prefix.length) : value
  if (prefix && /^\d*$/.test(suffix)) update(index, 'part_no', prefix + suffix)
}

function addRow() {
  if (props.readonly || props.saving) return
  const partNo = nextPartNumber(props.factoryCode, props.modelValue)
  emit('update:modelValue', [
    ...props.modelValue,
    { part_name: '', part_no: partNo, pcs: 1, remark: '' },
  ])
}

function removeRow(index: number) {
  if (props.readonly || props.saving) return
  emit('update:modelValue', props.modelValue.filter((_, itemIndex) => itemIndex !== index))
}

watch(factoryPrefix, (prefix) => {
  if (props.readonly || !prefix) return
  const rows = props.modelValue.map(item => ({ ...item }))
  const unsaved = rows.filter(row => row.id === undefined)
  for (const row of unsaved) {
    const { suffix } = splitPartNumber(row.part_no)
    if (row.part_no.trim() && /^\d*$/.test(suffix)) row.part_no = prefix + suffix
  }
  for (const row of unsaved.filter(row => !row.part_no.trim())) {
    row.part_no = nextPartNumber(props.factoryCode, rows)
  }
  if (rows.some((row, index) => row.part_no !== props.modelValue[index]?.part_no)) emit('update:modelValue', rows)
}, { immediate: true })

function fieldError(index: number, field: 'part_name' | 'part_no' | 'pcs') {
  const item = props.modelValue[index]
  if (!item) return '必填'
  if (field === 'pcs') return item.pcs > 0 ? '' : '必须大于 0'
  if (!item[field].trim()) return '必填'
  if (field === 'part_no' && !splitPartNumber(item.part_no).suffix) return '请填写尾号'
  if (
    field === 'part_no'
    && props.modelValue.some((row, rowIndex) =>
      rowIndex !== index && row.part_no.trim() === item.part_no.trim(),
    )
  ) return '配件编号重复'
  return ''
}
function bomIdentity(row: BomItem) { return { ...row, factory_code: props.factoryCode, product_name: props.productName, version_value: props.versionValue } }
</script>

<template>
  <section class="bom-editor">
    <div class="section-heading" :class="{ 'is-editing': !readonly }">
      <div>
        <h2>配件BOM</h2>

      </div>
      <slot v-if="readonly" name="view-actions" />
      <div v-if="!readonly" class="heading-actions">
        <ElButton plain :disabled="saving" @click="addRow">新增配件</ElButton>
        <ElButton
          v-if="canSave"
          type="primary"
          :disabled="!dirty"
          :loading="saving"
          @click="emit('save')"
        >保存</ElButton>
        <slot name="edit-actions" />
      </div>
    </div>
    <ResizableTable width-key="engineering.bom-editor" :data="modelValue" :empty-text="readonly ? '当前版本暂无配件' : '请新增至少一条配件'">
      <ElTableColumn v-if="readonly" v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(bomIdentity(materialRow))[field.key] }}
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!readonly" label="厂编" min-width="170">
        <template #default="{ row, $index }">
          <ElFormItem class="prefixed-field" :error="fieldError($index, 'part_no')">
            <ElInput
              :model-value="splitPartNumber(row.part_no).suffix"
              :disabled="saving || !factoryPrefix"
              :placeholder="factoryPrefix ? '01' : '先填写产品厂编'"
              inputmode="numeric"
              :aria-label="`第 ${$index + 1} 行配件厂编尾号`"
              @update:model-value="updatePartSuffix($index, $event)"
            >
              <template v-if="partPrefix(row.part_no)" #prefix>
                <span class="input-prefix" :title="partPrefix(row.part_no)">{{ partPrefix(row.part_no) }}</span>
              </template>
            </ElInput>
          </ElFormItem>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!readonly" label="配件" min-width="260">
        <template #default="{ row, $index }">
          <span v-if="readonly" class="readonly-value">{{ row.part_name }}</span>
          <ElFormItem v-else class="prefixed-field" :error="fieldError($index, 'part_name')">
            <ElInput
              :model-value="row.part_name"
              :disabled="saving"
              placeholder="例如：主体"
              :aria-label="`第 ${$index + 1} 行配件名称`"
              @update:model-value="update($index, 'part_name', $event)"
            >
              <template v-if="productName" #prefix>
                <span class="input-prefix" :title="productName">{{ productName }}-</span>
              </template>
            </ElInput>
          </ElFormItem>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!readonly" label="版本" width="90" show-overflow-tooltip><template #default>{{ versionValue || '—' }}</template></ElTableColumn>
      <ElTableColumn label="用量" width="140">
        <template #default="{ row, $index }">
          <span v-if="readonly" class="readonly-value numeric">{{ row.pcs }}</span>
          <ElFormItem v-else :error="fieldError($index, 'pcs')">
            <ElInputNumber
              :model-value="row.pcs"
              :disabled="saving"
              :min="1"
              :step="1"
              :precision="0"
              :aria-label="`第 ${$index + 1} 行用量`"
              @update:model-value="update($index, 'pcs', $event)"
            />
          </ElFormItem>
        </template>
      </ElTableColumn>
      <ElTableColumn label="备注" min-width="180">
        <template #default="{ row, $index }">
          <span v-if="readonly" class="readonly-value">{{ row.remark || '—' }}</span>
          <ElInput
            v-else
            :model-value="row.remark"
            :disabled="saving"
            placeholder="可为空"
            :aria-label="`第 ${$index + 1} 行备注`"
            @update:model-value="update($index, 'remark', $event)"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!readonly" label="操作" width="84" :fixed="compact ? false : 'right'">
        <template #default="{ $index }">
          <ElPopconfirm title="确定删除这条 BOM 配件吗？" @confirm="removeRow($index)">
            <template #reference><ElButton type="danger" link :disabled="saving">删除</ElButton></template>
          </ElPopconfirm>
        </template>
      </ElTableColumn>
    </ResizableTable>
  </section>
</template>

<style scoped>
.prefixed-field :deep(.el-input__prefix) { max-width: 45%; }
.prefixed-field :deep(.el-input__prefix-inner) { min-width: 0; }
.input-prefix { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }

.section-heading { display: flex; align-items: center; justify-content: space-between; gap: 24px; margin-bottom: 16px; }
.heading-actions { display: flex; align-items: center; flex: none; gap: 8px; }
.heading-actions :deep(.el-button + .el-button) { margin-left: 0; }
h2 { margin: 0 0 5px; font-size: 20px; }
p { margin: 0; color: var(--el-text-color-secondary); font-size: 14px; }
.bom-editor :deep(.el-form-item:has(.el-form-item__error)) { padding-block: 20px; }
.bom-editor :deep(.el-input-number) { width: 100%; }
.readonly-value { color: var(--erp-text); overflow-wrap: anywhere; }
.numeric { font-variant-numeric: tabular-nums; }
@media (max-width: 600px) {
  .section-heading.is-editing { align-items: flex-start; flex-direction: column; gap: 10px; }
  .heading-actions { display: grid; width: 100%; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .heading-actions :deep(.el-button) { width: 100%; margin: 0; }
}
</style>
