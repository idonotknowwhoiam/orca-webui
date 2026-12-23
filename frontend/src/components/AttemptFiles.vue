<script setup lang="ts">
import { ref } from 'vue'
import Button from 'primevue/button'
import { api, errorMessage } from '../api/client'
import { bytesLabel, type FileEntry } from '../api/jobs'
import type { AttemptFileInfo } from '../composables/useAttemptPolling'
const props = defineProps<{ attemptId: string; files: AttemptFileInfo | null }>()
const selected = ref<FileEntry | null>(null)
const preview = ref('')
const offset = ref(0)
const eof = ref(false)
const error = ref('')
function url(id: string) { return `/api/v1/attempts/${props.attemptId}/files/${id}` }
async function read(entry: FileEntry, more = false) {
  if (!more) { selected.value = entry; preview.value = ''; offset.value = 0; eof.value = false }
  try {
    const result = await api<{ text: string; next_offset: number; eof: boolean }>(
      `/attempts/${props.attemptId}/files/${entry.id}/text?offset=${offset.value}`)
    preview.value += result.text; offset.value = result.next_offset; eof.value = result.eof
  } catch (cause) { error.value = errorMessage(cause) }
}
</script>
<template>
  <div class="panel">
    <h2>Подготовленные входные файлы</h2>
    <div v-for="entry in files?.prepared_input_entries ?? []" :key="entry.id" class="file-row">
      <strong>{{ entry.relative_path }}</strong><span v-if="entry.provenance" class="muted">Источник {{ entry.provenance.source_path }} · {{ entry.provenance.source_attempt_uuid }}</span><span>{{ bytesLabel(entry.size_bytes) }}</span>
      <Button label="Просмотр" text size="small" @click="read(entry)" /><a class="table-link" :href="url(entry.id)" download>Скачать</a>
    </div>
    <h2>Результаты</h2>
    <p v-if="!files?.result_entries.length" class="muted">Пока нет подтверждённых файлов.</p>
    <div v-for="entry in files?.result_entries ?? []" :key="entry.id" class="file-row">
      <strong>{{ entry.kind === 'executed_input' ? 'Исполненный .inp · ' : '' }}{{ entry.relative_path }}</strong><span>{{ bytesLabel(entry.size_bytes) }}</span>
      <Button label="Просмотр" text size="small" @click="read(entry)" /><a class="table-link" :href="url(entry.id)" download>Скачать</a>
    </div>
  </div>
  <section v-if="selected" class="panel">
    <h2>{{ selected.relative_path }}</h2>
    <p class="checksum">SHA-256 {{ selected.sha256 }}</p>
    <p v-if="error" role="alert" class="error-message">{{ error }}</p>
    <pre class="log-output">{{ preview }}</pre>
    <Button v-if="!eof" label="Читать дальше" @click="read(selected!, true)" />
  </section>
</template>
