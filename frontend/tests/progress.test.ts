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
