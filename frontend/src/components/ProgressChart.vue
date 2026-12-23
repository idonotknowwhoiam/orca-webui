<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, use, type ECharts } from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { ChartGroup } from '../composables/progressSeries'
use([BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])
const props = defineProps<{ group: ChartGroup }>()
const chartHost = ref<HTMLDivElement>()
let chart: ECharts | null = null
let observer: ResizeObserver | null = null
function redraw() {
  const group = props.group
  chart?.setOption({
    animation: false, tooltip: { trigger: 'axis' }, legend: { type: 'scroll', top: 0 },
    grid: { left: 80, right: 22, top: 48, bottom: 48 },
    xAxis: { type: 'value', name: group.xLabel, nameLocation: 'middle', nameGap: 28 },
    yAxis: { type: 'value', name: group.unit, scale: true },
    series: group.series.map(series => ({ name: series.name, type: group.bars ? 'bar' : 'line', symbolSize: 5,
      data: group.bars ? series.data.map(value => ({ value, itemStyle: { color: value[1] < 0 ? '#b63b3b' : '#176e68' } })) : series.data })),
  }, { notMerge: true })
}
onMounted(() => {
  if (chartHost.value) {
    chart = init(chartHost.value)
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(chartHost.value)
    redraw()
  }
})
watch(() => props.group, redraw, { deep: true })
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
</script>
<template>
  <h3>{{ group.title }}</h3>
  <p v-if="!group.series.length" class="muted">Показатели пока недоступны.</p>
  <div ref="chartHost" class="chart" />
</template>
