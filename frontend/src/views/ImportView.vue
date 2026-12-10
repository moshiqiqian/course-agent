<template>
  <div class="page">
    <div class="page-title">导入成绩单</div>
    <p class="page-sub">在教务系统「学生成绩查询」里导出 Excel，上传到这里。文件只在本机处理，姓名、学号不会被读取保存。</p>

    <div class="grid">
      <div class="card">
        <h3>1. 选择专业</h3>
        <el-form label-width="64px">
          <el-form-item label="年级">
            <el-select v-model="store.grade" style="width: 100%"><el-option :value="2023" label="2023 级" /></el-select>
          </el-form-item>
          <el-form-item label="专业">
            <el-select v-model="store.program" style="width: 100%" filterable>
              <el-option v-for="p in programs" :key="p.program" :value="p.program" :label="p.program" />
              <el-option v-for="p in upcoming" :key="p" :value="p" :label="p + '（整理中）'" disabled />
            </el-select>
          </el-form-item>
        </el-form>
        <p class="muted">目前只整理并核对了计算机科学与技术专业，其他专业的培养方案正在整理。</p>
      </div>

      <div class="card">
        <h3>2. 上传成绩单</h3>
        <el-upload drag :auto-upload="false" :show-file-list="false" accept=".xlsx" :on-change="onFile">
          <el-icon class="up-icon"><UploadFilled /></el-icon>
          <div>把成绩单 <b>.xlsx</b> 拖到这里，或<em>点击选择</em></div>
        </el-upload>
        <div class="muted mt">没有成绩单？可以直接去
          <el-link type="primary" @click="simulate">模拟新生做四年规划</el-link>。</div>
      </div>
    </div>

    <div v-if="store.audit" class="card">
      <h3>3. 确认一下</h3>
      <div class="summary">
        <div><span class="muted">读取到</span> <b>{{ store.profile.records.length }}</b> 条成绩记录</div>
        <div><span class="muted">现在是</span> <b>第 {{ store.profile.current_semester }} 学期</b></div>
        <div><span class="muted">离毕业还差</span> <b class="miss">{{ store.audit.total_missing }}</b> 学分</div>
      </div>
      <el-form label-position="top" class="mt">
        <el-form-item label="本学期在读、还没出成绩的课（勾上后按「在读」算）">
          <el-checkbox-group v-model="store.profile.in_progress" @change="refresh">
            <el-checkbox v-for="c in store.candidates" :key="c" :value="c">{{ c }}</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
      </el-form>
      <el-alert v-for="n in store.audit.notes" :key="n" :title="n" type="info" :closable="false" show-icon class="mb8" />
      <template v-if="reconcile">
        <el-alert v-for="n in reconcile.updates" :key="n" :title="'对账：' + n" type="success" :closable="false" show-icon class="mb8" />
        <el-alert v-for="n in reconcile.questions" :key="n" :title="'对账：' + n" type="warning" :closable="false" show-icon class="mb8">
          <template #default>到「变更记录」页处理，或在对话助手里说明。</template>
        </el-alert>
      </template>
      <el-button type="primary" size="large" @click="$router.push('/overview')">查看学业总览 →</el-button>
    </div>

    <el-dialog v-model="failDialog" title="有课没通过" width="480px" :close-on-click-modal="false">
      <p v-for="f in pendingFails" :key="f.code">
        <b>{{ f.name }}</b>（{{ f.score }} 分，第 {{ f.semester_index }} 学期）没通过。补考过了吗？要不要加入下学期的计划？
      </p>
      <p class="muted">加入后会排进下学期，占学分上限；具体上课时间选课时才知道，到时可能要和其他课协调。</p>
      <template #footer>
        <el-button @click="answerFails(false)">先不加（已补考通过或以后再说）</el-button>
        <el-button type="primary" @click="answerFails(true)">加入下学期</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import { api } from '../api'
import { store, refreshAudit } from '../store'

const router = useRouter()
const programs = ref([])
const upcoming = ['软件工程', '网络工程', '物联网工程', '人工智能']
const failDialog = ref(false)
const reconcile = ref(null)
const pendingFails = computed(() => (store.audit?.failed || []).filter((f) => !store.failedAsked.includes(f.code)))

onMounted(async () => { programs.value = await api.programs() })

async function onFile(f) {
  try {
    const r = await api.upload(f.raw, store.program)
    store.profile = r.profile
    store.audit = r.audit
    store.candidates = r.in_progress_candidates
    reconcile.value = r.reconcile
    store.failedAsked = []
    store.preference.from_scratch = false
    ElMessage.success('读取成功')
    if (pendingFails.value.length) failDialog.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function refresh() {
  store.audit = await api.audit(store.profile)
}

async function answerFails(add) {
  const fails = [...pendingFails.value]
  failDialog.value = false
  for (const f of fails) {
    store.failedAsked.push(f.code)
    if (!add) continue
    try { // 记进个人记录：下学期重修
      await api.commitChange({ change: { scope: 'personal', op: 'retake', course: f.name, basis: '导入成绩单时确认' },
        profile: store.profile, program: store.program, grade: store.grade })
    } catch (e) {
      ElMessage.error(`${f.name}：${e.message}`)
    }
  }
  if (add) {
    await refreshAudit(api)
    ElMessage.success('已记进「我的选课记录」，下学期重修，可以在「四年规划」里看到')
  }
}

function simulate() {
  store.preference.from_scratch = true
  router.push('/plan')
}
</script>

<style scoped>
.grid { display: grid; grid-template-columns: 1fr 1.3fr; gap: 16px; }
.up-icon { font-size: 44px; color: var(--brand); margin-bottom: 6px; }
.mt { margin-top: 12px; }
.mb8 { margin-bottom: 8px; }
.summary { display: flex; gap: 32px; font-size: 15px; }
.miss { color: #c4302b; font-size: 18px; }
@media (max-width: 900px) { .grid { grid-template-columns: 1fr; } }
</style>
