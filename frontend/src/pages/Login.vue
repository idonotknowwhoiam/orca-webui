<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import { errorMessage, signIn } from '../api/client'
import orcaMarkUrl from '../assets/orca-mark.svg?no-inline'

const username = ref('')
const password = ref('')
const busy = ref(false)
const route = useRoute()
const router = useRouter()
const error = ref(route.query.unavailable ? 'Сервер временно недоступен.' : '')

async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await signIn(username.value, password.value)
    await router.replace('/dashboard')
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    password.value = ''
    busy.value = false
  }
}
</script>

<template>
  <main class="login-layout">
    <section class="login-card" aria-labelledby="login-title">
      <img :src="orcaMarkUrl" class="brand-mark" width="40" height="40" alt="">
      <div class="login-heading">
        <h1 id="login-title">Вход в ORCA WebUI</h1>
        <p>Менеджер квантово-химических расчётов</p>
      </div>
      <form class="login-form" @submit.prevent="submit">
        <label for="username">Имя пользователя</label>
        <InputText id="username" v-model="username" autocomplete="username" required autofocus />
        <label for="password">Пароль</label>
        <InputText id="password" v-model="password" type="password" autocomplete="current-password" required />
        <div v-if="error" class="error-message" role="alert">{{ error }}</div>
        <Button type="submit" label="Войти" :loading="busy" />
      </form>
    </section>
  </main>
</template>
