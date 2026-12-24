<script setup lang="ts">
import { ref } from 'vue'
import Button from 'primevue/button'
import { cancelJob } from '../api/queues'
import { errorMessage } from '../api/client'
import { retryJob, statusLabel, type Job } from '../api/jobs'
import type { AttemptDetail } from '../composables/useAttemptPolling'
import { formatDateTime } from '../dateTime'

const props = defineProps<{ job: Job; attempt: AttemptDetail | null; computerArchived: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const busy = ref(false), error = ref('')
async function cancel() {
  if (!window.confirm('Отменить расчёт или запросить остановку?')) return
  busy.value = true
  error.value = ''
  try { await cancelJob(props.job) }
  catch (cause) { error.value = errorMessage(cause) }
  finally { emit('changed'); busy.value = false }
}
async function retry() {
  busy.value = true
  error.value = ''
  try { await retryJob(props.job) }
  catch (cause) { error.value = errorMessage(cause) }
  finally { emit('changed'); busy.value = false }
}
</script>

<template>
  <section class="panel summary-panel">
    <div class="page-heading">
      <h2>Состояние расчёта</h2>
      <Button v-if="job.state === 'interrupted' && !job.archived_at && !computerArchived" label="Повторить расчёт" :loading="busy" @click="retry" />
      <Button v-else-if="!job.stop_pending && ['queued', 'waiting_dependency', 'blocked', 'preparing', 'running'].includes(job.state)"
        :label="['preparing', 'running'].includes(job.state) ? 'Остановить' : 'Отменить'" severity="danger" outlined :loading="busy" @click="cancel" />
    </div>
    <p v-if="job.block_reason" class="error-message">{{ job.block_reason.message }}</p>
    <p v-if="job.stop_pending" class="muted">Остановка запрошена. Ожидание сохранения результатов.</p>
    <div v-if="error" role="alert" class="error-message">{{ error }}</div>
    <dl class="details-grid">
      <div><dt>Статус</dt><dd>{{ statusLabel(job.state) }}</dd></div>
      <div v-if="job.queue_position !== null"><dt>Позиция в очереди</dt><dd>{{ job.queue_position }}</dd></div>
      <div><dt>Основной файл</dt><dd>{{ job.main_input_path ?? 'Не выбран' }}</dd></div>
      <div><dt>Автор</dt><dd>{{ job.author.username }}</dd></div>
      <div><dt>Создан</dt><dd>{{ formatDateTime(job.created_at) }}</dd></div>
      <template v-if="attempt">
        <div><dt>Попытка</dt><dd>№ {{ attempt.number }} · {{ statusLabel(attempt.state) }}</dd></div>
        <div><dt>ORCA</dt><dd>{{ attempt.orca_version ?? 'Не определена' }}</dd></div>
        <div><dt>Ядра / maxcore</dt><dd>{{ attempt.resources.nprocs ?? '—' }} / {{ attempt.resources.maxcore_mib ?? '—' }} МиБ</dd></div>
        <div><dt>Технический исход</dt><dd>{{ attempt.technical_status ? statusLabel(attempt.technical_status) : 'Ожидается' }}</dd></div>
      </template>
    </dl>
  </section>
  <section v-if="attempt?.checks.length" class="panel">
    <h2>Проверки результата</h2>
    <div v-for="check in attempt.checks" :key="check.key" class="check-row">
      <strong>{{ check.key }}</strong><span :class="['status', check.status === 'fail' ? 'failed' : '']">{{ check.status }}</span>
      <span>{{ check.evidence?.message }}</span>
    </div>
  </section>
</template>
