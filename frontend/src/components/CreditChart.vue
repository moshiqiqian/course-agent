<template>
  <div ref="el" :style="{ height: height + 'px' }"></div>
</template>

<script setup>
// 每学期学分柱状图（堆叠）：必修/实践、专业选修、通识选修（单独算，不计入学期上限）。
// 配色经 dataviz 校验；浅色两色对白底对比度不足 3:1，所以柱顶标合计、旁边另有表格。
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  // [{label, required, elective, general, total}]
  items: { type: Array, required: true },
  limit: { type: Number, default: null },
  height: { type: Number, default: 300 },
  showElective: { type: Boolean, default: true },
  mainLabel: { type: String, default: '必修/实践' },
})
const el = ref(null)
let chart

const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim()

function render() {
  if (!chart) return
  const surface = css('--surface-1') || '#fff'
  const text2 = css('--text-secondary')
  const seg = (name, key, color, last) => ({
    name, type: 'bar', stack: 's', barMaxWidth: 34,
    data: props.items.map((d) => d[key] || 0),
    itemStyle: { color, borderColor: surface, borderWidth: 1, borderRadius: last ? [4, 4, 0, 0] : 0 },
    emphasis: { focus: 'series' },
  })
  const series = [seg(props.mainLabel, 'required', css('--series-1'), !props.showElective)]
  if (props.showElective) series.push(seg('专业选修', 'elective', css('--series-2'), true))
  // 通识选修单独一列柱子，不叠进学期学分
  series.push({
    name: '通识选修（单独算）', type: 'bar', barMaxWidth: 14, barGap: '20%',
    data: props.items.map((d) => d.general || 0),
    itemStyle: { color: css('--series-3'), borderRadius: [4, 4, 0, 0] },
  })
  // 柱顶标合计（不含通识选修）
  series[props.showElective ? 1 : 0].label = {
    show: true, position: 'top', color: css('--text-primary'), fontSize: 12,
    formatter: (p) => fmt(props.items[p.dataIndex].total),
  }
  if (props.limit) {
    series[0].markLine = {
      silent: true, symbol: 'none', lineStyle: { type: 'dashed', color: '#8f959e', width: 1 },
      label: { formatter: `上限 ${props.limit}`, color: text2, position: 'insideEndTop' },
      data: [{ yAxis: props.limit }],
    }
  }
  chart.setOption({
    grid: { left: 36, right: 16, top: 44, bottom: 36 },
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: { color: text2 } },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const d = props.items[ps[0].dataIndex]
        const lines = ps.filter((p) => p.value).map((p) => `${p.marker}${p.seriesName}：${fmt(p.value)}`)
        return `<b>${d.label}</b><br/>${lines.join('<br/>')}<br/>合计（不含通识选修）：<b>${fmt(d.total)}</b>`
      },
    },
    xAxis: { type: 'category', data: props.items.map((d) => d.short || d.label),
      axisLine: { lineStyle: { color: '#dcdfe6' } }, axisTick: { show: false }, axisLabel: { color: text2 } },
    yAxis: { type: 'value',
      splitLine: { lineStyle: { color: '#f0f1f4' } }, axisLabel: { color: text2 } },
    series,
  }, true)
}
const fmt = (v) => (Math.round(v * 10) / 10).toString()
const onResize = () => chart?.resize()
onMounted(() => { chart = echarts.init(el.value); render(); window.addEventListener('resize', onResize) })
onBeforeUnmount(() => { window.removeEventListener('resize', onResize); chart?.dispose() })
watch(() => [props.items, props.limit], render, { deep: true })
</script>
