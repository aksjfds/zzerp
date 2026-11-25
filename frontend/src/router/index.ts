import { createRouter, createWebHistory } from 'vue-router'
import { departmentRoutes } from './departments'
import { setupRouterGuard } from '@/permission/guard'
import { PLAN_PERMISSIONS, PRODUCT_PERMISSIONS } from '@/permission/constants'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/login' },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
    },
    {
      path: '/forbidden',
      name: 'forbidden',
      component: () => import('@/views/ForbiddenView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/production-plans',
      name: 'production-plans',
      component: () => import('@/features/production-plans/views/ProductionPlansView.vue'),
      meta: { requiresAuth: true, permissions: [PLAN_PERMISSIONS.view] },
    },
    {
      path: '/department-work-orders',
      name: 'department-work-orders',
      component: () => import('@/features/production-plans').then(module => module.ProductionProgressView),
      meta: { requiresAuth: true, permissions: [PLAN_PERMISSIONS.view] },
    },
    {
      path: '/sales-shipments',
      name: 'sales-shipments',
      component: () => import('@/features/sales-shipments').then(module => module.SalesShipmentsView),
      meta: { requiresAuth: true, permissions: [PLAN_PERMISSIONS.view] },
    },
    ...departmentRoutes,
    { path: '/departments/:departmentCode/work-orders', redirect: '/forbidden' },
    {
      path: '/products',
      name: 'engineering-products',
      component: () => import('@/features/process-designer/views/EngineeringProductsView.vue'),
      meta: { requiresAuth: true, permissions: [PRODUCT_PERMISSIONS.view] },
    },
    {
      path: '/products/new',
      name: 'engineering-product-create',
      component: () => import('@/features/process-designer/views/EngineeringProductEditorView.vue'),
      meta: { requiresAuth: true, permissions: [PRODUCT_PERMISSIONS.add] },
    },
    {
      path: '/products/:productId(\\d+)',
      name: 'engineering-product-edit',
      component: () => import('@/features/process-designer/views/EngineeringProductEditorView.vue'),
      meta: { requiresAuth: true, permissions: [PRODUCT_PERMISSIONS.view] },
    },
  ],
})

setupRouterGuard(router)

export default router
