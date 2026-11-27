import type { DepartmentWorkOrder } from '../api/plans'

export function quantityPercentage(quantity: string, target: number): number {
  const count = BigInt(quantity), goal = BigInt(target)
  if (goal <= 0n) return 0
  const bounded = count < 0n ? 0n : count > goal ? goal : count
  return Number(bounded * 10000n / goal) / 100
}

export function workOrderProgress(order: DepartmentWorkOrder) {
  const incoming = order.department_code === 'finished' || order.department_code === 'warehouse'
  const quality = order.requires_inspection
  const quantity = quality ? order.good_quantity : incoming ? order.received_quantity : order.issued_quantity
  const label = quality ? '合格' : order.department_code === 'finished' ? '入仓' : incoming ? '入库' : '出料'
  const percentage = quantityPercentage(quantity, order.plan_quantity)
  const hasRecords = quantity !== '0' || order.received_quantity !== '0'
  const tone = percentage >= 100 ? 'complete' : hasRecords ? 'active' : 'pending'
  const status = tone === 'complete' ? '达到目标' : !hasRecords ? '未登记' : quality ? '已有质检' : incoming ? '已有入库' : '已有到出料'
  return { quantity, label, percentage, tone, status }
}
