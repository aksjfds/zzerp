import type LogicFlow from '@logicflow/core'
import type { ProductionDepartment } from '@/features/production-departments'
import { processFlowDisplayLabel } from '@/shared/process-flow/appearance'

const departmentOrder = ['stamp', 'purchase', 'cnc', 'grinding', 'vibration', 'assembly', 'laser', 'outsource', 'finished', 'qc', 'warehouse']

export function orderedProcessDepartments(departments: ProductionDepartment[]) {
  const byCode = new Map(departments.map(department => [department.code, department]))
  return departmentOrder.flatMap(code => {
    const department = byCode.get(code)
    if (!department) return []
    return [department]
  })
}

export function processDepartmentNodeConfig(department: ProductionDepartment): LogicFlow.NodeConfig {
  return {
    type: 'department', x: 0, y: 0, text: processDepartmentLabel(department), properties: {
      departmentCode: department.code,
      ...(department.code === 'warehouse' ? { qcWarehouse: true } : {}),
    },
  }
}

export function processDepartmentLabel(department: ProductionDepartment) {
  return processFlowDisplayLabel(department.name, undefined, department.code, department.code === 'warehouse')
}

export function departmentShortcutKey(department: ProductionDepartment, index: number) {
  if (department.code === 'qc') return 'q'
  if (department.code === 'warehouse') return 'a'
  return index === 9 ? '0' : String(index + 1)
}
