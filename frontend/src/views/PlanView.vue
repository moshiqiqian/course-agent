<template>
  <div class="page">
    <div class="page-title">四年规划</div>
    <p class="page-sub">说出你的要求，系统用约束求解器排课：每门课只排在开课学期、专业选修刚好补齐，再按你的偏好找最合适的排法。</p>

    <div class="layout">
      <div class="card side">
        <h3>你的要求</h3>
        <el-form label-position="top">
          <el-form-item label="排哪些学期">
            <el-radio-group v-model="pref.from_scratch">
              <el-radio-button :value="false" :disabled="!store.profile">按我的进度</el-radio-button>
              <el-radio-button :value="true">模拟新生</el-radio-button>
            </el-radio-group>
            <div v-if="!store.profile" class="muted">还没导入成绩单，只能模拟新生。</div>
          </el-form-item>

          <el-form-item label="偏好">
            <div class="modes">
              <div v-for="m in modes" :key="m.value" class="mode" :class="{ on: pref.mode === m.value }"
                @click="pref.mode = m.value">
                <div class="m-title">{{ m.label }}</div>
                <div class="muted">{{ m.desc }}</div>
              </div>
            </div>
          </el-form-item>

          <el-form-item label="每学期学分上下限（不含通识选修，选课时才知道的话先空着）">
            <div class="limits">
              <el-input-number v-model="pref.min_credits" :min="0" :max="40" :step="1" placeholder="下限"
                controls-position="right" />
              <span class="muted">～</span>
              <el-input-number v-model="pref.max_credits" :min="0" :max="40" :step="1" placeholder="上限"
                controls-position="right" />
            </div>
          </el-form-item>

          <el-form-item label="一定要选的专业选修">
            <el-select v-model="pref.include" multiple filterable placeholder="可不选" style="width: 100%">
              <el-option v-for="o in electives" :key="o.name" :value="o.name" :label="`${o.name}（第${o.semester}学期 ${o.credits}分）`" />
            </el-select>
          </el-form-item>
          <el-form-item label="不想选的">
            <el-select v-model="pref.exclude" multiple filterable placeholder="可不选" style="width: 100%">
              <el-option v-for="o in electives" :key="o.name" :value="o.name" :label="o.name" />
            </el-select>
          </el-form-item>
          <el-button type="primary" size="large" :loading="loading" style="width: 100%" @click="run">重新排</el-button>
          <div v-if="store.profile?.retake_plan?.length" class="muted mt">
            重修：{{ store.profile.retake_plan.join('、') }}（排在下学期）
          </div>
        </el-form>
      </div>

      <div class="main-col">
        <div v-if="!result" class="card empty">选好要求后点「重新排」。</div>
        <template v-else>
          <div class="card">
            <h3>{{ result.plan.preference.from_scratch ? '第一学期选课建议' : '下学期选课建议' }}</h3>
            <CourseTable :table="result.next_semester" />
          </div>
          <div class="card">
            <h3>四年总览 · {{ MODE_LABEL[result.plan.preference.mode] }}</h3>
            <PlanBoard :plan="result.plan" />
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { store, MODE_LABEL } from '../store'
import PlanBoard from '../components/PlanBoard.vue'
import CourseTable from '../components/CourseTable.vue'

const pref = store.preference
const result = ref(null)
const loading = ref(false)
const electives = ref([])
const modes = [
  { value: 'light_senior', label: '大四尽量少课', desc: '能提前修的都提前，大四只留论文、实习等必须在大四做的' },
  { value: 'balanced', label: '每学期尽量平均', desc: '各学期学分接近，每学期都轻松一点' },
  { value: 'none', label: '不限', desc: '只求选修学分刚好够，课最少' },
]

if (!store.profile) pref.from_scratch = true

async function run() {
  loading.value = true
  try {
    result.value = await api.plan({
      profile: pref.from_scratch ? null : store.profile,
      program: store.program,
      grade: store.grade,
      preference: { ...pref, max_credits: pref.max_credits || null, min_credits: pref.min_credits || null },
    })
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  electives.value = await api.electives(store.program, store.grade)
  run()
})
watch(() => [pref.mode, pref.from_scratch], run)
</script>

<style scoped>
.layout { display: grid; grid-template-columns: 320px 1fr; gap: 16px; align-items: start; }
.side { position: sticky; top: 80px; }
.modes { display: grid; gap: 8px; width: 100%; }
.mode { border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; cursor: pointer; }
.mode:hover { border-color: var(--brand); }
.mode.on { border-color: var(--brand); background: var(--brand-soft); }
.m-title { font-weight: 600; margin-bottom: 2px; }
.limits { display: flex; align-items: center; gap: 8px; }
.limits .el-input-number { width: 120px; }
.mt { margin-top: 10px; }
.main-col { min-width: 0; }
@media (max-width: 1000px) { .layout { grid-template-columns: 1fr; } .side { position: static; } }
</style>
