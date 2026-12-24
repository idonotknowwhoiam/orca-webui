import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import { afterEach, expect, test, vi } from 'vitest'
import { session } from '../src/api/client'
import type { Computer } from '../src/api/computers'
import Computers from '../src/pages/Computers.vue'

const rented: Computer = {
  id: 'rented', name: 'rented-node', active: true, online: false, archived_at: null,
  last_seen_at: null, observed_at: null, orca_version: null, configured_cores: null, configured_memory_mib: null,
  cpu_pct: null, ram_used_bytes: null, ram_total_bytes: null, disk_free_bytes: null, disk_total_bytes: null,
  queue_paused: false, queue_revision: 0, queue_link: '/jobs/queue?computer=rented',
  reconciliation_required: false, reconciliation_reason: null, health_message: null, active_job: null,
}

afterEach(() => {
  session.value = null
  vi.unstubAllGlobals()
})

test('confirms archival, explains a queue conflict and shows the archived node with its calculation history link', async () => {
  session.value = {
    user: { id: 'operator', username: 'alice', can_enroll_agents: true },
    csrf_token: 'csrf', expires_at: '2026-12-25T18:00:00Z',
  }
  const fetchMock = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json([rented]))
    .mockResolvedValueOnce(Response.json({ code: 'computer_has_waiting_jobs' }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ ...rented, active: false, archived_at: '2026-12-25T17:00:00Z' }))
  vi.stubGlobal('fetch', fetchMock)
  const wrapper = mount(Computers, {
    global: { plugins: [PrimeVue], stubs: { RouterLink: RouterLinkStub, teleport: true } },
  })
  await flushPromises()
  expect(wrapper.get('h2').text()).toBe('rented-node')
  expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/computers?include_archived=true')

  await wrapper.get('button[aria-label="Архивировать"]').trigger('click')
  expect(wrapper.get('[role="dialog"]').text()).toContain('rented-node')
  expect(fetchMock).toHaveBeenCalledTimes(1)
  const confirm = wrapper.get('[role="dialog"] button[aria-label="Архивировать"]')
  await confirm.trigger('click')
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('Перенесите или отмените ожидающие расчёты')
  expect(wrapper.get('h2').text()).toBe('rented-node')
  expect(fetchMock.mock.calls[1]).toEqual(['/api/v1/computers/rented/archive', expect.objectContaining({ method: 'POST' })])

  await confirm.trigger('click')
  await flushPromises()
  expect(wrapper.find('h2').exists()).toBe(false)
  await wrapper.get('button[aria-label="Архив"]').trigger('click')
  expect(wrapper.get('h2').text()).toBe('rented-node')
  expect(wrapper.getComponent(RouterLinkStub).props('to')).toEqual({ path: '/jobs', query: { computer: 'rented' } })
})
