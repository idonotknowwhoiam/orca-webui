<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Button from 'primevue/button'
import DataTable, { type DataTableSortEvent } from 'primevue/datatable'
import Column from 'primevue/column'
import Dialog from 'primevue/dialog'
import Select from 'primevue/select'
import InputText from 'primevue/inputtext'
import { allProjects, computers, createJob, jobs, statusLabel, statusLabels, type Computer, type Job, type Project } from '../api/jobs'
import { errorMessage } from '../api/client'
import { formatDateTime } from '../dateTime'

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
const view = ref(typeof route.query.view === 'string' ? route.query.view : 'all')
const state = ref<string | null>(typeof route.query.state === 'string' ? route.query.state : null)
const computer = ref<string | null>(typeof route.query.computer === 'string' ? route.query.computer : null)
const sortOrder = ref<-1 | 1>(-1)
const nodes = ref<Computer[]>([])
const nodeById = computed(() => new Map(nodes.value.map(node => [node.id, node])))
const cursor = ref<string | null>(null), nextCursor = ref<string | null>(null)
const previous = ref<(string | null)[]>([])
const stateOptions = Object.entries(statusLabels).map(([value, label]) => ({ value, label }))
let timer: ReturnType<typeof setTimeout> | undefined
let controller: AbortController | undefined
let stopped = false
const views = [{ label: 'Все', value: 'all' }, { label: 'Очередь', value: 'queue' }, { label: 'Активные', value: 'active' },
  { label: 'Завершённые', value: 'completed' }, { label: 'Архив', value: 'archived' }]

async function refresh() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  try {
    const query = new URLSearchParams({ view: view.value, limit: '25', sort: sortOrder.value === -1 ? 'created_desc' : 'created_asc' })
    if (project.value) query.set('project_id', project.value)
    if (search.value) query.set('search', search.value)
    if (state.value) query.set('state', state.value)
    if (computer.value) query.set('computer_id', computer.value)
    if (cursor.value) query.set('cursor', cursor.value)
    const result = await jobs(query, current.signal)
    if (current.signal.aborted) return
    rows.value = result.items; nextCursor.value = result.next_cursor; error.value = ''
  } catch (cause) { if (!current.signal.aborted) error.value = errorMessage(cause) }
}
function loadPage(target: string | null) { cursor.value = target; nextCursor.value = null; void refresh() }
function resetPage() { previous.value = []; loadPage(null) }
function nextPage() { if (nextCursor.value) { previous.value.push(cursor.value); loadPage(nextCursor.value) } }
function prevPage() { if (previous.value.length) loadPage(previous.value.pop() ?? null) }
function sortByCreation(event: DataTableSortEvent) {
  sortOrder.value = event.sortOrder === 1 ? 1 : -1
  resetPage()
}
async function poll() { await refresh(); if (!stopped) timer = setTimeout(poll, 5000) }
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
watch(() => route.query, query => {
  project.value = typeof query.project === 'string' ? query.project : null
  view.value = typeof query.view === 'string' ? query.view : 'all'
  state.value = typeof query.state === 'string' ? query.state : null
  computer.value = typeof query.computer === 'string' ? query.computer : null
  resetPage()
})
onMounted(async () => {
  try { [projectRows.value, nodes.value] = await Promise.all([allProjects(), computers(undefined, { includeArchived: true })]) }
  catch (cause) { error.value = errorMessage(cause) }
  await poll()
})
onBeforeUnmount(() => { stopped = true; controller?.abort(); clearTimeout(timer) })
</script>

<template>
  <header class="page-header page-heading">
    <h1>Расчёты</h1>
    <RouterLink class="table-link" to="/jobs/queue">Управление очередями</RouterLink>
    <Button label="Создать расчёт" :disabled="!projectRows.length" @click="creating = true" />
  </header>
  <div v-if="error" role="alert" class="error-message">{{ error }}</div>
  <div class="panel">
    <div class="filter-bar">
      <Select v-model="project" :options="projectRows" option-label="name" option-value="id" placeholder="Все проекты" show-clear @change="resetPage" />
      <Select v-model="view" :options="views" option-label="label" option-value="value" @change="resetPage" />
      <Select v-model="state" :options="stateOptions" option-label="label" option-value="value" placeholder="Все состояния" show-clear @change="resetPage" />
      <Select v-model="computer" :options="nodes" option-label="name" option-value="id" placeholder="Все компьютеры" show-clear @change="resetPage" />
      <form class="search-form" @submit.prevent="resetPage"><InputText v-model="search" placeholder="Поиск по названию" aria-label="Поиск" /><Button type="submit" label="Найти" severity="secondary" /></form>
    </div>
    <DataTable :value="rows" data-key="id" row-hover lazy sort-field="created_at" :sort-order="sortOrder" @sort="sortByCreation">
      <template #empty>Расчёты не найдены.</template>
      <Column header="Название"><template #body="{ data }"><RouterLink class="table-link" :to="`/jobs/${data.id}`">{{ data.title }}</RouterLink></template></Column>
      <Column field="project_name" header="Проект" />
      <Column header="Состояние"><template #body="{ data }">
        <span class="status" :data-state="data.state">{{ statusLabel(data.state) }}</span>
        <p v-if="data.block_reason" class="muted">{{ data.block_reason.message }}</p>
      </template></Column>
      <Column header="Автор"><template #body="{ data }">{{ data.author.username }}</template></Column>
      <Column field="created_at" header="Создан" sortable><template #body="{ data }">{{ formatDateTime(data.created_at) }}</template></Column>
      <Column header="Компьютер"><template #body="{ data }">
        <span v-if="nodeById.get(data.computer_id)?.archived_at">{{ nodeById.get(data.computer_id)?.name }}</span>
        <RouterLink v-else-if="data.computer_id" class="table-link" :to="`/jobs/queue?computer=${data.computer_id}`">{{ nodeById.get(data.computer_id)?.name ?? 'Очередь' }}</RouterLink>
      </template></Column>
    </DataTable>
    <div class="page-heading" style="margin-top: 14px"><Button label="Назад" severity="secondary" :disabled="!previous.length" @click="prevPage" /><span class="muted">Страница {{ previous.length + 1 }}</span><Button label="Далее" severity="secondary" :disabled="!nextCursor" @click="nextPage" /></div>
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
