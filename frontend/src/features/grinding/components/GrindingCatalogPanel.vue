<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { getApiErrorDetail } from '@/api/request'
import { queryGrindingRecords, saveGrindingRecord, type CatalogKind, type GrindingRecord } from '../api'
const auth = useAuthStore()
const canManage = auth.user?.department_code === 'grinding' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)
const kind = ref<CatalogKind>('workers'), rows = ref<GrindingRecord[]>([]), keyword = ref(''), page = ref(1), total = ref(0)
const loading = ref(false), saving = ref(false), error = ref(''), saveError = ref(''), editing = ref(false)
const recordId = ref<number>(), name = ref(''), enabled = ref(true)
let active = true, sequence = 0
async function load() {
  const current = ++sequence; loading.value = true; error.value = ''
  try { const result = await queryGrindingRecords(kind.value, page.value, keyword.value.trim()); if (!active || current !== sequence) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 20) { page.value = Math.max(1, Math.ceil(result.total / 20)); await load(); return }
    rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === sequence) error.value = getApiErrorDetail(cause)?.message || '档案加载失败' }
  finally { if (active && current === sequence) loading.value = false }
}
function resetSearch() { keyword.value = ''; search() }
function search() { page.value = 1; void load() }
function changeKind() { rows.value = []; keyword.value = ''; search() }
function open(row?: GrindingRecord) { recordId.value = row?.id; name.value = row?.name || ''; enabled.value = row?.enabled ?? true; saveError.value = ''; editing.value = true }
async function save() {
  if (saving.value || !canManage) return
  if (!name.value.trim()) { saveError.value = '请填写名称'; return }
  saving.value = true; saveError.value = ''
  try { await saveGrindingRecord(kind.value, { name: name.value.trim(), enabled: enabled.value }, recordId.value); if (active) { editing.value = false; ElMessage.success('档案已保存'); await load() } }
  catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '档案保存失败' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; sequence += 1 })
</script>
<template>
  <DataTableCard class="catalog-panel">
<template #title>{{ kind === 'workers' ? '工人管理' : '工艺管理' }}</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton>
<ElButton v-if="canManage" @click="open()">{{ kind === 'workers' ? '新增工人' : '新增工艺' }}</ElButton></template>

<template #before-filters>
    <ElTabs v-model="kind" @tab-change="changeKind"><ElTabPane label="工人管理" name="workers" /><ElTabPane label="工艺管理" name="processes" /></ElTabs>

    </template>
<template #filters><SearchFilters @submit.prevent="search"><ElFormItem><ElInput aria-label="关键词" v-model="keyword" clearable maxlength="100" :placeholder="kind === 'workers' ? '工人' : '工艺'" /></ElFormItem><ElFormItem class="search-actions"><ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton><ElButton @click="resetSearch">重置</ElButton></ElFormItem></SearchFilters></template>

    <ElAlert v-if="error" :title="error" type="error" :closable="false" /><ElButton v-if="error" @click="load">重新加载</ElButton>
    <ElTable v-else v-loading="loading" :data="rows" row-key="id" empty-text="暂无档案">
      <ElTableColumn prop="name" :label="kind === 'workers' ? '工人姓名' : '工艺名称'" min-width="200" />
      <ElTableColumn label="状态" width="110"><template #default="{ row }"><ElTag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</ElTag></template></ElTableColumn>
      <ElTableColumn v-if="canManage" label="操作" width="110"><template #default="{ row }"><ElButton link type="primary" @click="open(row)">编辑</ElButton></template></ElTableColumn>
    </ElTable>
    <ElPagination v-model:current-page="page" :page-size="20" :total="total" layout="prev, pager, next, total" @current-change="load" />
    <ElDialog v-model="editing" :title="`${recordId ? '编辑' : '新增'}${kind === 'workers' ? '工人' : '工艺'}`" width="min(460px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" />
      <ElForm label-position="top" :disabled="saving" @submit.prevent="save"><ElFormItem label="名称" required><ElInput v-model="name" maxlength="100" show-word-limit /></ElFormItem><ElFormItem label="状态"><ElSwitch v-model="enabled" active-text="启用" inactive-text="停用" /></ElFormItem></ElForm>
      <template #footer><ElButton :disabled="saving" @click="editing = false">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">保存</ElButton></template>
    </ElDialog>

</DataTableCard>
</template>
<style scoped>

.el-pagination { margin-top: 24px; max-width: 100%; overflow-x: auto; }

</style>
