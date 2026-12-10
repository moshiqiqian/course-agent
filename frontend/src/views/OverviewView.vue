<template>
  <div class="page">
    <div class="page-title">学业总览</div>
    <p class="page-sub">按培养方案逐类核对：每类各自达标，多修的学分不能抵别的类别。</p>

    <div v-if="!a" class="card empty">
      还没有导入成绩单。<el-button type="primary" link @click="$router.push('/import')">去导入</el-button>
    </div>

    <template v-else>
      <div class="kpis">
        <div class="kpi">
          <div class="label">计入毕业的学分</div>
          <div class="value">{{ fmt(a.total_counted) }}<small>/ {{ a.total_required }}</small></div>
          <el-progress :percentage="pct" :show-text="false" :stroke-width="6" class="mt6" />
        </div>
        <div class="kpi">
          <div class="label">还缺</div>
          <div class="value miss">{{ fmt(a.total_missing) }}<small>学分</small></div>
          <div class="hint">其中在读 {{ fmt(a.total_in_progress) }} 学分</div>
        </div>
        <div class="kpi">
          <div class="label">成绩单上已获</div>
          <div class="value">{{ fmt(a.total_earned) }}<small>学分</small></div>
          <div class="hint">含多修、不计入毕业的部分</div>
        </div>
        <div class="kpi">
          <div class="label">平均学分绩点</div>
          <div class="value">{{ a.gpa ?? '—' }}</div>
          <div class="hint">取每门课最好的一次</div>
        </div>
      </div>

      <el-alert v-if="a.failed.length" type="error" show-icon :closable="false" class="mb"
        :title="'没通过的课：' + a.failed.map((f) => `${f.name}（${f.score}分）`).join('、')"
        description="补考不过的话下学期重修，可以在「导入」页选择加入下学期计划。" />

      <div class="card">
        <h3>各类学分</h3>
        <CreditTable :audit="a" />
        <div v-for="n in a.notes" :key="n" class="muted note">· {{ n }}</div>
      </div>

      <div class="card">
        <h3>每学期拿到的学分</h3>
        <CreditChart :items="chartItems" :show-elective="false" main-label="各类课程（不含通识选修）" :height="280" />
        <p class="muted">通识选修不计入每学期选课学分，单独显示。</p>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { store } from '../store'
import CreditTable from '../components/CreditTable.vue'
import CreditChart from '../components/CreditChart.vue'

const a = computed(() => store.audit)
const fmt = (v) => (Math.round((v || 0) * 100) / 100).toString()
const pct = computed(() => Math.min(100, Math.round((a.value.total_counted / a.value.total_required) * 100)))
const chartItems = computed(() =>
  a.value.semester_credits.map((s) => ({
    label: s.label, short: `第${s.semester}学期`, required: s.credits, general: s.general_elective, total: s.credits,
  })),
)
</script>

<style scoped>
.miss { color: #c4302b; }
.mt6 { margin-top: 10px; }
.mb { margin-bottom: 16px; }
.note { margin-top: 8px; }
</style>
