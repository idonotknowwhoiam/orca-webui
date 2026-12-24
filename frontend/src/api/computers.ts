import { api } from './client'

export interface Computer {
  id: string; name: string; active: boolean; online: boolean
  archived_at: string | null
  last_seen_at: string | null; observed_at: string | null; orca_version: string | null
  configured_cores: number | null; configured_memory_mib: number | null
  cpu_pct: number | null; ram_used_bytes: number | null; ram_total_bytes: number | null
  disk_free_bytes: number | null; disk_total_bytes: number | null
  queue_paused: boolean; queue_revision: number; queue_link: string
  reconciliation_required: boolean; reconciliation_reason: string | null; health_message: string | null
  active_job: { id: string; title: string; state: string; attempt_id: string } | null
}

export function computers(signal?: AbortSignal, { includeArchived = false } = {}) {
  const path = includeArchived ? '/computers?include_archived=true' : '/computers'
  return api<Computer[]>(path, { signal })
}

export const getComputer = (id: string, signal?: AbortSignal) => api<Computer>(`/computers/${id}`, { signal })
export const archiveComputer = (id: string) => api<Computer>(`/computers/${id}/archive`, { method: 'POST' })

export function issueEnrollment(name: string) {
  return api<{ code: string; expires_at: string }>('/computers/enrollment', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  })
}
