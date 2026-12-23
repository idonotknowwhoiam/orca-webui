import { createRouter, createWebHistory } from 'vue-router'
import { getSession, session } from '../api/client'
import Login from '../pages/Login.vue'
import Section from '../pages/Section.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: Login },
    { path: '/', redirect: '/dashboard' },
    { path: '/dashboard', name: 'dashboard', component: Section, props: { title: 'Обзор' } },
    { path: '/projects', name: 'projects', component: Section, props: { title: 'Проекты' } },
    { path: '/jobs', name: 'jobs', component: Section, props: { title: 'Расчёты' } },
    { path: '/computers', name: 'computers', component: Section, props: { title: 'Компьютеры' } },
  ],
})

router.beforeEach(async (to) => {
  if (to.name === 'login') return session.value ? '/dashboard' : true
  if (!session.value) {
    try {
      await getSession()
    } catch {
      return { name: 'login', query: { unavailable: 'true' } }
    }
  }
  if (!session.value) return { name: 'login' }
})
