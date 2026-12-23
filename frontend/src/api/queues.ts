import { api } from './client'
import { body, type Attempt, type Job } from './jobs'

export interface Queue {
  computer_id: string
  queue_revision: number
  paused: boolean
  active_attempt: Attempt | null
  waiting: Job[]
}
const path = (id: string) => `/computers/${id}/queue`
export const getQueue = (id: string, signal?: AbortSignal) => api<Queue>(path(id), { signal })
export const orderQueue = (queue: Queue, job_ids: string[]) => api<Queue>(path(queue.computer_id) + '/order',
  body('PUT', { queue_revision: queue.queue_revision, job_ids }))
export const pauseQueue = (queue: Queue, paused: boolean) => api<Queue>(path(queue.computer_id) + '/pause',
  body('PUT', { queue_revision: queue.queue_revision, paused }))
export const moveJob = (job: Job, source: Queue, destination: Queue) => api<{ job: Job; from_queue: Queue; to_queue: Queue }>(
  `/jobs/${job.id}/move`, body('POST', { revision: job.revision, from_queue_revision: source.queue_revision,
    to_queue_revision: destination.queue_revision, computer_id: destination.computer_id }))
export const cancelJob = (job: Job) => api<Job>(`/jobs/${job.id}/cancel`, body('POST', { revision: job.revision }))
