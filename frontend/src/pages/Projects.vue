<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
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
const search = ref(''), nextCursor = ref<string | null>(null), cursor = ref<string | null>(null)
const previous = ref<(string | null)[]>([])
let searchTimer: ReturnType<typeof setTimeout> | undefined
let controller: AbortController | undefined

async function refresh() {
  clearTimeout(searchTimer)
  controller?.abort()
  const current = new AbortController()
  controller = current
  try {
    const query = new URLSearchParams({ limit: '25' })
    if (search.value) query.set('search', search.value)
    if (cursor.value) query.set('cursor', cursor.value)
    const result = await projects(query, current.signal)
    if (current.signal.aborted) return
    rows.value = result.items; nextCursor.value = result.next_cursor; error.value = ''
  }
  catch (cause) { if (!current.signal.aborted) error.value = errorMessage(cause) }
}
function resetPagination() {
  cursor.value = null
  nextCursor.value = null
  previous.value = []
}
function updateSearch(value: string | undefined) {
  search.value = value ?? ''
  clearTimeout(searchTimer)
  controller?.abort()
  resetPagination()
  searchTimer = setTimeout(refresh, 250)
}
function nextPage() { if (nextCursor.value) { previous.value.push(cursor.value); cursor.value = nextCursor.value; void refresh() } }
function prevPage() { if (previous.value.length) { cursor.value = previous.value.pop() ?? null; void refresh() } }
async function save() {
  busy.value = true
  error.value = ''
  try {
    const created = await createProject(name.value, description.value)
    creating.value = false
    name.value = ''; description.value = ''; search.value = created.name
    resetPagination()
    await refresh()
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
onMounted(refresh)
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  controller?.abort()
})
</script>

<template>
  <header class="page-header page-heading">
    <h1>Проекты</h1>
    <Button label="Создать проект" @click="creating = true" />
  </header>
  <div class="search-form" style="margin-bottom: 16px">
    <InputText :model-value="search" @update:model-value="updateSearch" aria-label="Поиск проекта" placeholder="Поиск проекта" />
  </div>
  <div v-if="error" role="alert" class="error-message">{{ error }}</div>
  <div v-if="!rows.length" class="empty-state">{{ search ? 'Проекты не найдены.' : 'Создайте проект для организации расчётов.' }}</div>
  <div v-else class="project-grid">
    <RouterLink v-for="project in rows" :key="project.id" class="panel project-card" :to="{ path: '/jobs', query: { project: project.id } }">
      <h2>{{ project.name }}</h2>
      <p v-if="project.description">{{ project.description }}</p>
      <span class="muted">{{ project.job_count }} расчётов</span>
    </RouterLink>
  </div>
  <div v-if="nextCursor || previous.length" class="page-heading"><Button label="Назад" severity="secondary" :disabled="!previous.length" @click="prevPage" /><span class="muted">Страница {{ previous.length + 1 }}</span><Button label="Далее" :disabled="!nextCursor" severity="secondary" @click="nextPage" /></div>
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
