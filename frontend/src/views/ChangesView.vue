<template>
  <div class="page">
    <div class="page-title">变更记录</div>
    <p class="page-sub">
      培养方案原件不动，变化记在这里，学分审核和规划都按「原件 + 变更」来算。
      也可以直接在「对话助手」里说，比如「数据库原理从下学期起换成数据库系统，3 学分」，确认后会出现在这里。
      记录只撤销、不删除，可以追溯。
    </p>

    <div class="card">
      <div class="card-head">
        <h3>专业变更 <span class="muted">（这个专业这个年级所有人共用）</span></h3>
        <el-button type="primary" plain @click="openForm('program')">新增专业变更</el-button>
      </div>
      <ChangeTable :rows="data.program_changes" @revoke="(r) => revoke('program', r)" />
      <div class="muted path">文件：{{ data.program_path }}</div>
    </div>

    <div class="card">
      <div class="card-head">
        <h3>我的选课记录 <span class="muted">（只影响你自己；导入新成绩单时自动对账）</span></h3>
        <div>
          <el-button type="primary" plain :disabled="!store.profile" @click="openForm('personal')">新增个人记录</el-button>
          <el-button @click="exportLedger">导出</el-button>
          <el-upload :auto-upload="false" :show-file-list="false" accept=".yaml,.yml" :on-change="importLedger" class="inline">
            <el-button>导入</el-button>
          </el-upload>
        </div>
      </div>
      <p v-if="!store.profile" class="muted">个人记录要先在「导入」页上传成绩单。</p>
      <ChangeTable :rows="data.ledger" personal @revoke="(r) => revoke('personal', r)" />
      <div class="muted path">文件：{{ data.ledger_path }}</div>
    </div>

    <el-dialog v-model="formOpen" :title="form.scope === 'program' ? '新增专业变更' : '新增个人记录'" width="560px">
      <el-form label-width="96px">
        <el-form-item label="类型">
          <el-select v-model="form.op" style="width: 100%" @change="proposal = null">
            <el-option v-for="(v, k) in OPS[form.scope]" :key="k" :value="k" :label="v" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="form.op !== 'requirement' && form.op !== 'limit'" :label="courseLabel">
          <el-select v-model="form.course" filterable allow-create default-first-option style="width: 100%"
            placeholder="选择或输入课名">
            <el-option v-for="c in courseNames" :key="c" :value="c" :label="c" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="show('new_name')" label="新课名"><el-input v-model="form.new_name" /></el-form-item>
        <el-form-item v-if="show('substitute_with')" label="用哪门已修课">
          <el-select v-model="form.substitute_with" filterable style="width: 100%">
            <el-option v-for="r in passedNames" :key="r" :value="r" :label="r" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="show('category')" label="类别">
          <el-select v-model="form.category" clearable style="width: 100%">
            <el-option v-for="c in CATS" :key="c" :value="c" :label="c" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="show('credits')" :label="form.op === 'requirement' ? '新的学分要求' : '学分'">
          <el-input-number v-model="form.credits" :min="0" :max="200" :step="0.5" controls-position="right" />
        </el-form-item>
        <el-form-item v-if="show('required')" label="必修/选修">
          <el-radio-group v-model="form.required">
            <el-radio :value="null">不改</el-radio><el-radio :value="true">必修</el-radio><el-radio :value="false">选修</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="show('limit')" label="学分范围">
          <el-input-number v-model="form.min_credits" :min="0" :max="40" placeholder="下限" controls-position="right" />
          <span class="sep">～</span>
          <el-input-number v-model="form.max_credits" :min="0" :max="40" placeholder="上限" controls-position="right" />
        </el-form-item>
        <el-form-item v-if="show('semester')" :label="semesterLabel">
          <el-select v-model="form.semester" clearable style="width: 100%" placeholder="不填按默认">
            <el-option v-for="s in 8" :key="s" :value="s" :label="`第 ${s} 学期`" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="show('from_semester')" label="从第几学期起">
          <el-select v-model="form.from_semester" clearable style="width: 100%" placeholder="不填＝全部">
            <el-option v-for="s in 8" :key="s" :value="s" :label="`第 ${s} 学期起`" />
          </el-select>
        </el-form-item>
        <el-form-item label="依据"><el-input v-model="form.basis" placeholder="如：教务处 12 月通知、辅导员说" /></el-form-item>
      </el-form>
      <ChangeCard v-if="proposal" :key="proposalKey" :proposal="proposal" @done="onDone" />
      <template #footer>
        <el-button @click="formOpen = false">关闭</el-button>
        <el-button type="primary" :loading="previewing" @click="doPreview">预览影响</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch, h } from 'vue'
import { ElMessage, ElMessageBox, ElTable, ElTableColumn, ElTag, ElButton } from 'element-plus'
import { api } from '../api'
import { store, bump, refreshAudit } from '../store'
import ChangeCard from '../components/ChangeCard.vue'

