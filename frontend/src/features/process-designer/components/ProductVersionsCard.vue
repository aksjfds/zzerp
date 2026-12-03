<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { formatTimeCell } from '@/shared/format/dateTime'
import { productVersionStatusLabels, type ManagedProductVersion, type ProductVersionAction } from '../domain/types'

const props = defineProps<{
  versions: ManagedProductVersion[]
  selected?: number
  busy: boolean
  canCreate: boolean
  canPublish: boolean
  canDisable: boolean
  createVersion: (name: string, source: number, note: string) => Promise<boolean>
}>()
const emit = defineEmits<{ select: [version: number]; state: [version: number, action: ProductVersionAction] }>()
const creating = ref(false)
const submitting = ref(false)
const draft = reactive({ name: '', source: undefined as number | undefined, note: '' })
const referenceVersion = ref<number>()
const reference = computed(() => props.versions.find(version => version.version === referenceVersion.value))
const names = computed(() => new Map(props.versions.map(version => [version.version, version.value])))
const planStatuses = { draft: '草稿', confirmed: '已确认', completed: '已完成', cancelled: '已取消' }

function openCreate() {
  Object.assign(draft, { name: '', source: props.selected, note: '' })
  creating.value = true
}

async function create() {
  if (submitting.value || props.busy || !draft.name.trim() || draft.source === undefined) return
  submitting.value = true
  try {
    if (await props.createVersion(draft.name.trim(), draft.source, draft.note.trim())) creating.value = false
  } finally { submitting.value = false }
}

async function confirmState(version: ManagedProductVersion, action: ProductVersionAction) {
  if (props.busy) return
  const publish = action === 'publish'
  try {
    await ElMessageBox.confirm(
      publish ? `发布「${version.value}」后，业务可选择此版本，版本设计将锁定。`
        : `停用「${version.value}」后，新订单和备料计划将无法选择此版本，已有订单可继续使用。`,
      publish ? '发布版本' : '停用版本',
      { type: 'warning', confirmButtonText: publish ? '确认发布' : '确认停用', cancelButtonText: '取消' },
    )
  } catch { return }
  emit('state', version.version, action)
}
</script>

<template>
  <DataTableCard class="versions-card">
    <template #title>版本管理</template>
    <template v-if="canCreate" #actions>
      <ElButton type="primary" :disabled="busy || !versions.length" @click="openCreate">新增版本</ElButton>
    </template>
    <ResizableTable width-key="engineering.versions" :data="versions" row-key="version">
      <ElTableColumn prop="value" label="版本" min-width="110">
        <template #default="{ row }">
          <strong v-if="row.version === selected">{{ row.value }}</strong>
          <span v-else>{{ row.value }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="92">
        <template #default="{ row }">
          <ElTag :type="row.status === 'published' ? 'success' : row.status === 'draft' ? 'warning' : 'info'">
            {{ productVersionStatusLabels[(row as ManagedProductVersion).status] }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="复制来源" width="110">
        <template #default="{ row }">{{ names.get(row.source_version) || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="change_note" label="变更说明" min-width="160">
        <template #default="{ row }">{{ row.change_note || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="published_at" label="发布时间" width="155" :formatter="formatTimeCell" />
      <ElTableColumn label="计划引用" width="110">
        <template #default="{ row }">
          <ElButton v-if="row.locking_plans.length" link type="primary" @click="referenceVersion = row.version">
            {{ row.locking_plans.length }} 个计划
          </ElButton>
          <span v-else>—</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="150">
        <template #default="{ row }">
          <ElButton link type="primary" :disabled="busy || row.version === selected" @click="emit('select', row.version)">查看</ElButton>
          <ElButton v-if="canPublish && row.status === 'draft'" link type="success" :disabled="busy || !!row.locking_plans.length"
            @click="confirmState(row, 'publish')">发布</ElButton>
          <ElButton v-if="canDisable && row.status === 'published'" link type="warning" :disabled="busy"
            @click="confirmState(row, 'disable')">停用</ElButton>
        </template>
      </ElTableColumn>
    </ResizableTable>
  </DataTableCard>

  <ElDialog v-model="creating" title="新增版本" width="min(480px, 94vw)" align-center
    :close-on-click-modal="!submitting" :close-on-press-escape="!submitting" :show-close="!submitting">
    <ElForm label-position="top" :disabled="submitting" @submit.prevent="create">
      <ElFormItem label="版本" required><ElInput v-model="draft.name" maxlength="100" placeholder="如 V2、亮银" /></ElFormItem>
      <ElFormItem label="复制来源" required>
        <ElSelect v-model="draft.source" filterable placeholder="选择来源版本">
          <ElOption v-for="version in versions" :key="version.version" :label="version.value" :value="version.version" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="变更说明"><ElInput v-model="draft.note" maxlength="1000" type="textarea" :rows="3" /></ElFormItem>
      <div class="version-form-actions">
        <ElButton :disabled="submitting" @click="creating = false">取消</ElButton>
        <ElButton native-type="submit" type="primary" :loading="submitting"
          :disabled="!draft.name.trim() || draft.source === undefined || busy">创建草稿</ElButton>
      </div>
    </ElForm>
  </ElDialog>

  <ElDialog :model-value="!!reference" :title="`${reference?.value || ''} · 计划引用`" width="min(620px, 94vw)" align-center
    @update:model-value="referenceVersion = undefined">
    <ResizableTable v-if="reference" width-key="engineering.version-references" :data="reference.locking_plans" row-key="plan_no">
      <ElTableColumn prop="plan_no" label="计划号" min-width="120" />
      <ElTableColumn label="计划类型" width="110">
        <template #default="{ row }">{{ row.kind === 'stock' ? '备料计划' : '生产计划' }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="90">
        <template #default="{ row }">{{ planStatuses[row.status as keyof typeof planStatuses] }}</template>
      </ElTableColumn>
      <ElTableColumn prop="confirmed_at" label="确认时间" width="154" :formatter="formatTimeCell" />
    </ResizableTable>
  </ElDialog>
</template>

<style scoped>
.versions-card { margin-bottom: 24px; }
.version-form-actions { display: flex; justify-content: flex-end; gap: 8px; }
.version-form-actions :deep(.el-button + .el-button) { margin: 0; }
.el-select { width: 100%; }
</style>
