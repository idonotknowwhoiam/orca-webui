import { createRouter, createWebHistory } from 'vue-router'
import { getSession, session } from '../api/client'
import Login from '../pages/Login.vue'
import Section from '../pages/Section.vue'
import Projects from '../pages/Projects.vue'
import Jobs from '../pages/Jobs.vue'
import Computers from '../pages/Computers.vue'
import Queue from '../pages/Queue.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: Login },
    { path: '/', redirect: '/dashboard' },
    { path: '/dashboard', name: 'dashboard', component: Section, props: { title: 'Обзор' } },
    { path: '/projects', name: 'projects', component: Projects },
    { path: '/jobs', name: 'jobs', component: Jobs },
    { path: '/jobs/queue', name: 'queue', component: Queue },
    { path: '/jobs/:id', name: 'job-detail', component: () => import('../pages/JobDetail.vue') },
    { path: '/computers', name: 'computers', component: Computers },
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
