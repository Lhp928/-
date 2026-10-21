import { createRouter, createWebHistory } from 'vue-router'
import AppLayout from '@/layouts/AppLayout.vue'
import ItemsWorkspace from '@/views/ItemsWorkspace.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/items' },
    {
      path: '/',
      component: AppLayout,
      children: [
        { path: 'items', name: 'items', component: ItemsWorkspace },
        { path: 'items/:id', name: 'item', component: ItemsWorkspace },
      ],
    },
  ],
})

export default router