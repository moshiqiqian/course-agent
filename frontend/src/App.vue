<template>
  <el-container class="shell">
    <el-header class="topbar">
      <div class="brand" @click="$router.push('/import')">
        <div class="logo">选</div>
        <div>
          <div class="name">选课规划助手</div>
          <div class="sub">学分审核 · 四年规划 · 培养方案问答</div>
        </div>
      </div>
      <nav class="nav">
        <router-link v-for="n in nav" :key="n.path" :to="n.path" class="nav-item">
          <el-icon><component :is="n.icon" /></el-icon>{{ n.title }}
        </router-link>
      </nav>
      <div class="who">
        <template v-if="store.profile">
          <el-tag effect="plain" round>{{ store.profile.grade }} 级 · {{ store.profile.program }}</el-tag>
          <el-tag type="success" effect="plain" round>已导入成绩单</el-tag>
        </template>
        <el-tag v-else type="info" effect="plain" round>未导入成绩单</el-tag>
        <el-dropdown trigger="click">
          <el-button text circle><el-icon><MoreFilled /></el-icon></el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item @click="clearData">清空本机数据</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </el-header>
    <el-main class="main"><router-view /></el-main>
  </el-container>
</template>

<script setup>
import { ElMessageBox } from 'element-plus'
import { ChatDotRound, DataAnalysis, Calendar, Upload, MoreFilled, Notebook } from '@element-plus/icons-vue'
import { store, resetStore } from './store'

const nav = [
  { path: '/import', title: '导入', icon: Upload },
  { path: '/overview', title: '学业总览', icon: DataAnalysis },
  { path: '/plan', title: '四年规划', icon: Calendar },
  { path: '/chat', title: '对话助手', icon: ChatDotRound },
  { path: '/changes', title: '变更记录', icon: Notebook },
]

async function clearData() {
  await ElMessageBox.confirm('会清掉本机浏览器里保存的成绩数据和对话记录，确定吗？', '清空数据', { type: 'warning' })
  resetStore()
}
</script>

<style scoped>
.shell { min-height: 100vh; }
.topbar { position: sticky; top: 0; z-index: 10; height: 64px; display: flex; align-items: center; gap: 28px;
  background: #fff; border-bottom: 1px solid var(--border); padding: 0 24px; }
.brand { display: flex; align-items: center; gap: 10px; cursor: pointer; }
.logo { width: 34px; height: 34px; border-radius: 9px; background: var(--brand); color: #fff; font-weight: 700;
  display: grid; place-items: center; font-size: 17px; }
.name { font-weight: 600; font-size: 16px; }
.sub { font-size: 12px; color: var(--text-secondary); }
.nav { display: flex; gap: 4px; flex: 1; }
.nav-item { display: flex; align-items: center; gap: 6px; padding: 8px 14px; border-radius: 8px; color: var(--text-secondary);
  text-decoration: none; font-size: 14px; }
.nav-item:hover { background: var(--bg); color: var(--text-primary); }
.nav-item.router-link-active { background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.who { display: flex; align-items: center; gap: 8px; }
.main { padding: 0; }
</style>
