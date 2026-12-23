<script setup lang="ts">
import { statusLabel, type Job } from '../api/jobs'
import type { AttemptDetail } from '../composables/useAttemptPolling'

defineProps<{ job: Job; attempt: AttemptDetail | null }>()
</script>

<template>
  <section class="panel summary-panel">
    <h2>Состояние расчёта</h2>
    <dl class="details-grid">
      <div><dt>Статус</dt><dd>{{ statusLabel(attempt?.state ?? job.state) }}</dd></div>
      <div><dt>Основной файл</dt><dd>{{ job.main_input_path ?? 'Не выбран' }}</dd></div>
      <div><dt>Автор</dt><dd>{{ job.author.username }}</dd></div>
      <div><dt>Создан</dt><dd>{{ new Date(job.created_at).toLocaleString() }}</dd></div>
      <template v-if="attempt">
        <div><dt>Попытка</dt><dd>№ {{ attempt.number }}</dd></div>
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
