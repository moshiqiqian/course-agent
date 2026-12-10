<template>
  <!-- 四年总览的固定格式：总表（每行一个学期）→ 每学期学分图 → 按学期列出课程 → 取舍说明 -->
  <div>
    <el-alert v-if="!plan.feasible" type="error" :closable="false" show-icon
      title="没有找到满足所有条件的排法，请放宽学分上下限或减少「一定要选」的课。" class="mb" />

    <el-table :data="rows" border size="default" class="mb" :row-class-name="rowClass">
      <el-table-column label="学期" width="150">
        <template #default="{ row }">
          {{ row.label }}
          <el-tag v-if="row.current" size="small" type="warning" class="ml">本学期</el-tag>
          <el-tag v-else-if="row.done" size="small" type="info" class="ml">已修</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="必修/实践" width="92" align="right">
        <template #default="{ row }">{{ fmt(row.required) }}</template>
      </el-table-column>
      <el-table-column label="专业选修" width="86" align="right">
        <template #default="{ row }">{{ fmt(row.elective) }}</template>
      </el-table-column>
      <el-table-column label="合计" width="84" align="right">
        <template #default="{ row }">
          <b :class="{ over: row.over }">{{ fmt(row.total) }}</b>
          <el-tooltip v-if="row.over" content="超过上限，超出部分是必修课，挪不走"><span class="over"> ⚠</span></el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="通识选修" width="96" align="right">
        <template #default="{ row }">
          <span v-if="row.general">{{ fmt(row.general) }}<span class="muted">（另算）</span></span>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column label="主要课程" min-width="320">
        <template #default="{ row }"><span class="muted">{{ row.main }}</span></template>
      </el-table-column>
    </el-table>

    <div class="card-lite mb">
      <CreditChart :items="rows" :limit="plan.preference.max_credits" :height="280" />
    </div>

    <div class="cols">
      <div v-for="sp in plan.semesters" :key="sp.semester" class="col" :class="{ done: sp.done && !sp.current }">
        <div class="col-head">
          <span>第{{ sp.semester }}学期</span>
          <span class="muted">{{ fmt(sp.credits) }} 分</span>
        </div>
        <div v-for="c in sp.courses" :key="c.name + c.kind" class="course" :class="kindClass(c)">
          <div class="cname">{{ c.name }}</div>
          <div class="cmeta">{{ c.kind }} · {{ fmt(c.credits) }} 分</div>
        </div>
        <div v-if="sp.general_elective && (!sp.done || sp.current)" class="course ge">
          <div class="cname">通识选修（自选）</div>
          <div class="cmeta">另算 · {{ fmt(sp.general_elective) }} 分</div>
        </div>
        <div v-if="!sp.courses.length && !sp.general_elective" class="muted small">无</div>
      </div>
    </div>

    <div class="legend muted">
      <span><i class="dot" style="background: var(--series-1)"></i>必修/实践</span>
      <span><i class="dot" style="background: var(--series-2)"></i>专业选修</span>
      <span><i class="dot" style="background: var(--series-3)"></i>通识选修（不计入每学期学分）</span>
      <span><i class="dot" style="background: #c4302b"></i>重修</span>
    </div>

    <div v-if="plan.explanation?.length" class="explain">
      <div class="ex-title">怎么排的、有哪些取舍</div>
      <ul><li v-for="(e, i) in plan.explanation" :key="i">{{ e }}</li></ul>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import CreditChart from './CreditChart.vue'

const props = defineProps({ plan: { type: Object, required: true } })
const fmt = (v) => (Math.round((v || 0) * 100) / 100).toString()

const rows = computed(() =>
  props.plan.semesters.map((sp) => {
    const elective = sp.courses.filter((c) => c.category === '专业选修').reduce((a, c) => a + c.credits, 0)
    const main = sp.courses
      .filter((c) => c.category !== '通识选修')
      .sort((a, b) => b.credits - a.credits)
      .slice(0, 5)
      .map((c) => c.name)
    return {
      label: sp.label, short: `第${sp.semester}学期`, done: sp.done, current: sp.current,
      required: Math.round((sp.credits - elective) * 100) / 100, elective, total: sp.credits,
      general: sp.done && !sp.current
        ? sp.courses.filter((c) => c.category === '通识选修').reduce((a, c) => a + c.credits, 0)
        : sp.general_elective,
      over: sp.over_limit, main: main.join('、') + (sp.courses.length > 5 ? ' 等' : ''),
    }
  }),
)
const rowClass = ({ row }) => (row.done && !row.current ? 'done-row' : '')
const kindClass = (c) => ({
  req: ['必修', '实践'].includes(c.kind) || (['已修', '在读'].includes(c.kind) && c.category !== '专业选修' && c.category !== '通识选修'),
  ele: c.category === '专业选修',
  ge: c.category === '通识选修',
  retake: c.kind === '重修',
  past: c.kind === '已修',
})
</script>

<style scoped>
.mb { margin-bottom: 16px; }
.ml { margin-left: 6px; }
.over { color: #c4302b; }
.card-lite { border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
:deep(.done-row) td { color: var(--text-secondary); }
.cols { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 8px; }
.col { background: #fafbfc; border: 1px solid var(--border); border-radius: 10px; padding: 8px; min-height: 120px; }
.col.done { opacity: 0.75; }
.col-head { display: flex; justify-content: space-between; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
.course { border-left: 4px solid #c0c4cc; background: #fff; border-radius: 6px; padding: 5px 7px; margin-bottom: 5px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04); }
.course.req { border-left-color: var(--series-1); }
.course.ele { border-left-color: var(--series-2); }
.course.ge { border-left-color: var(--series-3); background: #f3fbf8; }
.course.retake { border-left-color: #c4302b; }
.course.past .cname { color: var(--text-secondary); }
.cname { font-size: 12.5px; line-height: 1.35; }
.cmeta { font-size: 11px; color: var(--text-secondary); }
.small { font-size: 12px; }
.legend { display: flex; gap: 18px; flex-wrap: wrap; margin: 10px 0 14px; }
.explain { background: var(--brand-soft); border-radius: 10px; padding: 12px 16px; }
.ex-title { font-weight: 600; margin-bottom: 4px; }
.explain ul { margin: 0; padding-left: 20px; line-height: 1.8; font-size: 14px; }
@media (max-width: 1100px) { .cols { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
</style>
