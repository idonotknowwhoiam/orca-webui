<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Select from 'primevue/select'
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import { archiveJob, deleteJob, getJob, statusLabel, type Job } from '../api/jobs'
import { ApiError, errorMessage } from '../api/client'
import { getComputer, type Computer } from '../api/computers'
import InputEditor from '../components/InputEditor.vue'
import AttemptSummary from '../components/AttemptSummary.vue'
import ProgressView from '../components/ProgressView.vue'
import OutputView from '../components/OutputView.vue'
import AttemptFiles from '../components/AttemptFiles.vue'
import { useAttemptPolling } from '../composables/useAttemptPolling'
import { formatDateTime, formatTime } from '../dateTime'

const route = useRoute(), router = useRouter()
const job = ref<Job | null>(null), error = ref('')
const node = ref<Computer | null>(null)
const terminal = computed(() => job.value !== null && ['succeeded', 'failed', 'interrupted', 'cancelled'].includes(job.value.state))
const confirmDelete = ref(false), historyBusy = ref(false), historyError = ref(''), blockers = ref<string[]>([])
const nodeError = ref('')
let controller: AbortController | undefined
const selectedAttempt = ref<string | null>(typeof route.query.attempt === 'string' ? route.query.attempt : null)
const attemptId = computed(() => selectedAttempt.value ?? job.value?.latest_attempt_id ?? null)
const { detail, files, progress, samples, samplesTruncated, stdout, stderr, error: pollError, lastUpdate } = useAttemptPolling(attemptId)
const tabs = [{ id: 'summary', label: 'Summary' }, { id: 'input', label: 'Input' }, { id: 'progress', label: 'Progress' },
  { id: 'output', label: 'Output' }, { id: 'files', label: 'Files' }]
const tab = computed(() => typeof route.query.tab === 'string' ? route.query.tab : 'summary')
let timer: ReturnType<typeof setTimeout> | undefined
let stopped = false
async function refresh() {
  controller?.abort()
  const current = new AbortController()
  controller = current
  try {
    job.value = await getJob(String(route.params.id), current.signal); error.value = ''
    if (job.value.computer_id) {
      try { node.value = await getComputer(job.value.computer_id, current.signal); nodeError.value = '' }
      catch (cause) { if (!current.signal.aborted) nodeError.value = errorMessage(cause) }
    } else node.value = null
  } catch (cause) { if (!current.signal.aborted) error.value = errorMessage(cause) }
}
async function poll() {
  await refresh()
  if (!stopped) timer = setTimeout(poll, 5000)
}
async function archive() {
  if (!job.value) return
  historyBusy.value = true; historyError.value = ''
  try { job.value = await archiveJob(job.value, !job.value.archived_at) }
  catch (cause) { historyError.value = errorMessage(cause); await refresh() }
  finally { historyBusy.value = false }
}
async function remove() {
  if (!job.value) return
  historyBusy.value = true; historyError.value = ''; blockers.value = []
  try { await deleteJob(job.value); confirmDelete.value = false; await router.push('/jobs') }
  catch (cause) {
    if (cause instanceof ApiError && Array.isArray(cause.body.details?.blocking_job_ids)) {
      blockers.value = cause.body.details.blocking_job_ids as string[]
      historyError.value = 'Удаление заблокировано зависимыми расчётами.'
    } else historyError.value = errorMessage(cause)
    await refresh()
  } finally { historyBusy.value = false }
}
function selectAttempt() { void router.replace({ query: { ...route.query, attempt: selectedAttempt.value || undefined } }) }
watch(() => route.query.attempt, value => { selectedAttempt.value = typeof value === 'string' ? value : null })
onMounted(poll)
onBeforeUnmount(() => { stopped = true; controller?.abort(); if (timer) clearTimeout(timer) })
</script>

<template>
  <div v-if="error" role="alert" class="error-message">{{ error }}</div>
  <template v-if="job">
    <RouterLink class="table-link" to="/jobs">← Расчёты</RouterLink>
    <header class="page-header page-heading detail-heading">
      <div><p class="muted">{{ job.project_name }}</p><h1>{{ job.title }}</h1></div>
      <div class="button-group"><span class="status" :data-state="job.state">{{ statusLabel(job.state) }}</span>
        <Button v-if="terminal" :label="job.archived_at ? 'Вернуть из архива' : 'Архивировать'" severity="secondary" :disabled="historyBusy" @click="archive" />
        <Button v-if="terminal" label="Удалить расчёт" severity="danger" outlined :disabled="historyBusy" @click="confirmDelete = true; historyError = ''; blockers = []" />
      </div>
    </header>
    <p v-if="job.archived_at" class="muted">В архиве</p>
    <Dialog v-model:visible="confirmDelete" modal header="Удалить расчёт окончательно?" :style="{ width: 'min(92vw, 480px)' }">
      <p>Расчёт «{{ job.title }}», история и файлы будут удалены. Подготовленные файлы других расчётов сохранятся.</p>
      <p v-if="historyError" role="alert" class="error-message">{{ historyError }}</p>
      <ul v-if="blockers.length"><li v-for="id in blockers" :key="id"><RouterLink class="table-link" :to="`/jobs/${id}`">{{ id }}</RouterLink></li></ul>
      <template #footer><Button label="Отмена" severity="secondary" :disabled="historyBusy" @click="confirmDelete = false" /><Button label="Удалить окончательно" severity="danger" :loading="historyBusy" @click="remove" /></template>
    </Dialog>
    <div v-if="historyError && !confirmDelete" role="alert" class="error-message">{{ historyError }}</div>
    <p v-if="node" class="muted">{{ node.name }} · {{ node.archived_at ? 'В архиве' : node.online ? 'В сети' : 'Нет связи' }} · Последняя связь {{ formatDateTime(node.last_seen_at) }}</p>
    <div v-if="nodeError" role="status" class="error-message">Сведения о компьютере могут быть устаревшими. {{ nodeError }}</div>
    <div v-if="job.attempts.length" class="attempt-selector">
      <Select v-model="selectedAttempt" :options="job.attempts" option-label="number" option-value="id" placeholder="Последняя попытка" show-clear @change="selectAttempt" />
      <small v-if="lastUpdate">Обновлено {{ formatTime(lastUpdate) }}</small>
    </div>
    <nav class="tabs" aria-label="Данные расчёта">
      <RouterLink v-for="item in tabs" :key="item.id" :to="{ query: { ...route.query, tab: item.id } }" :class="{ selected: tab === item.id }">{{ item.label }}</RouterLink>
    </nav>
    <div v-if="pollError" class="error-message" role="status">Данные могут быть устаревшими. {{ pollError }}</div>
    <InputEditor v-show="tab === 'input'" :key="job.id" :job="job" @changed="refresh" />
    <AttemptSummary v-if="tab === 'summary'" :job="job" :attempt="detail" :computer-archived="Boolean(node?.archived_at)" @changed="refresh" />
    <template v-else-if="tab !== 'input'">
      <div v-if="!attemptId" class="empty-state">Попытка ещё не назначена.</div>
      <ProgressView v-else-if="tab === 'progress'" :progress="progress" :samples="samples" :truncated="samplesTruncated" />
      <OutputView v-else-if="tab === 'output'" :stdout="stdout" :stderr="stderr" />
      <AttemptFiles v-else-if="tab === 'files'" :key="attemptId" :attempt-id="attemptId" :files="files" />
    </template>
  </template>
</template>
