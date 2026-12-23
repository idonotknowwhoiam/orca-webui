import { api } from './client'

export interface Page<T> {
  items: T[]
  next_cursor: string | null
}
export interface Project { id: string; name: string; description: string | null; job_count: number }
export { computers, type Computer } from './computers'
export interface FileEntry { id: string; relative_path: string; size_bytes: number; sha256: string; kind: string }
export interface Transfer { transfer_id: string; client_transfer_id: string; relative_path: string; size_bytes: number
  sha256: string; committed_offset: number; state: string; published_revision: number | null }
export interface InputInfo { revision: number; main_input_path: string | null; frozen: boolean
  uploaded_entries: FileEntry[]; prepared_entries: FileEntry[] | null; pending_transfers: Transfer[] }
export interface Attempt {
  id: string; number: number; job_id: string; state: string; computer_id: string; orca_version: string | null; stop_pending: boolean
  started_at: string | null; finalized_at: string | null; technical_status: string | null
  resources: { nprocs: number | null; memory_budget_mib: number | null; maxcore_mib: number | null }
}
export interface Job {
  id: string; title: string; project_id: string; project_name: string; state: string
  revision: number; computer_id: string | null; main_input_path: string | null; latest_attempt_id: string | null
  author: { id: string; username: string }; created_at: string; attempts: Attempt[]
  queue_position: number | null; stop_pending: boolean; archived_at: string | null
}
export const statusLabels: Record<string, string> = {
  draft: 'Черновик', queued: 'В очереди', waiting_dependency: 'Ожидание зависимостей', blocked: 'Заблокирован',
  reserved: 'Назначен', preparing: 'Подготовка', launch_authorized: 'Разрешён запуск', running: 'Выполняется',
  transferring_results: 'Передача результатов', uploading: 'Передача результатов', succeeded: 'Завершён',
  failed: 'Ошибка', interrupted: 'Прерван', cancelled: 'Отменён',
}
export function statusLabel(state: string) { return statusLabels[state] ?? state }
export function bytesLabel(bytes: number) {
  if (bytes < 1024) return `${bytes} Б`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} КиБ`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} МиБ`
  return `${(bytes / 1024 ** 3).toFixed(1)} ГиБ`
}
export function body(method: string, data: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}
export const projects = () => api<Page<Project>>('/projects')
export const jobs = (parameters = new URLSearchParams()) => api<Page<Job>>('/jobs?' + parameters)
export const getJob = (id: string, signal?: AbortSignal) => api<Job>(`/jobs/${id}`, { signal })
export const getInput = (id: string) => api<InputInfo>(`/jobs/${id}/input`)
export const createProject = (name: string, description: string) => api<Project>('/projects', body('POST', { name, description }))
export const createJob = (project_id: string, title: string) => api<Job>('/jobs', body('POST', { project_id, title }))
export const patchDraft = (id: string, revision: number, values: Partial<Pick<Job, 'title'|'computer_id'|'main_input_path'>>) =>
  api<Job>(`/jobs/${id}/draft`, body('PATCH', { revision, ...values }))
export const submitJob = (id: string, revision: number, computer_id: string) => api<Job>(`/jobs/${id}/submit`, body('POST', { revision, computer_id }))
export const inputFileUrl = (id: string, entry: string) => `/api/v1/jobs/${id}/input/files/${entry}`

export const retryJob = (job: Job) => api<Job>(`/jobs/${job.id}/retry`, body('POST', { revision: job.revision }))
