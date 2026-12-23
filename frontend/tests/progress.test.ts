import { expect, test } from 'vitest'
import { progressCharts } from '../src/composables/progressSeries'
import type { Sample } from '../src/composables/useAttemptPolling'

function sample(cursor: number, kind: string, value: number, options: Partial<Sample> = {}): Sample {
  return { cursor, kind, value, stage: 'scf', iteration: null, point: null, unit: null, ...options }
}
test('keeps repeated SCF stages distinct and plots real data', () => {
  const charts = progressCharts([sample(1, 'scf_energy', -10, { iteration: 1 }), sample(2, 'scf_energy', -11, { stage: 'scf:2', iteration: 1 })])
  expect(charts[0].series.map(series => series.data)).toEqual([[[1, -10]], [[1, -11]]])
})
test('uses measured scan coordinates and preserves negative frequencies', () => {
  const charts = progressCharts([sample(1, 'scan_coordinate', 1.1, { point: 2 }), sample(2, 'scan_energy', -9, { point: 2 }),
    sample(3, 'frequency', -250, { stage: 'frequency', iteration: 0 }), sample(4, 'frequency', 500, { stage: 'frequency', iteration: 1 })])
  expect(charts.find(chart => chart.id === 'scan')?.series[0].data).toEqual([[1.1, -9]])
  expect(charts.find(chart => chart.id === 'freq')?.series[0].data).toEqual([[0, -250], [1, 500]])
})

import { mount, flushPromises } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { vi } from 'vitest'
import { useAttemptPolling } from '../src/composables/useAttemptPolling'

test('late response from previous attempt is ignored after selection changes', async () => {
  const chosen = ref<string | null>('old')
  let resolveOld!: (response: Response) => void
  const oldResponse = new Promise<Response>(resolve => { resolveOld = resolve })
  const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
    if (url.endsWith('/old')) return oldResponse
    if (url.endsWith('/new')) return new Response(JSON.stringify({ id: 'new' }), { status: 200 })
    if (url.endsWith('/files')) return new Response(JSON.stringify({ prepared_input_entries: [], result_entries: [], executed_input_entry: null }), { status: 200 })
    if (url.includes('/progress?')) return new Response(JSON.stringify({ samples: [], next_cursor: 0, current_stage: null, iteration: null, total_points: null, completed_points: null }), { status: 200 })
    return new Response(JSON.stringify({ data_base64: '', next_offset: 0, committed_offset: 0, final: true }), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  try {
    const component = mount(defineComponent({ setup() { const poll = useAttemptPolling(chosen); return () => h('div', poll.detail.value?.id ?? '') } }))
    await flushPromises()
    chosen.value = 'new'
    await flushPromises()
    expect(fetchMock.mock.calls[0][1].signal?.aborted).toBe(true)
    expect(component.text()).toBe('new')
    resolveOld(new Response(JSON.stringify({ id: 'old' }), { status: 200 }))
    await flushPromises()
    expect(component.text()).toBe('new')
    component.unmount()
  } finally { vi.unstubAllGlobals() }
})