const OPS = {
  program: { replace: '替换课程', remove: '取消课程', add: '新增课程', modify: '修改课程', requirement: '修改学分要求', limit: '学期学分上下限' },
  personal: { retake: '重修', add: '加课', drop: '退课', exempt: '免修', substitute: '课程替代' },
}
const CATS = ['通识必修', '通识选修', '学科基础', '专业必修', '专业选修', '实践必修']
const FIELDS = {
  'program.replace': ['new_name', 'category', 'credits', 'semester', 'from_semester'],
  'program.remove': ['from_semester'],
  'program.add': ['new_name', 'category', 'credits', 'semester'],
  'program.modify': ['category', 'credits', 'semester', 'required', 'from_semester'],
  'program.requirement': ['category', 'credits'],
  'program.limit': ['limit', 'semester'],
  'personal.retake': ['semester'],
  'personal.add': ['category', 'credits', 'semester'],
  'personal.drop': ['semester'],
  'personal.exempt': [],
  'personal.substitute': ['substitute_with'],
}

const data = reactive({ program_changes: [], ledger: [], program_path: '', ledger_path: '' })
const program = ref(null)
const formOpen = ref(false)
const previewing = ref(false)
const proposal = ref(null)
const proposalKey = ref(0)
const blank = () => ({ scope: 'program', op: 'replace', course: null, new_name: null, category: null, credits: null,
  semester: null, from_semester: null, required: null, max_credits: null, min_credits: null, substitute_with: null, basis: '' })
const form = reactive(blank())

const show = (f) => (FIELDS[`${form.scope}.${form.op}`] || []).includes(f)
const courseNames = computed(() => (program.value?.courses || []).map((c) => c.name))
const passedNames = computed(() => (store.profile?.records || []).filter((r) => (r.score ?? 60) >= 60).map((r) => r.name))
const courseLabel = computed(() => (form.scope === 'program' && form.op === 'add' ? '课名（可不填）' : '课程'))
const semesterLabel = computed(() => {
  if (form.op === 'limit') return '哪个学期'
  if (form.scope === 'program') return '开课学期'
  return form.op === 'drop' ? '哪个学期退' : '哪个学期修'
})

async function load() {
  Object.assign(data, await api.changes(store.program, store.grade))
  program.value = await api.programDetail(store.grade, store.program)
}
onMounted(load)
watch(() => bump.changes, load)

function openForm(scope) {
  Object.assign(form, blank(), { scope, op: Object.keys(OPS[scope])[0] })
  proposal.value = null
  formOpen.value = true
}

async function doPreview() {
  previewing.value = true
  try {
    const change = Object.fromEntries(Object.entries(form).filter(([, v]) => v !== null && v !== ''))
    if (form.op === 'add' && form.scope === 'program' && !change.new_name) change.new_name = change.course
    proposal.value = await api.previewChange({ change, profile: store.profile, program: store.program, grade: store.grade })
    proposalKey.value++
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    previewing.value = false
  }
}

function onDone(r) {
  if (r) formOpen.value = false
}

async function revoke(scope, row) {
  await ElMessageBox.confirm(`撤销「${row.summary}」？记录会保留，状态改成「已撤销」，计算时不再生效。`, '撤销', { type: 'warning' })
  try {
    await api.revokeChange({ scope, id: row.id, program: store.program, grade: store.grade })
    await refreshAudit(api)
    ElMessage.success('已撤销')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function exportLedger() {
  window.location.href = api.exportLedgerUrl
}

async function importLedger(f) {
  await ElMessageBox.confirm('导入会用文件里的内容替换现在的个人记录（旧的会备份成 ledger.yaml.bak），确定吗？', '导入个人记录', { type: 'warning' })
  try {
    const r = await api.importLedger(f.raw, store.program, store.grade)
    await refreshAudit(api)
    ElMessage.success(`已导入 ${r.count} 条`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

// 记录表格（两本账共用）
const ChangeTable = (props, { emit }) =>
  h(ElTable, { data: props.rows, border: true, emptyText: '还没有记录' }, () => [
    h(ElTableColumn, { prop: 'id', label: '编号', width: 82 }),
    h(ElTableColumn, { prop: 'op_label', label: '类型', width: 110 }),
    h(ElTableColumn, { prop: 'summary', label: '内容', minWidth: 260 }),
    h(ElTableColumn, { prop: 'basis', label: '依据', minWidth: 140 }),
    h(ElTableColumn, { label: '状态', width: 96 }, {
      default: ({ row }) => h(ElTag, { size: 'small', type: TAG[row.status] || 'info' }, () => row.status),
    }),
    h(ElTableColumn, { prop: 'recorded_at', label: '记录时间', width: 140 }),
    h(ElTableColumn, { prop: 'note', label: '备注', minWidth: 160 }),
    h(ElTableColumn, { label: '操作', width: 80 }, {
      default: ({ row }) => row.status === '已撤销'
        ? null
        : h(ElButton, { link: true, type: 'danger', onClick: () => emit('revoke', row) }, () => '撤销'),
    }),
  ])
ChangeTable.props = ['rows', 'personal']
ChangeTable.emits = ['revoke']
const TAG = { 有效: 'success', 计划中: 'primary', 已完成: 'success', 已撤销: 'info' }
</script>

<style scoped>
.card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.card-head h3 { margin: 0; }
.inline { display: inline-block; margin-left: 12px; }
.path { margin-top: 8px; word-break: break-all; }
.sep { margin: 0 8px; }
</style>
