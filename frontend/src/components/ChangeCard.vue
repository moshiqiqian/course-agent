<template>
  <!-- 变更确认卡：大模型或表单只「提出」变更，点确认才写进记录 -->
  <div class="change-card" :class="state">
    <div class="head">
      <el-tag :type="p.change.scope === 'program' ? 'warning' : 'primary'" effect="dark" size="small">
        {{ p.op_label }}
      </el-tag>
      <b class="summary">{{ p.summary }}</b>
    </div>
    <div class="muted scope">范围：{{ p.scope_label }}<template v-if="p.change.basis"> · 依据：{{ p.change.basis }}</template></div>

    <el-alert v-for="e in p.errors" :key="e" :title="e" type="error" :closable="false" show-icon class="mb6" />
    <el-alert v-for="w in p.warnings" :key="w" :title="w" type="warning" :closable="false" show-icon class="mb6" />

    <div v-if="p.impact?.length && !p.errors.length" class="impact">
      <div class="muted">确认后的影响</div>
      <ul><li v-for="i in p.impact" :key="i">{{ i }}</li></ul>
    </div>

    <div class="actions">
      <template v-if="state === 'pending'">
        <el-button type="primary" :disabled="!!p.errors.length" :loading="busy" @click="confirm">确认记录</el-button>
        <el-button @click="cancel">取消</el-button>
      </template>
      <el-tag v-else-if="state === 'committed'" type="success">已记录（编号 {{ p.committed_id }}），可以在「变更记录」页撤销</el-tag>
      <el-tag v-else type="info">已取消，没有记录</el-tag>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { store, refreshAudit } from '../store'

const props = defineProps({ proposal: { type: Object, required: true } })
const emit = defineEmits(['done'])
const p = props.proposal
const state = ref(p.state || 'pending')
const busy = ref(false)

async function confirm() {
  busy.value = true
  try {
    const r = await api.commitChange({ change: p.change, profile: store.profile, program: store.program, grade: store.grade })
    p.state = state.value = 'committed'
    p.committed_id = r.entry.id
    await refreshAudit(api)
    ElMessage.success('已记录：' + r.summary)
    emit('done', r)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    busy.value = false
  }
}

function cancel() {
  p.state = state.value = 'cancelled'
  emit('done', null)
}
</script>

<style scoped>
.change-card { border: 1px solid var(--border); border-left: 4px solid var(--brand); border-radius: 8px; padding: 12px 14px; background: #fff; }
.change-card.committed { border-left-color: #2e9e5b; }
.change-card.cancelled { border-left-color: #b0b5bd; opacity: 0.8; }
.head { display: flex; align-items: center; gap: 8px; }
.summary { font-size: 15px; }
.scope { margin: 4px 0 8px; }
.mb6 { margin-bottom: 6px; }
.impact ul { margin: 4px 0 0; padding-left: 20px; }
.actions { margin-top: 10px; }
</style>
