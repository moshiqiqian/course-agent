<template>
  <!-- 课程建议的固定格式：课程｜类别｜学分｜线上/线下｜开课学期｜为什么推荐｜可以换成 -->
  <div>
    <div class="head">
      <b>{{ table.label }}</b>
      <span class="muted">合计 {{ fmt(table.total) }} 学分（不含通识选修）
        <template v-if="table.limit">· 上限 {{ table.limit }}</template>
      </span>
    </div>
    <el-table :data="table.rows" border size="default">
      <el-table-column prop="name" label="课程" min-width="170">
        <template #default="{ row }">
          <span>{{ row.name }}</span>
          <el-tag v-if="row.kind === '重修'" type="danger" size="small" class="ml">重修</el-tag>
          <el-tag v-if="row.kind === '加课'" size="small" class="ml">加课</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="category" label="类别" width="96" />
      <el-table-column label="学分" width="64" align="right">
        <template #default="{ row }">{{ fmt(row.credits) }}</template>
      </el-table-column>
      <el-table-column prop="mode" label="线上/线下" width="96" />
      <el-table-column label="开课学期" width="84" align="center">
        <template #default="{ row }">{{ row.semester ? `第${row.semester}学期` : '不限' }}</template>
      </el-table-column>
      <el-table-column prop="reason" label="为什么推荐" min-width="220" />
      <el-table-column label="可以换成" min-width="150">
        <template #default="{ row }">{{ row.alternatives?.length ? row.alternatives.join('、') : '—' }}</template>
      </el-table-column>
    </el-table>
    <p v-if="!table.rows.length" class="muted">没有需要排的课。</p>
  </div>
</template>

<script setup>
defineProps({ table: { type: Object, required: true } })
const fmt = (v) => (Math.round((v || 0) * 100) / 100).toString()
</script>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 10px; }
.ml { margin-left: 6px; }
</style>
