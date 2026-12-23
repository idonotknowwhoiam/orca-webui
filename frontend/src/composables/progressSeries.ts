import type { Sample } from './useAttemptPolling'

export interface ChartSeries {
  name: string
  stage: string
  data: [number, number][]
}
export interface ChartGroup {
  id: string; title: string; unit: string; xLabel: string; bars?: boolean; series: ChartSeries[]
}

const groups: { id: string; title: string; unit: string; metrics: Record<string, string>; bars?: boolean }[] = [
  { id: 'scf', title: 'Сходимость SCF', unit: 'Eh', metrics: { scf_energy: 'Энергия' } },
  { id: 'scf-delta', title: 'Изменение энергии SCF', unit: 'Eh', metrics: { scf_delta_energy: 'ΔE' } },
  { id: 'scf-density', title: 'Сходимость плотности SCF', unit: '', metrics: { scf_rms_density: 'RMS', scf_max_density: 'Max' } },
  { id: 'opt-energy', title: 'Энергия оптимизации', unit: 'Eh', metrics: { opt_energy: 'Энергия' } },
  { id: 'opt-gradient', title: 'Критерии градиента', unit: 'Eh/bohr', metrics: { opt_rms_gradient: 'RMS', opt_rms_gradient_tolerance: 'Допуск RMS', opt_max_gradient: 'Max', opt_max_gradient_tolerance: 'Допуск Max' } },
  { id: 'opt-step', title: 'Критерии шага', unit: 'bohr', metrics: { opt_rms_step: 'RMS', opt_rms_step_tolerance: 'Допуск RMS', opt_max_step: 'Max', opt_max_step_tolerance: 'Допуск Max' } },
  { id: 'opt-change', title: 'Критерий изменения энергии', unit: 'Eh', metrics: { opt_energy_change: 'ΔE', opt_energy_change_tolerance: 'Допуск' } },
  { id: 'neb-force', title: 'Сходимость NEB', unit: 'Eh/bohr', metrics: { neb_force: 'Max force', neb_rms_force: 'RMS force' } },
  { id: 'neb-barrier', title: 'Барьер NEB', unit: '', metrics: { neb_barrier: 'Барьер' } },
  { id: 'scan', title: 'Энергетический профиль SCAN', unit: 'Eh', metrics: { scan_energy: 'Энергия' } },
  { id: 'freq', title: 'Колебательные частоты', unit: 'cm⁻¹', metrics: { frequency: 'Частота' }, bars: true },
  { id: 'irc', title: 'Энергия IRC', unit: 'Eh', metrics: { irc_energy: 'Энергия' } },
]
export function progressCharts(samples: Sample[]): ChartGroup[] {
  return groups.flatMap(group => {
    const selected = samples.filter(sample => sample.kind in group.metrics)
    if (!selected.length && (group.id !== 'scf' || samples.length > 0)) return []
    const coords = new Map(samples.filter(sample => sample.kind === 'scan_coordinate' && sample.point !== null).map(sample => [sample.point!, sample.value]))
    const axisIsCoordinate = group.id === 'scan' && selected.length > 0 && selected.every(sample => sample.point !== null && coords.has(sample.point))
    const series = new Map<string, ChartSeries>()
    for (const sample of selected) {
      if (!Number.isFinite(sample.value)) continue
      const stage = group.id === 'scan' ? 'scan' : sample.stage
      const key = `${sample.kind}/${stage}/${sample.unit ?? ''}`
      if (!series.has(key)) series.set(key, { name: `${group.metrics[sample.kind]} · ${stage}${sample.unit && !group.unit ? ` (${sample.unit})` : ''}`, stage, data: [] })
      const index = axisIsCoordinate ? coords.get(sample.point!)! : group.id === 'scan' ? sample.point ?? sample.cursor : sample.iteration ?? sample.point ?? sample.cursor
      series.get(key)!.data.push([index, sample.value])
    }
    return [{ ...group, xLabel: axisIsCoordinate ? 'Координата' : group.id === 'scan' ? 'Точка' : group.bars ? 'Мода' : 'Итерация / цикл', series: [...series.values()] }]
  })
}
