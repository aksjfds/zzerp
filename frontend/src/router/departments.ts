import type { RouteRecordRaw } from 'vue-router'
import { DEPARTMENT_WORK_ORDER_VIEW, PLAN_PERMISSIONS } from '@/permission/constants'

const views = {
  stamp: () => import('@/features/department-stamp').then(module => module.DepartmentView),
  cnc: () => import('@/features/department-cnc').then(module => module.DepartmentView),
  grinding: () => import('@/features/department-grinding').then(module => module.DepartmentView),
  outsource: () => import('@/features/department-outsource').then(module => module.DepartmentView),
  vibration: () => import('@/features/department-vibration').then(module => module.DepartmentView),
  laser: () => import('@/features/department-laser').then(module => module.DepartmentView),
  assembly: () => import('@/features/department-assembly').then(module => module.DepartmentView),
  qc: () => import('@/features/department-qc').then(module => module.DepartmentView),
  warehouse: () => import('@/features/department-warehouse').then(module => module.DepartmentView),
}

const workOrderRoutes: RouteRecordRaw[] = Object.entries(views).map(([code, component]) => ({
  path: `/departments/${code}/work-orders`,
  name: `department-${code}`,
  component,
  meta: { departmentCode: code, requiresAuth: true, permissions: [PLAN_PERMISSIONS.view, DEPARTMENT_WORK_ORDER_VIEW] },
}))


export const departmentRoutes: RouteRecordRaw[] = [
  ...workOrderRoutes,
  ...Object.keys(views).filter(code => code !== 'warehouse').map(code => ({
    path: `/departments/${code}/reports`,
    name: `department-${code}-reports`,
    component: () => import('@/features/production-plans').then(module => module.DepartmentReportsView),
    props: { departmentCode: code },
    meta: { departmentCode: code, requiresAuth: true, permissions: [PLAN_PERMISSIONS.view, DEPARTMENT_WORK_ORDER_VIEW] },
  })),
]
