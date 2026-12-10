<template>
  <div class="page chat-page">
    <div class="page-title">对话助手</div>
    <p class="page-sub">
      学分、规划都由系统计算，助手只负责理解你的问题和写结论；规则类问题会注明出自培养方案第几页。
      <span v-if="!store.profile">（还没导入成绩单，查学分前请先去「导入」。）</span>
    </p>

    <div ref="box" class="msgs card">
      <div v-if="!store.chat.length" class="welcome">
        <div class="w-title">可以这样问</div>
        <div class="chips">
          <el-button v-for="q in examples" :key="q" round @click="send(q)">{{ q }}</el-button>
        </div>
      </div>

      <div v-for="(m, i) in store.chat" :key="i" class="msg" :class="m.role">
        <div class="bubble">
          <div v-if="m.steps?.length" class="steps">
            <el-tag v-for="(s, j) in m.steps" :key="j" size="small" effect="plain" round>{{ stepLabel(s) }}</el-tag>
          </div>
          <div v-if="m.role === 'assistant'" class="md" v-html="md(m.content)"></div>
          <div v-else>{{ m.content }}</div>

          <div v-for="(b, j) in m.blocks || []" :key="'b' + j" class="block">
            <CreditTable v-if="b.type === 'credit_table'" :audit="b.data" />
            <CourseTable v-else-if="b.type === 'course_table'" :table="b" />
            <template v-else-if="b.type === 'plan_overview'">
              <PlanBoard :plan="b.data" />
              <el-button type="primary" plain class="mt" @click="applyPlan(b.data.preference)">应用到四年规划</el-button>
            </template>
            <ChangeCard v-else-if="b.type === 'change_proposal'" :proposal="b" />
            <el-table v-else-if="b.type === 'change_list'" :data="[...b.program_changes.map((e) => ({ ...e, book: '专业变更' })), ...b.ledger.map((e) => ({ ...e, book: '个人记录' }))]"
              border size="small" empty-text="还没有记录">
              <el-table-column prop="book" label="账本" width="90" />
              <el-table-column prop="id" label="编号" width="80" />
              <el-table-column prop="op_label" label="类型" width="100" />
              <el-table-column prop="summary" label="内容" min-width="220" />
              <el-table-column prop="status" label="状态" width="80" />
              <el-table-column prop="recorded_at" label="记录时间" width="140" />
            </el-table>
            <el-collapse v-else-if="b.type === 'sources' && b.items.length">
              <el-collapse-item :title="`引用的培养方案原文（${b.items.length} 段，检索方式：${b.retriever}）`">
                <div v-for="(s, k) in b.items" :key="k" class="src">
                  <el-tag size="small">第 {{ s.page }} 页</el-tag> {{ s.text }}
                </div>
              </el-collapse-item>
            </el-collapse>
          </div>
        </div>
      </div>
      <div v-if="loading" class="msg assistant"><div class="bubble muted">正在思考…</div></div>
    </div>

    <div class="composer">
      <el-input v-model="input" type="textarea" :autosize="{ minRows: 1, maxRows: 4 }" resize="none"
        placeholder="比如：我希望大四没课，每学期不超过 25 学分，帮我排一下" @keydown.enter.exact.prevent="send()" />
      <el-button type="primary" :loading="loading" :disabled="!input.trim()" @click="send()">发送</el-button>
      <el-button text @click="store.chat = []">清空</el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, nextTick, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { api } from '../api'
import { store } from '../store'
import CreditTable from '../components/CreditTable.vue'
import CourseTable from '../components/CourseTable.vue'
import PlanBoard from '../components/PlanBoard.vue'
import ChangeCard from '../components/ChangeCard.vue'

const router = useRouter()
const input = ref('')
const loading = ref(false)
const box = ref(null)
const examples = [
  '我还差多少学分能毕业？',
  '下学期我该选什么课？',
  '我希望大四尽量没课，帮我排一下四年',
  '如果我是新生，想每学期轻松一点，每学期不超过 25 学分',
  '通识选修课有什么要求？',
  '第二课堂的学分怎么拿？',
  '软件工程从下学期起换成软件工程导论，还是 2 学分',
  '我记过哪些变更？',
]
const STEP = { get_credit_summary: '查学分', plan_four_years: '排四年规划', suggest_next_semester: '下学期选课建议', search_rules: '查培养方案', propose_change: '整理变更', list_changes: '查变更记录' }
const stepLabel = (s) => '✓ ' + (STEP[s.tool] || s.tool)
const md = (t) => DOMPurify.sanitize(marked.parse(t || ''))

async function send(q) {
  const text = (q ?? input.value).trim()
  if (!text || loading.value) return
  input.value = ''
  store.chat.push({ role: 'user', content: text })
  loading.value = true
  scroll()
  try {
    const history = store.chat.map((m) => ({ role: m.role, content: m.content }))
    const r = await api.chat({ history, profile: store.profile, program: store.program, grade: store.grade })
    store.chat.push({ role: 'assistant', content: r.answer, blocks: r.blocks, steps: r.steps })
  } catch (e) {
    ElMessage.error(e.message)
    store.chat.push({ role: 'assistant', content: '出错了：' + e.message })
  } finally {
    loading.value = false
    scroll()
  }
}

function applyPlan(p) {
  Object.assign(store.preference, p)
  router.push('/plan')
}

async function scroll() {
  await nextTick()
  if (box.value) box.value.scrollTop = box.value.scrollHeight
}
onMounted(scroll)
</script>

<style scoped>
.chat-page { display: flex; flex-direction: column; height: calc(100vh - 64px); }
.msgs { flex: 1; overflow-y: auto; margin-bottom: 12px; }
.welcome { padding: 30px 10px; text-align: center; }
.w-title { color: var(--text-secondary); margin-bottom: 14px; }
.chips { display: flex; flex-wrap: wrap; gap: 10px; justify-content: center; }
.chips .el-button { margin: 0; }
.msg { display: flex; margin-bottom: 14px; }
.msg.user { justify-content: flex-end; }
.bubble { max-width: 100%; padding: 10px 14px; border-radius: 12px; line-height: 1.7; font-size: 14.5px; }
.msg.user .bubble { background: var(--brand); color: #fff; max-width: 70%; }
.msg.assistant .bubble { background: #f7f8fa; border: 1px solid var(--border); width: 100%; }
.steps { display: flex; gap: 6px; margin-bottom: 6px; }
.md :deep(p) { margin: 4px 0; }
.block { margin-top: 10px; background: #fff; border-radius: 8px; }
.src { font-size: 13px; color: var(--text-secondary); margin-bottom: 8px; line-height: 1.6; }
.composer { display: flex; gap: 8px; align-items: flex-end; }
.mt { margin-top: 10px; }
</style>
