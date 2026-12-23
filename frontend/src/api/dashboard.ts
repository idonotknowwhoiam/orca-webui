import { api } from './client'
import type { Computer } from './computers'
import type { Job } from './jobs'
export interface Dashboard {
  active_jobs: Job[]
  counts: { waiting: number; blocked: number; completed: number }
  latest_results: Job[]
  computers: Computer[]
}
export const dashboard = (signal?: AbortSignal) => api<Dashboard>('/dashboard', { signal })
