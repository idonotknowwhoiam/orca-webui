<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Select from 'primevue/select'
import { getJob, statusLabel, type Job } from '../api/jobs'
import { errorMessage } from '../api/client'
import { computers, type Computer } from '../api/computers'
import InputEditor from '../components/InputEditor.vue'
import AttemptSummary from '../components/AttemptSummary.vue'
import ProgressView from '../components/ProgressView.vue'
import OutputView from '../components/OutputView.vue'
import AttemptFiles from '../components/AttemptFiles.vue'
import { useAttemptPolling } from '../composables/useAttemptPolling'

const route = useRoute(), router = useRouter()
const job = ref<Job | null>(null), error = ref('')
const node = ref<Computer | null>(null)
const nodeError = ref('')
let controller: AbortController | undefined
const selectedAttempt = ref<string | null>(typeof route.query.attempt === 'string' ? route.query.attempt : null)
const attemptId = computed(() => selectedAttempt.value ?? job.value?.latest_attempt_id ?? null)
const { detail, files, progress, samples, stdout, stderr, error: pollError, lastUpdate } = useAttemptPolling(attemptId)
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
      try { node.value = (await computers(current.signal)).find(item => item.id === job.value?.computer_id) ?? null; nodeError.value = '' }
      catch (cause) { if (!current.signal.aborted) nodeError.value = errorMessage(cause) }
    } else node.value = null
  } catch (cause) { if (!current.signal.aborted) error.value = errorMessage(cause) }
}
async function poll() {
  await refresh()
  if (!stopped) timer = setTimeout(poll, 5000)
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
      <span class="status" :data-state="job.state">{{ statusLabel(job.state) }}</span>
    </header>
    <p v-if="node" class="muted">{{ node.name }} · {{ node.online ? 'В сети' : 'Нет связи' }} · Последняя связь {{ node.last_seen_at ? new Date(node.last_seen_at).toLocaleString() : '—' }}</p>
    <div v-if="nodeError" role="status" class="error-message">Сведения о компьютере могут быть устаревшими. {{ nodeError }}</div>
    <div v-if="job.attempts.length" class="attempt-selector">
      <Select v-model="selectedAttempt" :options="job.attempts" option-label="number" option-value="id" placeholder="Последняя попытка" show-clear @change="selectAttempt" />
      <small v-if="lastUpdate">Обновлено {{ lastUpdate.toLocaleTimeString() }}</small>
    </div>
    <nav class="tabs" aria-label="Данные расчёта">
      <RouterLink v-for="item in tabs" :key="item.id" :to="{ query: { ...route.query, tab: item.id } }" :class="{ selected: tab === item.id }">{{ item.label }}</RouterLink>
    </nav>
    <div v-if="pollError" class="error-message" role="status">Данные могут быть устаревшими. {{ pollError }}</div>
    <InputEditor v-show="tab === 'input'" :key="job.id" :job="job" @changed="refresh" />
    <AttemptSummary v-if="tab === 'summary'" :job="job" :attempt="detail" @changed="refresh" />
    <template v-else-if="tab !== 'input'">
      <div v-if="!attemptId" class="empty-state">Попытка ещё не назначена.</div>
      <ProgressView v-else-if="tab === 'progress'" :progress="progress" :samples="samples" />
      <OutputView v-else-if="tab === 'output'" :stdout="stdout" :stderr="stderr" />
      <AttemptFiles v-else-if="tab === 'files'" :key="attemptId" :attempt-id="attemptId" :files="files" />
    </template>
  </template>
</template>
