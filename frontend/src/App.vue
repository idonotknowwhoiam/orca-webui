<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'
import Button from 'primevue/button'
import { errorMessage, session, signOut } from './api/client'
import orcaMarkUrl from './assets/orca-mark.svg?no-inline'

const router = useRouter()
const error = ref('')
const signingOut = ref(false)

watch(session, value => {
  if (!value && router.currentRoute.value.name !== 'login') void router.replace('/login')
})

async function logout() {
  error.value = ''
  signingOut.value = true
  try {
    await signOut()
    await router.replace('/login')
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    signingOut.value = false
  }
}
</script>

<template>
  <div v-if="session" class="app-shell">
    <aside class="sidebar">
      <RouterLink class="brand" to="/dashboard">
        <img :src="orcaMarkUrl" class="brand-mark" width="40" height="40" alt="">
        <span>ORCA WebUI</span>
      </RouterLink>
      <nav aria-label="Главное меню">
        <RouterLink to="/dashboard">Обзор</RouterLink>
        <RouterLink to="/projects">Проекты</RouterLink>
        <RouterLink to="/jobs">Расчёты</RouterLink>
        <RouterLink to="/computers">Компьютеры</RouterLink>
      </nav>
    </aside>
    <div class="workspace">
      <header class="toolbar">
        <span class="account">{{ session.user.username }}</span>
        <Button severity="secondary" variant="text" label="Выйти" :loading="signingOut" @click="logout" />
      </header>
      <main class="content">
        <div v-if="error" role="alert" class="error-message">{{ error }}</div>
        <RouterView :key="router.currentRoute.value.path" />
      </main>
    </div>
  </div>
  <RouterView v-else />
</template>
