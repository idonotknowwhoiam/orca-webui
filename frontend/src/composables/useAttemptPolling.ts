import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { api, errorMessage } from '../api/client'
import type { Attempt, FileEntry } from '../api/jobs'

export interface Check { key: string; required: boolean; status: string; evidence: { message?: string } | null }
export interface AttemptDetail extends Attempt { checks: Check[]; elapsed_seconds: number | null; last_update: string }
export interface Sample { cursor: number; kind: string; stage: string; iteration: number | null; point: number | null; value: number; unit: string | null }
export interface AttemptFileInfo { prepared_input_entries: FileEntry[]; result_entries: FileEntry[]; executed_input_entry: FileEntry | null }
export interface Progress {
  samples: Sample[]; next_cursor: number; current_stage: string | null; iteration: number | null
  elapsed_seconds: number | null; checks: Check[]; last_update: string; final: boolean
  completed_points: number | null; total_points: number | null
}

export function useAttemptPolling(attemptId: Ref<string | null>) {
  const detail = ref<AttemptDetail | null>(null)
  const files = ref<AttemptFileInfo | null>(null)
  const progress = ref<Progress | null>(null)
  const samples = ref<Sample[]>([])
  const samplesTruncated = ref(false)
  const stdout = ref(''), stderr = ref('')
  const error = ref('')
  const lastUpdate = ref<Date | null>(null)
  let controller: AbortController | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let generation = 0

  function stop() {
    generation++
    controller?.abort()
    if (timer) clearTimeout(timer)
  }

  watch(attemptId, (id) => {
    stop()
    detail.value = null; files.value = null; progress.value = null
    samples.value = []; samplesTruncated.value = false; stdout.value = ''; stderr.value = ''; lastUpdate.value = null; error.value = ''
    if (!id) return
    const current = generation
    let cursor = 0
    const offsets = { stdout: 0, stderr: 0 }
    const decoders = { stdout: new TextDecoder(), stderr: new TextDecoder() }
    const base = `/attempts/${id}`
    const load = async () => {
      controller = new AbortController()
      const signal = controller.signal
      try {
        const info = await api<AttemptDetail>(base, { signal })
        if (current !== generation) return
        detail.value = info
        const nextFiles = await api<AttemptFileInfo>(base + '/files', { signal })
        if (current !== generation) return
        files.value = nextFiles
        for (let page = 0; page < 5; page++) {
          const snapshot = await api<Progress>(base + '/progress?limit=1000&after_cursor=' + cursor, { signal })
          if (current !== generation) return
          progress.value = snapshot
          const combined = [...samples.value, ...snapshot.samples.filter(sample => sample.cursor > cursor)]
          samplesTruncated.value ||= combined.length > 50_000
          samples.value = combined.slice(-50_000)
          cursor = snapshot.next_cursor
          if (snapshot.samples.length < 1000) break
        }
        for (const channel of ['stdout', 'stderr'] as const) {
          const result = await api<{ data_base64: string; next_offset: number; committed_offset: number; final: boolean }>(
            base + `/logs/${channel}?offset=${offsets[channel]}`, { signal })
          if (current !== generation) return
          const bytes = Uint8Array.from(atob(result.data_base64), char => char.charCodeAt(0))
          const target = channel === 'stdout' ? stdout : stderr
          target.value += decoders[channel].decode(bytes, { stream: !(result.final && result.next_offset === result.committed_offset) })
          // Bound the visible tail; the full original remains downloadable.
          if (target.value.length > 1024 * 1024) target.value = target.value.slice(-1024 * 1024)
          offsets[channel] = result.next_offset
        }
        error.value = ''
        lastUpdate.value = new Date()
      } catch (cause) { if (!signal.aborted && current === generation) error.value = errorMessage(cause) }
      finally { if (current === generation) timer = setTimeout(load, 2000) }
    }
    void load()
  }, { immediate: true })
  onBeforeUnmount(stop)
  return { detail, files, progress, samples, samplesTruncated, stdout, stderr, error, lastUpdate }
}
