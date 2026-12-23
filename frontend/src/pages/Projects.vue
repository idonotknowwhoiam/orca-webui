<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import InputText from 'primevue/inputtext'
import Textarea from 'primevue/textarea'
import { createProject, projects, type Project } from '../api/jobs'
import { errorMessage } from '../api/client'

const rows = ref<Project[]>([])
const creating = ref(false)
const name = ref('')
const description = ref('')
const error = ref('')
const busy = ref(false)

async function refresh() {
  try { rows.value = (await projects()).items }
  catch (cause) { error.value = errorMessage(cause) }
}
async function save() {
  busy.value = true
  error.value = ''
  try {
    await createProject(name.value, description.value)
    creating.value = false
    name.value = ''; description.value = ''
    await refresh()
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
onMounted(refresh)
</script>

<template>
  <header class="page-header page-heading">
    <h1>Проекты</h1>
    <Button label="Создать проект" @click="creating = true" />
  </header>
  <div v-if="error" role="alert" class="error-message">{{ error }}</div>
  <div v-if="!rows.length" class="empty-state">Создайте проект для организации расчётов.</div>
  <div v-else class="project-grid">
    <RouterLink v-for="project in rows" :key="project.id" class="panel project-card" :to="{ path: '/jobs', query: { project: project.id } }">
      <h2>{{ project.name }}</h2>
      <p v-if="project.description">{{ project.description }}</p>
      <span class="muted">{{ project.job_count }} расчётов</span>
    </RouterLink>
  </div>
  <Dialog v-model:visible="creating" header="Новый проект" modal :style="{ width: 'min(92vw, 440px)' }">
    <form class="field-form" @submit.prevent="save">
      <label for="project-name">Название проекта</label>
      <InputText id="project-name" v-model="name" required />
      <label for="project-description">Описание</label>
      <Textarea id="project-description" v-model="description" rows="3" />
      <Button type="submit" label="Сохранить" :loading="busy" />
    </form>
  </Dialog>
</template>
