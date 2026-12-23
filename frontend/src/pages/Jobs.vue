<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Button from 'primevue/button'
import DataTable from 'primevue/datatable'
import Column from 'primevue/column'
import Dialog from 'primevue/dialog'
import Select from 'primevue/select'
import InputText from 'primevue/inputtext'
import { createJob, jobs, projects, statusLabel, type Job, type Project } from '../api/jobs'
import { errorMessage } from '../api/client'

const route = useRoute()
const router = useRouter()
const rows = ref<Job[]>([])
const projectRows = ref<Project[]>([])
const project = ref<string | null>(typeof route.query.project === 'string' ? route.query.project : null)
const search = ref('')
const creating = ref(false)
const title = ref('')
const selectedProject = ref<string | null>(project.value)
const error = ref('')
const busy = ref(false)
const view = ref(route.name === 'queue' ? 'queue' : 'all')
const views = [{ label: 'Все', value: 'all' }, { label: 'Очередь', value: 'queue' }, { label: 'Активные', value: 'active' },
  { label: 'Завершённые', value: 'completed' }, { label: 'Архив', value: 'archived' }]

async function refresh() {
  try {
    const query = new URLSearchParams({ view: view.value })
    if (project.value) query.set('project_id', project.value)
    if (typeof route.query.computer === 'string') query.set('computer_id', route.query.computer)
    if (search.value) query.set('search', search.value)
    rows.value = (await jobs(query)).items
  } catch (cause) { error.value = errorMessage(cause) }
}
async function save() {
  if (!selectedProject.value) return
  busy.value = true
  try {
    const job = await createJob(selectedProject.value, title.value)
    creating.value = false
    await router.push(`/jobs/${job.id}?tab=input`)
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
onMounted(async () => {
  try { projectRows.value = (await projects()).items }
  catch (cause) { error.value = errorMessage(cause) }
  await refresh()
})
</script>

<template>
  <header class="page-header page-heading">
    <h1>Расчёты</h1>
    <Button label="Создать расчёт" :disabled="!projectRows.length" @click="creating = true" />
  </header>
  <div v-if="error" role="alert" class="error-message">{{ error }}</div>
  <div class="panel">
    <div class="filter-bar">
      <Select v-model="project" :options="projectRows" option-label="name" option-value="id" placeholder="Все проекты" show-clear @change="refresh" />
      <Select v-model="view" :options="views" option-label="label" option-value="value" @change="refresh" />
      <form class="search-form" @submit.prevent="refresh"><InputText v-model="search" placeholder="Поиск по названию" aria-label="Поиск" /><Button type="submit" label="Найти" severity="secondary" /></form>
    </div>
    <DataTable :value="rows" data-key="id" row-hover>
      <template #empty>Расчёты не найдены.</template>
      <Column header="Название"><template #body="{ data }"><RouterLink class="table-link" :to="`/jobs/${data.id}`">{{ data.title }}</RouterLink></template></Column>
      <Column field="project_name" header="Проект" />
      <Column header="Состояние"><template #body="{ data }"><span class="status" :data-state="data.state">{{ statusLabel(data.state) }}</span></template></Column>
      <Column header="Автор"><template #body="{ data }">{{ data.author.username }}</template></Column>
      <Column header="Создан"><template #body="{ data }">{{ new Date(data.created_at).toLocaleString() }}</template></Column>
    </DataTable>
  </div>
  <Dialog v-model:visible="creating" header="Новый расчёт" modal :style="{ width: 'min(92vw, 440px)' }">
    <form class="field-form" @submit.prevent="save">
      <label for="job-project">Проект</label>
      <Select input-id="job-project" v-model="selectedProject" :options="projectRows" option-label="name" option-value="id" placeholder="Выберите проект" />
      <label for="job-title">Название расчёта</label>
      <InputText id="job-title" v-model="title" required />
      <Button type="submit" label="Сохранить" :loading="busy" :disabled="!selectedProject" />
    </form>
  </Dialog>
</template>
