<template>
  <!-- 学分查询的固定格式：每类 要求 / 已获 / 在读 / 还缺 / 缺哪些课 -->
  <div>
    <el-table :data="rows" border size="default" :row-class-name="rowClass" class="credit-table">
      <el-table-column prop="category" label="类别" width="110" />
      <el-table-column label="要求" width="80" align="right">
        <template #default="{ row }">{{ fmt(row.required) }}</template>
      </el-table-column>
      <el-table-column label="已获" width="80" align="right">
        <template #default="{ row }">{{ fmt(row.earned) }}</template>
      </el-table-column>
      <el-table-column label="在读" width="70" align="right">
        <template #default="{ row }">{{ row.in_progress ? fmt(row.in_progress) : '—' }}</template>
      </el-table-column>
      <el-table-column label="还缺" width="80" align="right">
        <template #default="{ row }">
          <b v-if="row.missing > 0" class="miss">{{ fmt(row.missing) }}</b>
          <span v-else class="ok">✓ 0</span>
        </template>
      </el-table-column>
      <el-table-column label="缺哪些课 / 说明" min-width="300">
        <template #default="{ row }">
          <div v-if="row.missing_courses?.length" class="tags">
            <el-tooltip v-for="m in row.missing_courses" :key="m.name" :content="m.note || tipOf(m)" placement="top"
              :disabled="!m.note && !m.page">
              <el-tag :type="m.status === '在读' ? 'warning' : 'danger'" effect="light" class="t">
                {{ m.name }} {{ fmt(m.credits) }}分<span v-if="m.status !== '未修'"> · {{ m.status }}</span>
              </el-tag>
            </el-tooltip>
          </div>
          <div v-if="row.note" class="muted">{{ row.note }}</div>
          <span v-if="!row.missing_courses?.length && !row.note && !row.total" class="muted">—</span>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ audit: { type: Object, required: true } })
const fmt = (v) => (Math.round(v * 100) / 100).toString()
const tipOf = (m) => (m.page ? `培养方案第 ${m.page} 页` : '')

const rows = computed(() => [
  ...props.audit.categories,
  {
    category: '合计',
    total: true,
    required: props.audit.total_required,
    earned: props.audit.total_counted,
    in_progress: props.audit.total_in_progress,
    missing: props.audit.total_missing,
    note: `成绩单上共 ${fmt(props.audit.total_earned)} 学分，计入毕业 ${fmt(props.audit.total_counted)}（多修的不抵别的类别）` +
      (props.audit.total_in_progress ? `；在读的 ${fmt(props.audit.total_in_progress)} 学分通过后还差 ${fmt(props.audit.total_missing - props.audit.total_in_progress)}` : ''),
  },
])
const rowClass = ({ row }) => (row.total ? 'total-row' : '')
</script>

<style scoped>
.tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 4px; }
.miss { color: #c4302b; }
.ok { color: #1f7a3a; }
:deep(.total-row) td { background: #f7f9fc !important; font-weight: 600; }
</style>
