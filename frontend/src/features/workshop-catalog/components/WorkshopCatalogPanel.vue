<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { queryProductionWorkshops, type ProductionWorkshop } from '@/features/production-departments'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorDetail } from '@/api/request'
import { queryWorkshopRecords, saveWorkshopRecord, type CatalogKind, type WorkshopRecord } from '../api'
const auth = useAuthStore()
const canManage = localComputed(() => auth.hasPermission(`grinding:${kind.value}:manage`))
const kind = ref<CatalogKind>(auth.hasPermission('grinding:workers:manage') ? 'workers' : 'processes'), rows = ref<WorkshopRecord[]>([]), keyword = ref(''), page = ref(1), total = ref(0)
const loading = ref(false), saving = ref(false), error = ref(''), saveError = ref(''), editing = ref(false)
const workshops = ref<ProductionWorkshop[]>([]), workshop = ref<string>()
const recordId = ref<number>(), name = ref(''), enabled = ref(true)
let active = true, sequence = 0
async function load() {
  const current = ++sequence; loading.value = true; error.value = ''
  try { const [result, choices] = await Promise.all([queryWorkshopRecords(kind.value, page.value, ''), queryProductionWorkshops()]); if (!active || current !== sequence) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 20) { page.value = Math.max(1, Math.ceil(result.total / 20)); await load(); return }
    workshops.value = choices; loadedKind.value = kind.value; rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === sequence) error.value = getApiErrorDetail(cause)?.message || '档案加载失败' }
  finally { if (active && current === sequence) loading.value = false }
}
function resetSearch() { keyword.value = ''; search() }
function search() { page.value = 1; void load() }
function open(row?: WorkshopRecord) { recordId.value = row?.id; workshop.value = row?.workshop_code ?? (workshops.value.length === 1 ? workshops.value[0]?.code : undefined); name.value = row?.name || ''; enabled.value = row?.enabled ?? true; saveError.value = ''; editing.value = true }
async function save() {
  if (saving.value || !canManage.value) return
  if (!workshop.value || !name.value.trim()) { saveError.value = '请选择车间并填写名称'; return }
  saving.value = true; saveError.value = ''
  try { await saveWorkshopRecord(kind.value, { workshop_code: workshop.value, name: name.value.trim(), enabled: enabled.value }, recordId.value); if (active) { editing.value = false; ElMessage.success('档案已保存'); await load() } }
  catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '档案保存失败' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; sequence += 1 })

const loadedKind = ref<string>()
const localRows = localComputed(() => localFilter(rows.value, keyword.value, ['name', 'workshop_name'], () => kind.value === loadedKind.value))
</script>
<template>
  <DataTableCard class="catalog-panel" v-model:search="keyword" :search-maxlength="100" :search-placeholder="kind === 'workers' ? '工人' : '工艺'" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>{{ kind === 'workers' ? '工人管理' : '工艺管理' }}</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton>
<ElButton v-if="canManage" @click="open()">{{ kind === 'workers' ? '新增工人' : '新增工艺' }}</ElButton></template>

<template #before-filters>
    <ElTabs v-model="kind" @tab-change="search"><ElTabPane v-if="auth.hasPermission('grinding:workers:manage')" label="工人管理" name="workers" /><ElTabPane v-if="auth.hasPermission('grinding:processes:manage')" label="工艺管理" name="processes" /></ElTabs>

    </template>


    <ElAlert v-if="error" :title="error" type="error" :closable="false" /><ElButton v-if="error" @click="load">重新加载</ElButton>
    <ResizableTable :width-key="`grinding.catalog.${kind}`" v-loading="loading" :data="localRows" row-key="id" empty-text="暂无档案">
      <ElTableColumn prop="name" :label="kind === 'workers' ? '工人姓名' : '工艺名称'" min-width="200" />
      <ElTableColumn prop="workshop_name" label="车间／检验点" min-width="120" />
      <ElTableColumn label="状态" width="110"><template #default="{ row }"><ElTag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</ElTag></template></ElTableColumn>
      <ElTableColumn v-if="canManage" label="操作" width="110"><template #default="{ row }"><ElButton link type="primary" @click="open(row)">编辑</ElButton></template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :page-size="20" :total="total" @current-change="load" layout="prev, pager, next, total" />
    <ElDialog v-model="editing" :title="`${recordId ? '编辑' : '新增'}${kind === 'workers' ? '工人' : '工艺'}`" width="min(460px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" />
      <ElForm label-position="top" :disabled="saving" @submit.prevent="save"><ElFormItem label="车间" required><ElSelect v-model="workshop" :disabled="!!recordId" placeholder="选择车间"><ElOption v-for="item in workshops" :key="item.code" :value="item.code" :label="item.name" /></ElSelect></ElFormItem><ElFormItem label="名称" required><ElInput v-model="name" maxlength="100" show-word-limit /></ElFormItem><ElFormItem label="状态"><ElSwitch v-model="enabled" active-text="启用" inactive-text="停用" /></ElFormItem></ElForm>
      <template #footer><ElButton :disabled="saving" @click="editing = false">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">保存</ElButton></template>
    </ElDialog>

</DataTableCard>
</template>
<style scoped>

.el-pagination { margin-top: 24px; max-width: 100%; overflow-x: auto; }

</style>
