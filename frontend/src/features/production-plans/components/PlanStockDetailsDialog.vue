<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryPlanStockDetails, type PlanStockDetails } from '../api/stock-details'

const props = defineProps<{ planId: number; orderNo: string }>()
const emit = defineEmits<{ close: [] }>()
const tab = ref('finished')
const page = ref(1)
const data = ref<PlanStockDetails>()
const loading = ref(false)
const error = ref('')
let request: AbortController | undefined

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await queryPlanStockDetails(props.planId, page.value, current.signal)
    if (current.signal.aborted) return
    const lastPage = Math.max(1, Math.ceil(result.material_total / 30))
    if (page.value > lastPage) {
      page.value = lastPage
      await load()
      return
    }
    data.value = result
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '库存明细加载失败'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <ElDialog :model-value="true" :title="`库存抵扣详情 · ${orderNo}`" width="min(900px, 94vw)" align-center @close="emit('close')">
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <div class="stock-details" v-loading="loading">
      <ElTabs v-if="data && !error" v-model="tab">
        <ElTabPane label="成品抵扣" name="finished">
          <ElEmpty v-if="!data.finished.length" description="此订单未填写成品库存抵扣" :image-size="56" />
          <section v-for="item in data.finished" :key="item.product_id" class="finished-item">
            <header><strong>{{ item.product }} · {{ item.version }}</strong><span>订单抵扣 {{ item.requested_quantity }} 件</span></header>
            <ElTable v-if="item.lots.length" :data="item.lots" row-key="lot_id" size="small">
              <ElTableColumn label="库存批次" prop="lot_id" min-width="110" />
              <ElTableColumn label="到料日期" prop="arrival_date" min-width="110" />
              <ElTableColumn label="原占用" prop="reserved_quantity" min-width="85" align="right" />
              <ElTableColumn label="已出库" prop="shipped_quantity" min-width="85" align="right" />
              <ElTableColumn label="当前锁定" prop="locked_quantity" min-width="90" align="right" />
              <ElTableColumn label="已释放" prop="released_quantity" min-width="85" align="right" />
            </ElTable>
            <div v-else class="muted">未锁定库存批次</div>
          </section>
        </ElTabPane>
        <ElTabPane label="配件/装配体" name="materials">
          <h3 class="stock-subtitle">批次锁定</h3>
          <ElTable :data="data.material_locks" row-key="assignment_id" empty-text="未锁定配件或装配体库存" max-height="330">
            <ElTableColumn label="划拨" prop="assignment_id" width="75" />
            <ElTableColumn label="产品" prop="product" min-width="145" />
            <ElTableColumn label="配件/装配体" prop="material" min-width="130" />
            <ElTableColumn label="批次" prop="lot_id" min-width="76" />
            <ElTableColumn label="原占用" prop="reserved_quantity" min-width="80" align="right" />
            <ElTableColumn label="已用锁定" prop="used_quantity" min-width="90" align="right" />
            <ElTableColumn label="当前锁定" prop="locked_quantity" min-width="90" align="right" />
            <ElTableColumn label="已释放" prop="released_quantity" min-width="80" align="right" />
          </ElTable>
          <h3 class="stock-subtitle">仓库出料记录</h3>
          <ElTable :data="data.material_uses" row-key="allocation_id" empty-text="暂无仓库库存用料">
            <ElTableColumn label="产品" prop="product" min-width="155" />
            <ElTableColumn label="配件/装配体" prop="material" min-width="140" />
            <ElTableColumn label="库存批次" prop="lot_id" min-width="105" />
            <ElTableColumn label="用量" prop="quantity" min-width="90" align="right" />
            <ElTableColumn label="去向" min-width="110"><template #default="{ row }">{{ row.target_department || '—' }}</template></ElTableColumn>
          </ElTable>
          <ElPagination v-if="data.material_total > 30" v-model:current-page="page" :total="data.material_total"
            :page-size="30" layout="prev, pager, next, total" @current-change="load" />
        </ElTabPane>
      </ElTabs>
    </div>
    <template #footer><ElButton @click="emit('close')">关闭</ElButton></template>
  </ElDialog>
</template>

<style scoped>
.stock-details { min-height: 100px; }
.finished-item { padding: 12px 0; }
.finished-item + .finished-item { border-top: 1px solid var(--erp-border); }
.finished-item header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.finished-item header span, .muted { color: var(--erp-text-secondary); }
.stock-subtitle { margin: 12px 0 8px; font-size: 14px; }
.el-pagination { margin-top: 12px; }
</style>
