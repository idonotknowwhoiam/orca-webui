<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, use, type ECharts } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
use([LineChart, GridComponent, TooltipComponent, CanvasRenderer])
import type { Progress, Sample } from '../composables/useAttemptPolling'
const props = defineProps<{ progress: Progress | null; samples: Sample[] }>()
const chartHost = ref<HTMLDivElement>()
let chart: ECharts | null = null
let observer: ResizeObserver | null = null
function redraw() {
  const values = props.samples.filter(sample => sample.kind === 'scf_energy')
  chart?.setOption({
    animation: false, tooltip: { trigger: 'axis' }, grid: { left: 80, right: 22, top: 20, bottom: 48 },
    xAxis: { type: 'value', name: 'Итерация', nameLocation: 'middle', nameGap: 28 },
    yAxis: { type: 'value', name: 'Eh', scale: true },
    series: [{ name: 'SCF energy', type: 'line', symbolSize: 6, itemStyle: { color: '#176e68' }, data: values.map((sample, index) => [sample.iteration ?? index + 1, sample.value]) }],
  })
}
onMounted(() => {
  if (chartHost.value) {
    chart = init(chartHost.value)
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(chartHost.value)
    redraw()
  }
})
watch(() => props.samples.length, redraw)
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
</script>
<template>
  <section class="panel">
    <h2>Прогресс</h2>
    <dl class="details-grid">
      <div><dt>Стадия</dt><dd>{{ progress?.current_stage ?? 'Ожидание данных' }}</dd></div>
      <div><dt>Итерация</dt><dd>{{ progress?.iteration ?? '—' }}</dd></div>
      <div><dt>Прошло</dt><dd>{{ progress?.elapsed_seconds == null ? '—' : Math.floor(progress.elapsed_seconds) + ' с' }}</dd></div>
    </dl>
    <h3>Сходимость SCF</h3>
    <p v-if="!samples.length" class="muted">Показатели пока недоступны.</p>
    <div ref="chartHost" class="chart" />
  </section>
</template>
